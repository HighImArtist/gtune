"""High-level mouse session: find the device, load profiles, track unsaved changes."""

import json
import os

from . import profiles as P
from .hidpp import FEATURE_ONBOARD_PROFILES, Hidpp20, HidppError

BACKUP_DIR = os.path.expanduser("~/.local/share/gtune/backups")
MACRO_NAMES = os.path.expanduser("~/.config/gtune/macros.json")  # the mouse stores the steps, not a name

# Button order in profile memory, per model. Unknown models fall back to "Button N".
BUTTON_NAMES = {
    0xC08B: [
        "Left click",
        "Right click",
        "Middle click (wheel)",
        "Back (G4)",
        "Forward (G5)",
        "Sniper (G6)",
        "G7 (beside left click, rear)",
        "G8 (beside left click, front)",
        "G9 (behind wheel)",
        "Wheel tilt right",
        "Wheel tilt left",
    ],
}
BUTTON_NAMES[0xC08D] = BUTTON_NAMES[0xC08B]  # G502 Lightspeed shares the layout
BUTTON_NAMES[0xC332] = BUTTON_NAMES[0xC08B]  # G502 Proteus Spectrum
BUTTON_NAMES[0xC08F] = BUTTON_NAMES[0xC08B]  # G502 HERO (alt PID)


class NoPermission(Exception):
    pass


class MouseSession:
    def __init__(self, devnode, pid, name, index=0xFF):
        self.devnode = devnode
        self.pid = pid
        self.name = name
        try:
            self.dev = Hidpp20(devnode, index)
        except PermissionError as e:
            raise NoPermission(devnode) from e
        if self.dev.feature_index(FEATURE_ONBOARD_PROFILES) is None:
            self.dev.close()
            raise HidppError("device has no onboard profiles")
        self.onboard = P.OnboardProfiles(self.dev)
        self.reload()

    def reload(self):
        self.profiles = self.onboard.load()
        self.active = self.onboard.get_current_profile()
        self.macros = self.onboard.load_macros()  # slot (sector) -> Macro | None | raw bytes
        self.macro_names = load_macro_names()
        self.changed = {"profiles": set(), "directory": False, "macros": set()}

    @property
    def dirty(self):
        return bool(self.changed["profiles"]) or self.changed["directory"] or bool(self.changed["macros"])

    # -- macros
    def macro_name(self, sector):
        return self.macro_names.get(str(sector)) or f"Macro {list(self.macros).index(sector) + 1}"

    def free_macro_slot(self):
        return next((sector for sector, macro in self.macros.items() if macro is None), None)

    def macro_users(self, sector):
        """Where a macro is assigned: [(profile index, button index, gshift)]."""
        out = []
        for p in self.profiles:
            for gshift in (False, True):
                for b in range(self.onboard.info.button_count):
                    binding = p.binding(b, gshift)
                    if binding.kind == "macro" and binding.macro_sector == sector:
                        out.append((p.index, b, gshift))
        return out

    def set_macro(self, sector, macro, name=None):
        """Stage a macro (None empties the slot); it is written with the next save."""
        self.macros[sector] = macro
        if macro is None:
            self.macro_names.pop(str(sector), None)
        elif name:
            self.macro_names[str(sector)] = name
        self.changed["macros"].add(sector)

    def mark(self, index, directory=False):
        self.changed["profiles"].add(index)
        if directory:
            self.changed["directory"] = True

    @property
    def known_model(self):
        """True for the mice GTune has names and drawings for (the G502 family)."""
        return self.pid in BUTTON_NAMES

    def factory_buttons(self):
        """What each button does out of the box: its mouse button number (1 left ... 5 forward) or None.
        Read from the factory profile in the mouse's ROM, so it holds for models never seen here."""
        if getattr(self, "_factory", None) is None:
            count = self.onboard.info.button_count
            try:
                rom = P.Profile(0, 0, True, bytearray(self.onboard.read_rom_profile(0)))
                bindings = [rom.binding(b) for b in range(count)]
            except (HidppError, OSError, IndexError):
                bindings = []
            self._factory = [(b.mouse_button if b.kind == "mouse" else None) for b in bindings] or [None] * count
            self._factory_text = [b.describe() for b in bindings]
        return self._factory

    def button_names(self):
        names = BUTTON_NAMES.get(self.pid)
        count = self.onboard.info.button_count
        if names and len(names) >= count:
            return names[:count]
        # An unknown mouse: name each button after what it does out of the box.
        out = []
        for i, button in enumerate(self.factory_buttons()[:count]):
            if button in P.MOUSE_BUTTONS:
                out.append(f"{P.MOUSE_BUTTONS[button]} button")
            else:
                made = self._factory_text[i] if i < len(self._factory_text) else ""
                out.append(
                    f"Button {i + 1}"
                    + (f" ({made.lower()})" if made and made not in ("Disabled", "Unassigned") else "")
                )
        return out or [f"Button {i + 1}" for i in range(count)]

    def apply(self):
        """Back up onboard memory once per session, then write the staged changes."""
        if not getattr(self, "_backed_up", None):
            self._backed_up = self.onboard.backup(BACKUP_DIR)
        for sector in sorted(self.changed["macros"]):  # macros first, so no button points at nothing
            if not isinstance(self.macros[sector], bytes):
                self.onboard.save_macro(sector, self.macros[sector])
        save_macro_names(self.macro_names)
        self.onboard.apply(self.profiles, self.changed)
        self.changed = {"profiles": set(), "directory": False, "macros": set()}
        return self._backed_up

    def activate(self, index):
        self.onboard.set_current_profile(index)
        self.active = index

    def factory_reset(self, index):
        rom = self.onboard.read_rom_profile(index)
        self.profiles[index].data = bytearray(rom)
        self.mark(index)

    def close(self):
        self.dev.close()


def load_macro_names():
    try:
        with open(MACRO_NAMES) as f:
            data = json.load(f)
        return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_macro_names(names):
    os.makedirs(os.path.dirname(MACRO_NAMES), mode=0o700, exist_ok=True)
    with open(MACRO_NAMES, "w") as f:
        json.dump(names, f, indent=1)


def open_mouse(device):
    """Open the given mouse (a devices.Device with onboard profiles). Returns (session, error)."""
    try:
        return MouseSession(device.devnode, device.pid, device.title, device.index), None
    except NoPermission:
        return None, "permission"
    except (HidppError, OSError):
        return None, "missing"


def open_first_mouse():
    """Return (session, error_message) for the first mouse with onboard profiles, on its own cable or
    behind a receiver. error_message explains a missing udev rule."""
    from .devices import discover

    scan = discover()
    for device in scan.devices:
        if device.role == "mouse":
            session, error = open_mouse(device)
            if session:
                return session, None
    return None, ("permission" if scan.denied else "missing")
