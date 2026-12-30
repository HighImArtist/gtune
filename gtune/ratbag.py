"""Mice libratbag knows (SteelSeries, ASUS, Roccat, Glorious and others), through its ratbagd service.
Profiles, DPI stages, report rate, buttons and lights are written to the mouse's own memory."""

import re

from . import bus
from .features import Setting

SERVICE = "org.freedesktop.ratbag1"
ROOT = "/org/freedesktop/ratbag1"
BUS = "--system"

NONE, BUTTON, SPECIAL, KEY, MACRO = 0, 1, 2, 3, 4
PRESS, RELEASE = 1, 2
LED_MODES = {0: "Off", 1: "Solid", 2: "Cycle", 3: "Breathe"}
SPECIAL_BASE = 1 << 30
SPECIALS = {
    1: "Double click",
    2: "Wheel left",
    3: "Wheel right",
    4: "Wheel up",
    5: "Wheel down",
    6: "Ratchet mode",
    7: "Next DPI stage",
    8: "Previous DPI stage",
    9: "DPI up",
    10: "DPI down",
    11: "Sniper DPI",
    12: "Default DPI",
    13: "Next profile",
    14: "Previous profile",
    15: "Profile up",
    16: "Profile down",
    17: "Second mode",
    18: "Show battery level",
}
BUTTONS = {1: "Left click", 2: "Right click", 3: "Middle click", 4: "Back", 5: "Forward"}


def _props(path, kind):
    return bus.properties(BUS, SERVICE, path, f"{SERVICE}.{kind}")


def _set(path, kind, name, signature, *args):
    bus.set_property(BUS, SERVICE, path, f"{SERVICE}.{kind}", name, signature, *args)


def mice():
    """{(vendor, product): object path} for every mouse ratbagd drives; empty without ratbagd."""
    try:
        paths = bus.properties(BUS, SERVICE, ROOT, f"{SERVICE}.Manager").get("Devices", [])
        found = {}
        for path in paths:
            model = _props(path, "Device").get("Model", "")
            match = re.match(r"\w+:([0-9a-f]{4}):([0-9a-f]{4})", model)
            if match:
                found[int(match[1], 16), int(match[2], 16)] = path
        return found
    except (bus.BusError, ValueError):
        return {}


def binding_text(value):
    """A button's mapping as one string: "button:1", "special:...", "key:30", "macro:+29 +46 -46 -29"."""
    kind, arg = value
    if kind == NONE:
        return "none"
    if kind == MACRO:
        return "macro:" + " ".join(("+" if t == PRESS else "-") + str(k) for t, k in arg if t in (PRESS, RELEASE))
    return f"{ {BUTTON: 'button', SPECIAL: 'special', KEY: 'key'}[kind]}:{arg}"


def mapping_args(text):
    """The busctl arguments for the (uv) mapping behind such a string."""
    kind, _, arg = text.partition(":")
    if kind == "none":
        return [NONE, "u", 0]
    if kind == "macro":
        events = [(PRESS if e[0] == "+" else RELEASE, int(e[1:])) for e in arg.split()]
        return [MACRO, "a(uu)", len(events), *[n for event in events for n in event]]
    return [{"button": BUTTON, "special": SPECIAL, "key": KEY}[kind], "u", int(arg)]


class Mouse:
    """One mouse. Settings act on the profile that is active; choosing another rebuilds the page."""

    def __init__(self, path):
        self.path = path

    def battery(self):
        return None

    def firmware(self):
        return _props(self.path, "Device").get("FirmwareVersion") or None

    def _commit(self):
        bus.call(BUS, SERVICE, self.path, f"{SERVICE}.Device", "Commit")

    def _setting(self, key, label, group, kind, value, write, **extra):
        """ratbagd stores what it is given on the mouse, so nothing is kept or sent again by GTune."""

        def save(_dev, new):
            write(new)
            self._commit()

        return Setting(key, label, group, kind, lambda _d: value, save, remember=False, reapply=False, **extra)

    def settings(self):
        paths = _props(self.path, "Device").get("Profiles", [])
        profiles = [(path, _props(path, "Profile")) for path in paths]
        profiles = [(path, p) for path, p in profiles if not p.get("Disabled")]
        if not profiles:
            return []
        active, profile = next(((path, p) for path, p in profiles if p.get("IsActive")), profiles[0])
        out = []
        if len(profiles) > 1:

            def activate(path):
                bus.call(BUS, SERVICE, path, f"{SERVICE}.Profile", "SetActive")

            choices = [(path, p.get("Name") or f"Profile {p['Index'] + 1}") for path, p in profiles]
            out.append(
                self._setting(
                    "profile", "Profile", "Profile", "choice", active, activate, choices=choices, reload=True
                )
            )
        return out + self._pointer(active, profile) + self._buttons(profile) + self._lights(profile)

    def _pointer(self, active, profile):
        out = []
        stages = [(path, _props(path, "Resolution")) for path in profile.get("Resolutions", [])]
        usable = [(path, r) for path, r in stages if not r.get("IsDisabled")]
        if len(usable) > 1:

            def use(path):
                bus.call(BUS, SERVICE, path, f"{SERVICE}.Resolution", "SetActive")

            current = next((path for path, r in usable if r.get("IsActive")), usable[0][0])
            choices = [(path, f"Stage {r['Index'] + 1}") for path, r in usable]
            out.append(
                self._setting("stage", "DPI stage in use", "Pointer", "choice", current, use, choices=choices)
            )
        for path, stage in stages:
            dpi = stage.get("Resolution")
            both = isinstance(dpi, list)  # separate X and Y; GTune sets them together

            off = bool(stage.get("IsDisabled"))

            def write(value, path=path, both=both, off=off):
                if not value:
                    _set(path, "Resolution", "IsDisabled", "b", "true")
                    return
                if off:
                    _set(path, "Resolution", "IsDisabled", "b", "false")
                signature = ("(uu)", value, value) if both else ("u", value)
                _set(path, "Resolution", "Resolution", "v", *signature)

            out.append(
                self._setting(
                    f"dpi{stage['Index']}",
                    f"Stage {stage['Index'] + 1}",
                    "Pointer",
                    "choice",
                    0 if off else dpi[0] if both else dpi,
                    write,
                    choices=[(0, "Off")] + [(v, f"{v} DPI") for v in stage.get("Resolutions", [])],
                    reload=True,
                )
            )
        rates = profile.get("ReportRates", [])
        if len(rates) > 1:
            out.append(
                self._setting(
                    "report_rate",
                    "Report rate",
                    "Pointer",
                    "choice",
                    profile.get("ReportRate"),
                    lambda v: _set(active, "Profile", "ReportRate", "u", v),
                    choices=[(hz, f"{hz} Hz") for hz in rates],
                )
            )
        if profile.get("AngleSnapping", -1) >= 0:
            out.append(
                self._setting(
                    "angle_snapping",
                    "Angle snapping",
                    "Pointer",
                    "toggle",
                    bool(profile["AngleSnapping"]),
                    lambda on: _set(active, "Profile", "AngleSnapping", "i", int(on)),
                )
            )
        if profile.get("Debounce", -1) >= 0 and len(profile.get("Debounces", [])) > 1:
            out.append(
                self._setting(
                    "debounce",
                    "Debounce time",
                    "Pointer",
                    "choice",
                    profile["Debounce"],
                    lambda v: _set(active, "Profile", "Debounce", "i", v),
                    choices=[(ms, f"{ms} ms") for ms in profile["Debounces"]],
                )
            )
        return out

    def _buttons(self, profile):
        out = []
        for path in profile.get("Buttons", []):
            button = _props(path, "Button")
            allowed = button.get("ActionTypes", [])
            choices = [("none", "Disabled")] if NONE in allowed else []
            if BUTTON in allowed:
                choices += [(f"button:{n}", text) for n, text in BUTTONS.items()]
            if SPECIAL in allowed:
                choices += [(f"special:{SPECIAL_BASE + n}", text) for n, text in SPECIALS.items()]
            number = button["Index"] + 1
            out.append(
                self._setting(
                    f"button{number}",
                    f"Button {number}",
                    "Buttons and keys",
                    "binding",
                    binding_text(button.get("Mapping", [NONE, 0])),
                    lambda text, path=path: _set(path, "Button", "Mapping", "(uv)", *mapping_args(text)),
                    choices=choices,
                    records=MACRO in allowed,
                )
            )
        return out

    def _lights(self, profile):
        out = []
        for path in profile.get("Leds", []):
            led = _props(path, "Led")
            number = led["Index"] + 1
            modes = [(m, LED_MODES[m]) for m in led.get("Modes", []) if m in LED_MODES]
            if len(modes) > 1:

                def write(value, path=path):
                    color = str(value.get("color", "#00b8fc")).lstrip("#")
                    _set(path, "Led", "Color", "(uuu)", *(int(color[i : i + 2], 16) for i in (0, 2, 4)))
                    _set(path, "Led", "Mode", "u", value["effect"])

                current = {"effect": led.get("Mode"), "color": "#{:02x}{:02x}{:02x}".format(*led.get("Color", (0, 0, 0)))}
                out.append(
                    self._setting(
                        f"led{number}",
                        f"Light {number}",
                        "Lighting",
                        "light",
                        current,
                        write,
                        choices=modes,
                        colorless=(0, 2),
                    )
                )
            out.append(
                self._setting(
                    f"led{number}_brightness",
                    f"Light {number} brightness",
                    "Lighting",
                    "range",
                    led.get("Brightness", 255),
                    lambda v, path=path: _set(path, "Led", "Brightness", "u", v),
                    lo=0,
                    hi=255,
                    step=5,
                    fmt=lambda v: f"{round(v / 2.55)}%",
                )
            )
        return out
