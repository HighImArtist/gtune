"""Settings built from what a device says it can do. Each HID++ feature GTune knows becomes one or
more controls (a switch, a choice, a slider or a light), so a mouse or keyboard nobody has tested here
still gets the settings it supports. Function numbers and byte layouts follow Solaar's
settings_templates.py and hidpp20.py, which are exercised on far more hardware than GTune is.

Most of these settings live in the device only until it loses power, so what you choose is also kept
in ~/.config/gtune/devices.json and sent again when the device is next seen."""

import json
import os
import struct
from dataclasses import dataclass, field

from .hidpp import FEATURE_FW_INFO, HidppError

STORE = os.path.expanduser("~/.config/gtune/devices.json")

F_BATTERY_STATUS, F_BATTERY_VOLTAGE, F_UNIFIED_BATTERY, F_ADC = 0x1000, 0x1001, 0x1004, 0x1F20
F_BACKLIGHT2, F_CONTROLS = 0x1982, 0x1B04
F_SMARTSHIFT, F_SMARTSHIFT2, F_HIRES_SCROLL, F_HIRES_WHEEL, F_THUMB_WHEEL = 0x2110, 0x2111, 0x2120, 0x2121, 0x2150
F_DPI, F_POINTER_SPEED = 0x2201, 0x2205
F_FN, F_FN_NEW, F_FN_K375S = 0x40A0, 0x40A2, 0x40A3
F_RATE, F_RATE_EXT, F_LEDS, F_ONBOARD, F_SIDETONE = 0x8060, 0x8061, 0x8070, 0x8100, 0x8300

GROUPS = ("Profile", "Pointer", "Scrolling", "Buttons and keys", "Keyboard", "Lighting", "Sound", "Device", "Desktop")


@dataclass
class Setting:
    key: str  # name in the saved settings
    label: str
    group: str
    kind: str  # toggle | choice | range | light | color | dpis | binding
    read: object  # read(dev) -> value, or None when the device cannot tell
    write: object  # write(dev, value)
    choices: list = field(default_factory=list)  # [(value, text)] for choice; effects for light
    lo: int = 0
    hi: int = 0
    step: int = 1
    hint: str = ""
    fmt: object = None  # value -> text for a range
    remember: bool = True  # keep the choice in devices.json
    reapply: bool = True  # send it again when the device is next seen
    reload: bool = False  # changing it changes the other controls
    colorless: tuple = (0, 3)  # light effects that show no chosen colour
    records: bool = False  # a binding that also takes a recorded key combination
    count: int = 1  # how many values "dpis" may hold
    off: bool = False  # a colour that can also be switched off

    def text(self, value):
        return self.fmt(value) if self.fmt else str(value)


# ----------------------------------------------------------------------------- pointer


def _dpi(dev, device):
    values = dev.dpi_range()
    if isinstance(values, tuple):
        lo, hi, step = values
        return [
            Setting(
                "dpi",
                "Sensitivity",
                "Pointer",
                "range",
                lambda d: d.get_dpi(),
                lambda d, v: d.set_dpi(int(v)),
                lo=lo,
                hi=hi,
                step=step,
                fmt=lambda v: f"{v} DPI",
            )
        ]
    if len(values) > 1:
        return [
            Setting(
                "dpi",
                "Sensitivity",
                "Pointer",
                "choice",
                lambda d: d.get_dpi(),
                lambda d, v: d.set_dpi(int(v)),
                choices=[(v, f"{v} DPI") for v in values],
            )
        ]
    return []


def _pointer_speed(dev, device):
    def read(d):
        return struct.unpack(">H", d.call(F_POINTER_SPEED, 0)[:2])[0]

    read(dev)
    return [
        Setting(
            "pointer_speed",
            "Pointer speed",
            "Pointer",
            "range",
            read,
            lambda d, v: d.call(F_POINTER_SPEED, 1, struct.pack(">H", int(v))),
            lo=0x2E,
            hi=0x1FF,
            step=1,
            fmt=lambda v: f"{v / 256:.2f}×",
            hint="Scales movement inside the device, on top of the DPI.",
        )
    ]


def _report_rate(dev, device):
    rates = sorted(dev.report_rates())
    if len(rates) < 2:
        return []
    return [
        Setting(
            "report_rate",
            "Report rate",
            "Pointer",
            "choice",
            lambda d: d.get_report_rate(),
            lambda d, v: d.set_report_rate(int(v)),
            choices=[(hz, f"{hz} Hz") for hz in rates],
        )
    ]


EXT_RATES = ["125 Hz", "250 Hz", "500 Hz", "1000 Hz", "2000 Hz", "4000 Hz", "8000 Hz"]


def _report_rate_ext(dev, device):
    flags = struct.unpack(">H", dev.call(F_RATE_EXT, 1)[:2])[0]
    choices = [(i, text) for i, text in enumerate(EXT_RATES) if flags & (1 << i)]
    if len(choices) < 2:
        return []
    return [
        Setting(
            "report_rate_ext",
            "Report rate",
            "Pointer",
            "choice",
            lambda d: d.call(F_RATE_EXT, 2)[0],
            lambda d, v: d.call(F_RATE_EXT, 3, bytes([int(v)])),
            choices=choices,
        )
    ]


# ----------------------------------------------------------------------------- scrolling


def _smartshift(feature, read_fn, write_fn):
    def build(dev, device):
        dev.call(feature, read_fn)
        return [
            Setting(
                "wheel_mode",
                "Scroll wheel",
                "Scrolling",
                "choice",
                lambda d: d.call(feature, read_fn)[0],
                lambda d, v: d.call(feature, write_fn, bytes([int(v)])),
                choices=[(2, "Ratchet"), (1, "Free spin")],
            ),
            Setting(
                "smartshift",
                "SmartShift",
                "Scrolling",
                "range",
                lambda d: max(1, min(50, d.call(feature, read_fn)[1])),
                lambda d, v: d.call(feature, write_fn, bytes([0, 255 if int(v) >= 50 else int(v)])),
                lo=1,
                hi=50,
                fmt=lambda v: "Always ratchet" if v >= 50 else str(v),
                hint="How fast you have to spin before the wheel lets go. At 50 it never does.",
            ),
        ]

    return build


def _flag(feature, read_fn, write_fn, byte, bit, key, label, group, hint=""):
    """A switch that is one bit in a small block the device reads and writes whole."""

    def read(d):
        return bool(d.call(feature, read_fn)[byte] & bit)

    def write(d, on):
        block = bytearray(d.call(feature, read_fn)[: byte + 1])
        block[byte] = (block[byte] | bit) if on else (block[byte] & ~bit & 0xFF)
        d.call(feature, write_fn, bytes(block))

    def build(dev, device):
        read(dev)
        return [Setting(key, label, group, "toggle", read, write, hint=hint)]

    return build


def _hires_wheel(dev, device):
    # Byte 0: bit 0 sends the wheel to software instead of the PC (left alone), bit 1 resolution, bit 2 direction.
    return _flag(F_HIRES_WHEEL, 1, 2, 0, 0x04, "wheel_invert", "Reverse scroll direction", "Scrolling")(
        dev, device
    ) + _flag(
        F_HIRES_WHEEL,
        1,
        2,
        0,
        0x02,
        "wheel_hires",
        "High-resolution scrolling",
        "Scrolling",
        "Smoother scrolling in apps that support it.",
    )(dev, device)


# ----------------------------------------------------------------------------- keyboard


def _fn_swap(feature, prefix=b""):
    skip = len(prefix)

    def build(dev, device):
        def read(d):
            return bool(d.call(feature, 0, prefix)[skip] & 1)

        read(dev)
        return [
            Setting(
                "fn_swap",
                "Media keys first",
                "Keyboard",
                "toggle",
                read,
                lambda d, on: d.call(feature, 1, prefix + bytes([1 if on else 0])),
                hint="On: the top row does volume, brightness and so on, and Fn gives F1 to F12. Off: the reverse.",
            )
        ]

    return build


def _backlight(dev, device):
    """Backlight2: one block holds on/off, the mode, the level and three timeouts (little endian)."""

    def state(d):
        enabled, options, supported, _effects, level, dho, dhi, dpow = struct.unpack(
            "<BBBHBHHH", d.call(F_BACKLIGHT2, 0)[:12]
        )
        return {
            "enabled": enabled,
            "options": options,
            "supported": supported,
            "level": level,
            "times": (dho, dhi, dpow),
        }

    def store(d, s):
        mode = (s["options"] >> 3) & 0x03
        d.call(
            F_BACKLIGHT2,
            1,
            struct.pack("<BBBBHHH", s["enabled"], s["options"], 0xFF, s["level"] if mode == 3 else 0, *s["times"]),
        )

    def set_enabled(d, on):
        s = state(d)
        s["enabled"] = 1 if on else 0
        store(d, s)

    def set_mode(d, mode):
        s = state(d)
        s["options"] = (s["options"] & 0x07) | (int(mode) << 3)
        store(d, s)

    def set_level(d, level):
        s = state(d)
        s["options"] = (s["options"] & 0x07) | (3 << 3)  # a level only holds in manual mode
        s["level"] = int(level)
        store(d, s)

    first = state(dev)
    out = [Setting("backlight", "Backlight", "Lighting", "toggle", lambda d: bool(state(d)["enabled"]), set_enabled)]
    auto, manual = first["supported"] & 0x08, first["supported"] & 0x20
    if auto and manual:
        out.append(
            Setting(
                "backlight_mode",
                "Brightness",
                "Lighting",
                "choice",
                lambda d: (state(d)["options"] >> 3) & 0x03,
                set_mode,
                choices=[(1, "Automatic"), (3, "Manual")],
            )
        )
    if manual:
        levels = dev.call(F_BACKLIGHT2, 2)[0]
        if levels > 1:
            out.append(
                Setting(
                    "backlight_level",
                    "Backlight level",
                    "Lighting",
                    "range",
                    lambda d: state(d)["level"],
                    set_level,
                    lo=0,
                    hi=levels - 1,
                    hint="Used in manual mode.",
                )
            )
    return out


# ----------------------------------------------------------------------------- lighting

LED_EFFECTS = {0x00: "Off", 0x01: "Fixed", 0x03: "Cycle", 0x0A: "Breathe"}
LED_ZONES = {0x01: "Main lighting", 0x02: "Logo", 0x03: "Left side", 0x04: "Right side", 0x05: "All lighting"}


def led_params(effect, rgb):
    """The ten parameter bytes of a zone effect."""
    p = bytearray(10)
    if effect == 0x01:
        p[0:3] = bytes(rgb)
    elif effect == 0x03:
        struct.pack_into(">H", p, 5, 8000)  # period, ms
        p[7] = 100  # brightness
    elif effect == 0x0A:
        p[0:3] = bytes(rgb)
        struct.pack_into(">H", p, 3, 4000)
        p[6] = 100
    return bytes(p)


def _leds(dev, device):
    """Colour LED effects: per zone, the effects the device lists for it."""
    out = []
    for zone in range(dev.call(F_LEDS, 0)[0]):
        info = dev.call(F_LEDS, 1, bytes([zone, 0xFF, 0]))
        location, count = struct.unpack(">H", info[1:3])[0], info[3]
        slots = {}  # effect id -> its number in this zone
        for e in range(count):
            slots.setdefault(struct.unpack(">H", dev.call(F_LEDS, 2, bytes([zone, e, 0]))[2:4])[0], e)
        effects = [(eid, text) for eid, text in LED_EFFECTS.items() if eid in slots]
        if len(effects) < 2:
            continue

        def write(d, value, zone=zone, slots=slots):
            effect = int(value.get("effect", 1))
            if effect not in slots:
                return
            color = str(value.get("color", "#00b8fc")).lstrip("#")
            rgb = tuple(int(color[i : i + 2], 16) for i in (0, 2, 4))
            try:
                d.call(F_LEDS, 8, b"\x01")  # let software set the LEDs
            except HidppError:
                pass
            d.call(F_LEDS, 3, bytes([zone, slots[effect]]) + led_params(effect, rgb))

        out.append(
            Setting(
                f"led{zone}",
                LED_ZONES.get(location, f"Lighting zone {zone + 1}"),
                "Lighting",
                "light",
                lambda d: None,
                write,
                choices=effects,
            )
        )
    return out


# ----------------------------------------------------------------------------- buttons and keys

CONTROL_NAMES = {
    0x0050: "Left click",
    0x0051: "Right click",
    0x0052: "Middle click",
    0x0053: "Back",
    0x0056: "Forward",
    0x005B: "Wheel tilt left",
    0x005D: "Wheel tilt right",
    0x006E: "Show desktop",
    0x006F: "Lock screen",
    0x00BA: "App switcher",
    0x00BF: "Screenshot",
    0x00C3: "Gesture button",
    0x00C4: "Wheel mode button",
    0x00C7: "Brightness down",
    0x00C8: "Brightness up",
    0x00D0: "Gesture button",
    0x00D7: "Virtual gesture button",
    0x00E0: "Task view",
    0x00E2: "Backlight down",
    0x00E3: "Backlight up",
    0x00E4: "Previous track",
    0x00E5: "Play / pause",
    0x00E6: "Next track",
    0x00E7: "Mute",
    0x00E8: "Volume down",
    0x00E9: "Volume up",
    0x00ED: "DPI change",
    0x00FD: "DPI switch",
    0x0103: "Dictation",
    0x0108: "Emoji",
    0x010A: "Screenshot",
    0x011C: "Mute microphone",
    0x000A: "Calculator",
}
for _i in range(19):
    CONTROL_NAMES.setdefault(0x0070 + _i, f"Fn+F{_i + 1}")
CONTROL_NAMES.update({0x0059: "Button 6", 0x005A: "Button 7", 0x005C: "Button 8"})
for _i in range(9, 25):
    CONTROL_NAMES.setdefault(0x005E + _i - 9, f"Button {_i}")
REPROGRAMMABLE, VIRTUAL = 0x10, 0x80
MAX_CONTROLS = 24


def control_name(cid):
    return CONTROL_NAMES.get(cid, f"Control {cid:#06x}")


def _controls(dev, device):
    """Buttons and keys the device lets software remap, each to the controls of the groups it accepts."""
    count = dev.call(F_CONTROLS, 0)[0]
    infos = []
    for i in range(count):
        cid, _task, flags, _pos, group, gmask = struct.unpack(">HHBBBB", dev.call(F_CONTROLS, 1, bytes([i]))[:8])
        infos.append((cid, flags, group, gmask))
    out = []
    for cid, flags, _group, gmask in infos:
        if not flags & REPROGRAMMABLE or flags & VIRTUAL or not gmask:
            continue
        targets = [t for t, _f, g, _m in infos if g and (gmask >> (g - 1)) & 1 and t != cid]
        if not targets:
            continue

        def read(d, cid=cid):
            mapped = struct.unpack(">H", d.call(F_CONTROLS, 2, struct.pack(">H", cid))[3:5])[0]
            return mapped or cid

        out.append(
            Setting(
                f"control_{cid:04x}",
                control_name(cid),
                "Buttons and keys",
                "choice",
                read,
                lambda d, v, cid=cid: d.call(F_CONTROLS, 3, struct.pack(">HBH", cid, 0, int(v))),
                choices=[(cid, "Its own action")] + [(t, control_name(t)) for t in targets],
            )
        )
        if len(out) >= MAX_CONTROLS:
            break
    return out


# ----------------------------------------------------------------------------- sound, device


def _sidetone(dev, device):
    dev.call(F_SIDETONE, 0)
    return [
        Setting(
            "sidetone",
            "Sidetone",
            "Sound",
            "range",
            lambda d: d.call(F_SIDETONE, 0)[0],
            lambda d, v: d.call(F_SIDETONE, 1, bytes([int(v)])),
            lo=0,
            hi=100,
            fmt=lambda v: f"{v}%",
            hint="Hear your own voice in the headset.",
        )
    ]


def _onboard_mode(dev, device):
    dev.call(F_ONBOARD, 2)
    return [
        Setting(
            "onboard_mode",
            "Use the profile stored in the device",
            "Device",
            "toggle",
            lambda d: d.call(F_ONBOARD, 2)[0] == 1,
            lambda d, on: d.call(F_ONBOARD, 1, bytes([1 if on else 2])),
            hint="While this is on, the device follows its own stored profile and may ignore the settings here.",
        )
    ]


BUILDERS = [
    (F_DPI, _dpi),
    (F_POINTER_SPEED, _pointer_speed),
    (F_RATE, _report_rate),
    (F_RATE_EXT, _report_rate_ext),
    (F_SMARTSHIFT, _smartshift(F_SMARTSHIFT, 0, 1)),
    (F_SMARTSHIFT2, _smartshift(F_SMARTSHIFT2, 1, 2)),
    (F_HIRES_WHEEL, _hires_wheel),
    (F_HIRES_SCROLL, _flag(F_HIRES_SCROLL, 0, 1, 0, 0x01, "scroll_hires", "High-resolution scrolling", "Scrolling")),
    (F_THUMB_WHEEL, _flag(F_THUMB_WHEEL, 1, 2, 1, 0x01, "thumb_invert", "Reverse thumb wheel", "Scrolling")),
    (F_CONTROLS, _controls),
    (F_FN, _fn_swap(F_FN)),
    (F_FN_NEW, _fn_swap(F_FN_NEW)),
    (F_FN_K375S, _fn_swap(F_FN_K375S, b"\xff")),
    (F_BACKLIGHT2, _backlight),
    (F_LEDS, _leds),
    (F_SIDETONE, _sidetone),
    (F_ONBOARD, _onboard_mode),
]


def build(device, dev):
    """The settings this device supports, in panel order. A feature that does not answer the way it
    should is left out instead of taking the page down."""
    out = []
    for feature, builder in BUILDERS:
        if not device.has(feature):
            continue
        try:
            out += builder(dev, device)
        except (HidppError, struct.error, IndexError, ValueError):
            continue
    return sorted(out, key=lambda s: GROUPS.index(s.group))


# ----------------------------------------------------------------------------- battery, firmware


def battery(device, dev):
    """{"level": percent or None, "charging": bool, "full": bool, "mv": millivolts or None}, or None
    for a device without a battery (or one that does not answer)."""
    try:
        if device.has(F_UNIFIED_BATTERY):
            level, _bars, status = dev.call(F_UNIFIED_BATTERY, 1)[:3]
            return {"level": level or None, "charging": status in (1, 2), "full": status == 3, "mv": None}
        if device.has(F_BATTERY_STATUS):
            level, _next, status = dev.call(F_BATTERY_STATUS, 0)[:3]
            return {"level": level or None, "charging": status in (1, 2, 4), "full": status == 3, "mv": None}
        if device.has(F_BATTERY_VOLTAGE):
            mv, flags = struct.unpack(">HB", dev.call(F_BATTERY_VOLTAGE, 0)[:3])
            charging = bool(flags & 0x80)
            return {"level": level_from_mv(mv), "charging": charging, "full": charging and bool(flags & 0x02), "mv": mv}
        if device.has(F_ADC):
            mv, flags = struct.unpack(">HB", dev.call(F_ADC, 0)[:3])
            if not flags & 0x01:
                return None
            return {"level": level_from_mv(mv), "charging": bool(flags & 0x02), "full": False, "mv": mv}
    except HidppError:
        return None
    return None


LIION_CURVE = [
    (4186, 100),
    (4067, 90),
    (3989, 80),
    (3922, 70),
    (3859, 60),
    (3811, 50),
    (3778, 40),
    (3751, 30),
    (3717, 20),
    (3671, 10),
    (3646, 5),
    (3579, 2),
    (3500, 0),
]


def level_from_mv(mv):
    """Rough percent from a lithium cell's voltage (the table Solaar uses)."""
    if mv >= LIION_CURVE[0][0]:
        return 100
    for (v_hi, p_hi), (v_lo, p_lo) in zip(LIION_CURVE, LIION_CURVE[1:]):
        if mv >= v_lo:
            return round(p_lo + (p_hi - p_lo) * (mv - v_lo) / (v_hi - v_lo))
    return 0


def firmware(dev):
    """Main firmware version the way G HUB writes it, e.g. '127.3.10', or None."""
    try:
        e = bytes(dev.call(FEATURE_FW_INFO, 1, b"\x00"))
    except HidppError:
        return None
    digits = "".join(ch for ch in e[1:4].decode("ascii", "replace") if ch.isdigit())
    return f"{digits}{e[4]:x}.{e[5]:x}.{int.from_bytes(e[6:8], 'big'):x}"


# ----------------------------------------------------------------------------- remembered choices


def load_saved():
    try:
        with open(STORE) as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def remember(ident, key, value):
    data = load_saved()
    data.setdefault(ident, {})[key] = value
    os.makedirs(os.path.dirname(STORE), mode=0o700, exist_ok=True)
    with open(STORE, "w") as f:
        json.dump(data, f, indent=1)


def apply_saved(device, dev, settings=None):
    """Send the remembered choices to a device again. Returns how many were applied."""
    saved = load_saved().get(device.ident) or {}
    if not saved:
        return 0
    done = 0
    for setting in device.build(dev) if settings is None else settings:
        if not setting.reapply or setting.key not in saved:
            continue
        try:
            setting.write(dev, saved[setting.key])
            done += 1
        except (HidppError, ValueError, TypeError, AttributeError, IndexError, KeyError, OverflowError, struct.error):
            continue  # the file can be old or edited by hand: skip what does not fit
    return done
