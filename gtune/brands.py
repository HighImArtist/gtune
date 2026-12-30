"""Mice, keyboards and controllers from other makers than Logitech. They are found through the kernel's
input list; what can be set comes from whichever driver knows the model (libratbag, rivalcfg,
OpenRazer) and, for every mouse, from Plasma's own pointer settings."""

import os
import re
from contextlib import contextmanager
from dataclasses import dataclass, field

from . import features as F
from . import ratbag, razer, steelseries, touchpad
from .devices import KIND_LABELS

LOGITECH = 0x046D
INPUT_LIST = "/proc/bus/input/devices"
BRANDS = {
    0x1038: "SteelSeries",
    0x1532: "Razer",
    0x1B1C: "Corsair",
    0x0951: "HyperX",
    0x03F0: "HyperX",
    0x0B05: "ASUS",
    0x1E7D: "Roccat",
    0x258A: "Glorious",
    0x31E3: "Wooting",
    0x3434: "Keychron",
}
KEY_A, KEY_Z, KEY_SPACE = 30, 44, 57


def _bits(text):
    """The set bits of a capability bitmap as /proc prints it: hex words, the highest first."""
    value = 0
    for word in text.split():
        value = (value << 64) | int(word, 16)
    return value


def _boot_protocol(sysfs, root="/sys"):
    """(USB interface number, 1 keyboard or 2 mouse) for an input on a boot-protocol interface, else
    None. The lowest such interface says what the device is: mice add a keyboard further on for
    their macros, keyboards a mouse for their mouse keys."""
    path = root + sysfs
    while len(path) > len(root):
        try:
            with open(os.path.join(path, "bInterfaceNumber")) as number:
                interface = int(number.read(), 16)
            with open(os.path.join(path, "bInterfaceProtocol")) as protocol:
                boot = int(protocol.read(), 16)
            return (interface, boot) if boot in (1, 2) else None
        except (OSError, ValueError):
            path = os.path.dirname(path)
    return None


def _tidy_name(names, vid):
    name = min(names, key=len)
    name = re.sub(r"\b(\w+)( \1\b)+", r"\1", name)  # "Wooting Wooting 60HE+"
    name = re.sub(r"\s+(Keyboard|Mouse|System Control|Consumer Control)$", "", name).strip()
    brand = BRANDS.get(vid)
    if brand and brand.lower() not in name.lower():
        name = f"{brand} {name}"
    return name or f"{vid:04x} device"


def read_inputs(text, protocol=_boot_protocol):
    """[(vendor, product, name, kind)] for every USB or Bluetooth mouse, keyboard and controller that is
    not a Logitech one. One device usually shows up as several inputs; they are taken together."""
    found = {}
    for block in text.split("\n\n"):
        ident = re.search(r"I: Bus=(\w+) Vendor=(\w+) Product=(\w+)", block)
        name = re.search(r'N: Name="(.*)"', block)
        sysfs = re.search(r"S: Sysfs=(\S+)", block)
        if not ident or not name or int(ident[1], 16) not in (0x03, 0x05):
            continue
        vid, pid = int(ident[2], 16), int(ident[3], 16)
        if vid in (0, LOGITECH) or (sysfs and "/virtual/" in sysfs[1]):
            continue
        handlers = re.search(r"H: Handlers=(.*)", block)
        handlers = handlers[1].split() if handlers else []
        keys = re.search(r"B: KEY=(.*)", block)
        keys = _bits(keys[1]) if keys else 0
        entry = found.setdefault((vid, pid), {"names": [], "kinds": set(), "boot": None})
        entry["names"].append(name[1])
        boot = protocol(sysfs[1]) if sysfs else None
        entry["boot"] = min(filter(None, (entry["boot"], boot)), default=None)
        if any(h.startswith("mouse") for h in handlers) and re.search(r"B: REL=", block):
            entry["kinds"].add("mouse")
        if all(keys >> code & 1 for code in (KEY_A, KEY_Z, KEY_SPACE)):
            entry["kinds"].add("keyboard")
        if any(h.startswith("js") for h in handlers):
            entry["kinds"].add("gamepad")
    out = []
    for (vid, pid), entry in found.items():
        kinds, said = entry["kinds"], " ".join(entry["names"]).lower()
        if not kinds:
            continue  # webcam buttons, headset volume keys and the like
        kind = {1: "keyboard", 2: "mouse"}.get(entry["boot"][1]) if entry["boot"] else None
        if kind is None:
            kind = next((k for k in ("mouse", "keyboard") if k in said), None)
        if kind is None:
            kind = next(k for k in ("keyboard", "mouse", "gamepad") if k in kinds)
        out.append((vid, pid, _tidy_name(entry["names"], vid), kind))
    return out


class SystemPointer:
    """Plasma's settings for a mouse (speed, acceleration, scrolling), for any brand."""

    def __init__(self, pad):
        self.pad = pad

    def battery(self):
        return None

    def firmware(self):
        return None

    def settings(self):
        pad, out = self.pad, []

        def setting(key, label, kind, read, write, **extra):
            # Plasma keeps these itself.
            out.append(F.Setting(f"kde_{key}", label, "Desktop", kind, read, write,
                                 remember=False, reapply=False, **extra))  # fmt: skip

        if pad.supported.get("pointerAcceleration"):
            setting(
                "speed",
                "Pointer speed (Plasma)",
                "range",
                lambda _d: round(pad.get("pointerAcceleration") * 100),
                lambda _d, v: pad.set("pointerAcceleration", v / 100),
                lo=-100,
                hi=100,
                step=10,
            )
        if pad.supported.get("pointerAccelerationProfileFlat"):
            setting(
                "flat",
                "Flat acceleration (no speed-up)",
                "toggle",
                lambda _d: pad.get("pointerAccelerationProfileFlat"),
                lambda _d, on: pad.set(
                    "pointerAccelerationProfileFlat" if on else "pointerAccelerationProfileAdaptive", True
                ),
            )
        for key, label in (
            ("naturalScroll", "Reverse scroll direction"),
            ("leftHanded", "Left handed"),
            ("middleEmulation", "Middle click from left and right"),
        ):
            if pad.supported.get(key):
                setting(
                    key,
                    label,
                    "toggle",
                    lambda _d, key=key: pad.get(key),
                    lambda _d, on, key=key: pad.set(key, on),
                )
        setting(
            "scroll",
            "Scroll speed",
            "range",
            lambda _d: round(pad.get("scrollFactor") * 10),
            lambda _d, v: pad.set("scrollFactor", v / 10),
            lo=1,
            hi=50,
            step=1,
            fmt=lambda v: f"{v / 10:.1f}×",
        )
        return out


@dataclass(eq=False)
class Device:
    """Looks like a devices.Device to the window and the generic page."""

    pid: int
    vid: int
    name: str
    kind: str
    parts: list = field(default_factory=list)  # the drivers that have something to say about it
    note: str = ""
    reading: dict = None  # the battery as last read, so the window need not wait for a driver
    devnode = ""
    index = 0xFF
    via_receiver = False
    role = "generic"

    @property
    def ident(self):
        slug = re.sub(r"[^a-z0-9]+", "-", self.name.lower()).strip("-")
        return f"{self.vid:04x}-{self.pid:04x}-{slug}"

    @property
    def title(self):
        return self.name

    @property
    def kind_label(self):
        return KIND_LABELS.get(self.kind, "Device")

    @contextmanager
    def open(self, timeout=None):
        yield self

    def build(self, _dev):
        out = []
        for part in self.parts:
            try:
                out += part.settings()
            except (OSError, ValueError, KeyError, TypeError):
                continue  # a driver that stumbles over this model leaves the others' controls
        return sorted(out, key=lambda s: F.GROUPS.index(s.group))

    def battery_of(self, _dev):
        for part in self.parts:
            try:
                reading = part.battery()
            except (OSError, ValueError, KeyError, TypeError):
                continue
            if reading:
                return reading
        return None

    def firmware_of(self, _dev):
        for part in self.parts:
            try:
                version = part.firmware()
            except (OSError, ValueError, KeyError, TypeError):
                continue
            if version:
                return version
        return None


UNTESTED = "GTune has not been tested with {brand} hardware. "


def note_for(vid, kind, driver):
    brand = BRANDS.get(vid, "this maker's")
    if driver:
        return UNTESTED.format(brand=brand) + f"The controls on the left come from {driver}."
    if vid == 0x1532:
        return "Install OpenRazer (openrazer-meta) to set DPI and lighting on Razer devices."
    if vid == 0x1038 and kind == "mouse":
        return "Install rivalcfg (or ratbagd) to set DPI and lighting on this SteelSeries mouse."
    if vid == 0x31E3:
        return "Actuation and lighting are set in Wootility (wootility.io); GTune cannot change them."
    if kind == "mouse":
        return "No driver GTune can use knows this model, so only Plasma's pointer settings are offered."
    return "No driver GTune can use knows this model, so there is nothing to change here."


def pointer_for(vid, pid):
    try:
        for path in touchpad.device_paths():
            pad = touchpad.Touchpad(path)
            if (pad.vendor, pad.product) == (vid, pid) and pad.is_pointer:
                return SystemPointer(pad)
    except touchpad.TouchpadError:
        pass
    return None


def find():
    """Every device from another maker that is plugged in, with the drivers that know it."""
    try:
        with open(INPUT_LIST) as f:
            inputs = read_inputs(f.read())
    except OSError:
        return []
    if not inputs:
        return []
    ratbag_mice = ratbag.mice() if any(kind == "mouse" for *_ids, kind in inputs) else {}
    rival_mice = steelseries.mice()
    razers = {(vid, pid): path for vid, pid, path in razer.devices()} if any(i[0] == 0x1532 for i in inputs) else {}
    out = []
    for vid, pid, name, kind in inputs:
        parts, driver = [], None
        if (vid, pid) in razers:
            parts, driver = [razer.Device(razers[vid, pid])], "OpenRazer"
        elif kind == "mouse" and (vid, pid) in ratbag_mice:
            parts, driver = [ratbag.Mouse(ratbag_mice[vid, pid])], "libratbag"
        elif (vid, pid) in rival_mice:
            device = Device(pid, vid, name, kind)
            parts, driver = [steelseries.Mouse(vid, pid, dict(F.load_saved().get(device.ident, {})))], "rivalcfg"
        pointer = pointer_for(vid, pid) if kind == "mouse" else None
        parts += [pointer] if pointer else []
        out.append(Device(pid, vid, name, kind, parts, note_for(vid, kind, driver)))
    return out
