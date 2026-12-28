"""Onboard profile memory (HID++ feature 0x8100) for Logitech gaming mice.

Layout follows the format libratbag documents for profile formats 1-5:

    0x00 report rate (ms)      0x01 default DPI slot    0x02 shift (sniper) DPI slot
    0x03 5 x DPI (u16 LE)      0x0D profile colour      0x10 power mode / 0x11 angle snapping
    0x20 16 x button binding   0x60 16 x G-Shift binding
    0xA0 name (48 bytes)       0xD0 2 x LED (11 bytes)  0xE6 2 x LED (power-save)
    last 2 bytes: CRC-CCITT (big endian) over the rest of the sector

Macros (macro format 1) live in the user sectors the profile directory does not use, one macro per
sector here, as a stream of items ended by 0xFF. The item layout follows cvuchener/hidpp's
MacroFormat.cpp (verified there on a G502) and the PRO X 2 notes in jonanthann/reverselogitech:

    0x40 hi lo    wait (ms, big endian)        0x43 mods key   key down     0x44 mods key   key up
    0x41 hi lo    mouse buttons down (mask)    0x42 hi lo      mouse buttons up
    0x02          repeat while the button is held              0x03         repeat until pressed again
    0xFF          end

A button plays one with the binding 00 <sector> <offset, u16 big endian>.
"""

import json
import os
import struct
import time
from dataclasses import dataclass

from .hidpp import FEATURE_ONBOARD_PROFILES, HidppError

MODE_ONBOARD = 1
MODE_HOST = 2
ROM_FLAG = 0x0100

OFF_RATE, OFF_DEFAULT_DPI, OFF_SHIFT_DPI, OFF_DPI = 0x00, 0x01, 0x02, 0x03
OFF_BUTTONS, OFF_GSHIFT, OFF_NAME, OFF_LEDS = 0x20, 0x60, 0xA0, 0xD0
DPI_SLOTS = 5
BUTTON_SLOTS = 16
NAME_LEN = 48
LED_LEN = 11
LED_ZONES = 2

SPECIALS = {
    0x01: "Scroll left",
    0x02: "Scroll right",
    0x03: "DPI up",
    0x04: "DPI down",
    0x05: "DPI cycle",
    0x06: "DPI default",
    0x07: "DPI shift (sniper)",
    0x08: "Next profile",
    0x09: "Previous profile",
    0x0A: "Cycle profile",
    0x0B: "G-Shift",
}

CONSUMER = {
    0x00CD: "Play / pause",
    0x00B5: "Next track",
    0x00B6: "Previous track",
    0x00B7: "Stop",
    0x00E9: "Volume up",
    0x00EA: "Volume down",
    0x00E2: "Mute",
    0x0192: "Calculator",
    0x0194: "File manager",
    0x0196: "Browser",
    0x0223: "Browser home",
    0x0224: "Browser back",
    0x0225: "Browser forward",
    0x006F: "Brightness up",
    0x0070: "Brightness down",
}

MOUSE_BUTTONS = {1: "Left click", 2: "Right click", 3: "Middle click", 4: "Back", 5: "Forward"}

# HID keyboard usage IDs for the keys people bind most; letters/digits/F-keys are generated.
KEY_USAGES = {}
for _i, _c in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ"):
    KEY_USAGES[_c] = 0x04 + _i
for _i, _c in enumerate("1234567890"):
    KEY_USAGES[_c] = 0x1E + _i
for _i in range(12):
    KEY_USAGES[f"F{_i + 1}"] = 0x3A + _i
for _i in range(12):
    KEY_USAGES[f"F{_i + 13}"] = 0x68 + _i
KEY_USAGES.update(
    {
        "Enter": 0x28,
        "Esc": 0x29,
        "Backspace": 0x2A,
        "Tab": 0x2B,
        "Space": 0x2C,
        "-": 0x2D,
        "=": 0x2E,
        "[": 0x2F,
        "]": 0x30,
        "\\": 0x31,
        ";": 0x33,
        "'": 0x34,
        "`": 0x35,
        ",": 0x36,
        ".": 0x37,
        "/": 0x38,
        "CapsLock": 0x39,
        "PrintScreen": 0x46,
        "ScrollLock": 0x47,
        "Pause": 0x48,
        "Insert": 0x49,
        "Home": 0x4A,
        "PageUp": 0x4B,
        "Delete": 0x4C,
        "End": 0x4D,
        "PageDown": 0x4E,
        "Right": 0x4F,
        "Left": 0x50,
        "Down": 0x51,
        "Up": 0x52,
        "Menu": 0x65,
        "Num0": 0x62,
        "Num1": 0x59,
        "Num2": 0x5A,
        "Num3": 0x5B,
        "Num4": 0x5C,
        "Num5": 0x5D,
        "Num6": 0x5E,
        "Num7": 0x5F,
        "Num8": 0x60,
        "Num9": 0x61,
        "Num/": 0x54,
        "Num*": 0x55,
        "Num-": 0x56,
        "Num+": 0x57,
        "NumEnter": 0x58,
        "NumLock": 0x53,
        "Num.": 0x63,
    }
)
KEY_NAMES = {v: k for k, v in KEY_USAGES.items()}

MODIFIERS = [
    (0x01, "Ctrl"),
    (0x02, "Shift"),
    (0x04, "Alt"),
    (0x08, "Super"),
    (0x10, "RCtrl"),
    (0x20, "RShift"),
    (0x40, "AltGr"),
    (0x80, "RSuper"),
]

# Linux key codes (evdev, the physical key) -> HID usage, so a recorded macro replays the same keys
# whatever the keyboard layout. Modifier keys map to their bit in the modifier byte instead.
EVDEV_USAGES = {
    1: 0x29,
    12: 0x2D,
    13: 0x2E,
    14: 0x2A,
    15: 0x2B,
    26: 0x2F,
    27: 0x30,
    28: 0x28,
    39: 0x33,
    40: 0x34,
    41: 0x35,
    43: 0x31,
    51: 0x36,
    52: 0x37,
    53: 0x38,
    55: 0x55,
    57: 0x2C,
    58: 0x39,
    69: 0x53,
    70: 0x47,
    74: 0x56,
    78: 0x57,
    82: 0x62,
    83: 0x63,
    86: 0x64,
    87: 0x44,
    88: 0x45,
    96: 0x58,
    98: 0x54,
    99: 0x46,
    102: 0x4A,
    103: 0x52,
    104: 0x4B,
    105: 0x50,
    106: 0x4F,
    107: 0x4D,
    108: 0x51,
    109: 0x4E,
    110: 0x49,
    111: 0x4C,
    119: 0x48,
    127: 0x65,
}
for _i in range(9):
    EVDEV_USAGES[2 + _i] = 0x1E + _i  # 1..9
EVDEV_USAGES[11] = 0x27  # 0
for _i, _c in enumerate("QWERTYUIOP"):
    EVDEV_USAGES[16 + _i] = KEY_USAGES[_c]
for _i, _c in enumerate("ASDFGHJKL"):
    EVDEV_USAGES[30 + _i] = KEY_USAGES[_c]
for _i, _c in enumerate("ZXCVBNM"):
    EVDEV_USAGES[44 + _i] = KEY_USAGES[_c]
for _i in range(10):
    EVDEV_USAGES[59 + _i] = 0x3A + _i  # F1..F10
for _i in range(12):
    EVDEV_USAGES[183 + _i] = 0x68 + _i  # F13..F24
for _i, _code in enumerate((79, 80, 81, 75, 76, 77, 71, 72, 73)):
    EVDEV_USAGES[_code] = 0x59 + _i  # keypad 1..9
EVDEV_MODIFIERS = {29: 0x01, 42: 0x02, 56: 0x04, 125: 0x08, 97: 0x10, 54: 0x20, 100: 0x40, 126: 0x80}

LED_OFF, LED_ON, LED_CYCLE, LED_BREATHING = 0x00, 0x01, 0x03, 0x0A
LED_MODES = {LED_OFF: "Off", LED_ON: "Static", LED_CYCLE: "Colour cycle", LED_BREATHING: "Breathing"}


def crc_ccitt(data):
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if crc & 0x8000 else (crc << 1)
            crc &= 0xFFFF
    return crc


def sector_crc_ok(data):
    return crc_ccitt(data[:-2]) == struct.unpack(">H", data[-2:])[0]


def seal_sector(data):
    data = bytearray(data)
    struct.pack_into(">H", data, len(data) - 2, crc_ccitt(data[:-2]))
    return bytes(data)


@dataclass
class Binding:
    raw: bytes

    @classmethod
    def mouse(cls, n):
        return cls(bytes([0x80, 0x01]) + struct.pack(">H", 1 << (n - 1)))

    @classmethod
    def key(cls, modifiers, usage):
        return cls(bytes([0x80, 0x02, modifiers & 0xFF, usage & 0xFF]))

    @classmethod
    def consumer(cls, usage):
        return cls(bytes([0x80, 0x03]) + struct.pack(">H", usage))

    @classmethod
    def special(cls, code):
        return cls(bytes([0x90, code, 0x00, 0x00]))

    @classmethod
    def disabled(cls):
        return cls(b"\xff\x00\x00\x00")

    @classmethod
    def macro(cls, sector, offset=0):
        return cls(struct.pack(">BBH", 0x00, sector, offset))

    @property
    def macro_sector(self):
        return self.raw[1]

    @property
    def kind(self):
        t, sub = self.raw[0], self.raw[1]
        if t == 0x80 and sub == 0x01:
            return "mouse"
        if t == 0x80 and sub == 0x02:
            return "key"
        if t == 0x80 and sub == 0x03:
            return "consumer"
        if t == 0x90:
            return "special"
        if t == 0x00:
            return "macro"
        if t == 0xFF:
            return "disabled"
        return "unknown"

    @property
    def mouse_button(self):
        mask = struct.unpack(">H", self.raw[2:4])[0]
        return mask.bit_length() if mask else 0

    def describe(self):
        k = self.kind
        if k == "mouse":
            n = self.mouse_button
            return MOUSE_BUTTONS.get(n, f"Mouse button {n}")
        if k == "key":
            mods = [name for bit, name in MODIFIERS if self.raw[2] & bit]
            usage = self.raw[3]
            key = KEY_NAMES.get(usage, f"Key {usage:#04x}") if usage else ""
            return "+".join(mods + ([key] if key else [])) or "Nothing"
        if k == "consumer":
            usage = struct.unpack(">H", self.raw[2:4])[0]
            return CONSUMER.get(usage, f"Media {usage:#06x}")
        if k == "special":
            return SPECIALS.get(self.raw[1], f"Special {self.raw[1]:#04x}")
        if k == "macro":
            return f"Macro in slot {self.raw[1]}"
        if k == "disabled":
            return "Unassigned" if self.raw == b"\xff\xff\xff\xff" else "Disabled"
        return "Unknown " + self.raw.hex()


OP_REPEAT_HELD, OP_REPEAT_TOGGLE, OP_END = 0x02, 0x03, 0xFF
OP_DELAY, OP_BUTTON_DOWN, OP_BUTTON_UP, OP_KEY_DOWN, OP_KEY_UP = 0x40, 0x41, 0x42, 0x43, 0x44
OP_JUMP = 0x60
MACRO_OPS = {
    OP_DELAY: "delay",
    OP_BUTTON_DOWN: "button_down",
    OP_BUTTON_UP: "button_up",
    OP_KEY_DOWN: "key_down",
    OP_KEY_UP: "key_up",
}
MACRO_CODES = {v: k for k, v in MACRO_OPS.items()}
MACRO_REPEATS = {"once": None, "held": OP_REPEAT_HELD, "toggle": OP_REPEAT_TOGGLE}
MAX_DELAY = 0xFFFF
MIN_LOOP_MS = 20  # a repeating macro without a pause would flood the PC with keys


def op_length(op):
    """Bytes an item takes, opcode included: the top three bits of the opcode give the size class."""
    return {0x00: 1, 0x20: 2, 0x40: 3, 0x60: 5}.get(op & 0xE0, 1)


@dataclass
class Step:
    """One macro item. kind: delay (value = ms), key_down / key_up (mods = modifier bits, value = HID
    usage, either may be 0), button_down / button_up (value = mouse button number, 1 = left), or
    other (raw = an item GTune does not edit; it is written back untouched)."""

    kind: str
    value: int = 0
    mods: int = 0
    raw: bytes = b""

    def encode(self):
        if self.kind == "other":
            return bytes(self.raw)
        op = MACRO_CODES[self.kind]
        if self.kind == "delay":
            return struct.pack(">BH", op, max(1, min(MAX_DELAY, int(self.value))))
        if self.kind in ("button_down", "button_up"):
            return struct.pack(">BH", op, 1 << (self.value - 1))
        return bytes([op, self.mods & 0xFF, self.value & 0xFF])

    def describe(self):
        if self.kind == "delay":
            return f"Wait {self.value} ms"
        if self.kind == "other":
            return "Other step (" + bytes(self.raw).hex() + ")"
        if self.kind.startswith("button"):
            what = MOUSE_BUTTONS.get(self.value, f"Mouse button {self.value}")
        else:
            names = [name for bit, name in MODIFIERS if self.mods & bit]
            if self.value:
                names.append(KEY_NAMES.get(self.value, f"Key {self.value:#04x}"))
            what = "+".join(names) or "Nothing"
        return ("Press " if self.kind.endswith("down") else "Release ") + what


@dataclass
class Macro:
    steps: list
    repeat: str = "once"  # once | held (while the button is held) | toggle (until pressed again)

    def encode(self):
        out = b"".join(step.encode() for step in self.steps)
        op = MACRO_REPEATS[self.repeat]
        return out + (bytes([op]) if op is not None else b"") + bytes([OP_END])

    @classmethod
    def decode(cls, data, offset=0):
        """Parse the macro that starts at `offset`. Raises ValueError for one that leaves its sector."""
        steps, repeat, i = [], "once", offset
        while True:
            if i >= len(data) - 2:
                raise ValueError("macro has no end")
            op = data[i]
            if op == OP_END:
                return cls(steps, repeat)
            size = op_length(op)
            item = bytes(data[i : i + size])
            i += size
            if op == OP_JUMP:
                raise ValueError("macro continues in another sector")
            if op in (OP_REPEAT_HELD, OP_REPEAT_TOGGLE) and data[i] == OP_END:
                repeat = "held" if op == OP_REPEAT_HELD else "toggle"
            elif op == OP_DELAY:
                steps.append(Step("delay", struct.unpack(">H", item[1:])[0]))
            elif op in (OP_BUTTON_DOWN, OP_BUTTON_UP):
                mask = struct.unpack(">H", item[1:])[0]
                if mask and mask & (mask - 1) == 0:
                    steps.append(Step(MACRO_OPS[op], mask.bit_length()))
                else:
                    steps.append(Step("other", raw=item))
            elif op in (OP_KEY_DOWN, OP_KEY_UP):
                steps.append(Step(MACRO_OPS[op], item[2], item[1]))
            else:
                steps.append(Step("other", raw=item))

    def tidied(self):
        """A copy that is safe to store: everything pressed gets released at the end, waits are merged
        and split to what one item can hold, and a repeating macro always has a pause in it."""
        steps, held_keys, held_mods, held_buttons = [], [], 0, []
        for step in self.steps:
            if step.kind == "delay":
                ms = int(step.value)
                if ms <= 0:
                    continue
                if steps and steps[-1].kind == "delay" and steps[-1].value + ms <= MAX_DELAY:
                    steps[-1] = Step("delay", steps[-1].value + ms)
                    continue
                while ms > 0:
                    steps.append(Step("delay", min(ms, MAX_DELAY)))
                    ms -= MAX_DELAY
                continue
            steps.append(Step(step.kind, step.value, step.mods, step.raw))
            if step.kind == "key_down":
                held_mods |= step.mods
                if step.value and step.value not in held_keys:
                    held_keys.append(step.value)
            elif step.kind == "key_up":
                held_mods &= ~step.mods
                if step.value in held_keys:
                    held_keys.remove(step.value)
            elif step.kind == "button_down" and step.value not in held_buttons:
                held_buttons.append(step.value)
            elif step.kind == "button_up" and step.value in held_buttons:
                held_buttons.remove(step.value)
        while steps and steps[-1].kind == "delay" and self.repeat == "once":
            steps.pop()  # a wait after the last step does nothing
        for usage in reversed(held_keys):
            steps.append(Step("key_up", usage))
        if held_mods:
            steps.append(Step("key_up", 0, held_mods))
        for button in reversed(held_buttons):
            steps.append(Step("button_up", button))
        if self.repeat != "once" and sum(s.value for s in steps if s.kind == "delay") < MIN_LOOP_MS:
            steps.append(Step("delay", MIN_LOOP_MS))
        return Macro(steps, self.repeat)

    def describe(self, limit=5):
        """Short summary: the key strokes in order (Ctrl+C, V, Left click), waits left out."""
        parts, mods, lone = [], 0, 0
        for step in self.steps:
            if step.kind == "key_down":
                mods |= step.mods
                lone |= step.mods
                if step.value:
                    names = [name for bit, name in MODIFIERS if mods & bit]
                    parts.append("+".join(names + [KEY_NAMES.get(step.value, f"Key {step.value:#04x}")]))
                    lone = 0
            elif step.kind == "key_up":
                if lone & step.mods:  # a modifier tapped on its own
                    parts.append("+".join(name for bit, name in MODIFIERS if lone & step.mods & bit))
                    lone &= ~step.mods
                mods &= ~step.mods
            elif step.kind == "button_down":
                parts.append(MOUSE_BUTTONS.get(step.value, f"Mouse button {step.value}"))
        text = ", ".join(parts[:limit]) + (" …" if len(parts) > limit else "")
        return text or "Empty"


@dataclass
class Led:
    raw: bytearray

    @property
    def mode(self):
        return self.raw[0]

    @property
    def color(self):
        if self.mode in (LED_ON, LED_BREATHING):
            return tuple(self.raw[1:4])
        return (255, 255, 255)

    @property
    def period_ms(self):
        if self.mode == LED_CYCLE:
            return struct.unpack(">H", self.raw[6:8])[0]
        if self.mode == LED_BREATHING:
            return struct.unpack(">H", self.raw[4:6])[0]
        return 0

    @property
    def brightness(self):
        """Percent, 1-100. The device stores 0 for full brightness."""
        if self.mode == LED_CYCLE:
            value = self.raw[8]
        elif self.mode == LED_BREATHING:
            value = self.raw[7]
        else:
            return 100
        return value or 100

    def set(self, mode, color=(255, 255, 255), period_ms=8000, brightness=100):
        raw = bytearray(LED_LEN)
        raw[0] = mode
        brightness = 0 if brightness >= 100 else max(1, int(brightness))
        if mode == LED_ON:
            raw[1:4] = bytes(color)
        elif mode == LED_CYCLE:
            struct.pack_into(">H", raw, 6, period_ms)
            raw[8] = brightness
        elif mode == LED_BREATHING:
            raw[1:4] = bytes(color)
            struct.pack_into(">H", raw, 4, period_ms)
            raw[6] = 0x00  # default waveform
            raw[7] = brightness
        self.raw = raw


@dataclass
class Profile:
    index: int
    sector: int
    enabled: bool
    data: bytearray
    from_rom: bool = False
    button_count: int = 11

    @property
    def report_rate_hz(self):
        ms = self.data[OFF_RATE]
        return 1000 // ms if ms and ms != 0xFF else 1000

    @report_rate_hz.setter
    def report_rate_hz(self, hz):
        self.data[OFF_RATE] = max(1, 1000 // hz)

    @property
    def dpis(self):
        out = []
        for i in range(DPI_SLOTS):
            v = struct.unpack_from("<H", self.data, OFF_DPI + 2 * i)[0]
            out.append(0 if v in (0, 0xFFFF) else v)
        return out

    @dpis.setter
    def dpis(self, values):
        for i in range(DPI_SLOTS):
            v = values[i] if i < len(values) else 0
            struct.pack_into("<H", self.data, OFF_DPI + 2 * i, v or 0)

    @property
    def default_dpi_slot(self):
        return self.data[OFF_DEFAULT_DPI]

    @default_dpi_slot.setter
    def default_dpi_slot(self, i):
        self.data[OFF_DEFAULT_DPI] = i

    @property
    def shift_dpi_slot(self):
        return self.data[OFF_SHIFT_DPI]

    @shift_dpi_slot.setter
    def shift_dpi_slot(self, i):
        self.data[OFF_SHIFT_DPI] = i

    def binding(self, button, gshift=False):
        base = OFF_GSHIFT if gshift else OFF_BUTTONS
        return Binding(bytes(self.data[base + 4 * button : base + 4 * button + 4]))

    def set_binding(self, button, binding, gshift=False):
        base = OFF_GSHIFT if gshift else OFF_BUTTONS
        self.data[base + 4 * button : base + 4 * button + 4] = binding.raw

    @property
    def name(self):
        raw = bytes(self.data[OFF_NAME : OFF_NAME + NAME_LEN])
        if raw[:2] in (b"\xff\xff", b"\x00\x00"):
            return ""
        if all(b == 0 for b in raw[1::2][:4]):
            text = raw.decode("utf-16-le", "replace")
        else:
            text = raw.decode("latin-1")
        return text.split("\x00", 1)[0].rstrip("￿\xff")

    @name.setter
    def name(self, text):
        encoded = text.encode("utf-16-le")[: NAME_LEN - 2]
        self.data[OFF_NAME : OFF_NAME + NAME_LEN] = encoded.ljust(NAME_LEN, b"\x00")

    def led(self, zone):
        off = OFF_LEDS + LED_LEN * zone
        return Led(bytearray(self.data[off : off + LED_LEN]))

    def set_led(self, zone, led):
        off = OFF_LEDS + LED_LEN * zone
        self.data[off : off + LED_LEN] = led.raw

    def sealed(self):
        return seal_sector(self.data)


@dataclass
class OnboardInfo:
    memory_model: int
    profile_format: int
    macro_format: int
    profile_count: int
    rom_profile_count: int
    button_count: int
    sector_count: int
    sector_size: int


class OnboardProfiles:
    def __init__(self, dev):
        self.dev = dev
        self.directory_valid = False
        r = dev.call(FEATURE_ONBOARD_PROFILES, 0)
        self.info = OnboardInfo(r[0], r[1], r[2], r[3], r[4], r[5], r[6], struct.unpack(">H", r[7:9])[0])
        if self.info.sector_size < 16:
            raise HidppError(f"onboard memory reports a sector size of {self.info.sector_size} bytes")

    def _call(self, fn, params=b""):
        return self.dev.call(FEATURE_ONBOARD_PROFILES, fn, params)

    def get_mode(self):
        return self._call(2)[0]

    def set_mode(self, mode):
        self._call(1, bytes([mode]))

    def get_current_profile(self):
        """0-based index of the active profile."""
        return max(0, self._call(4)[1] - 1)

    def set_current_profile(self, index):
        self._call(3, bytes([0x00, index + 1]))

    def get_current_dpi_slot(self):
        return self._call(0x0B)[0]

    def set_current_dpi_slot(self, slot):
        self._call(0x0C, bytes([slot]))

    def read_sector(self, sector):
        size = self.info.sector_size
        buf = bytearray(size)
        offset = 0
        while offset < size:
            start = min(offset, size - 16)
            chunk = self._call(5, struct.pack(">HH", sector, start))
            buf[start : start + 16] = chunk[:16]
            offset += 16
        return bytes(buf)

    def write_sector(self, sector, data):
        size = self.info.sector_size
        if len(data) != size:
            raise ValueError(f"sector data must be {size} bytes")
        if sector & ROM_FLAG:
            raise ValueError("refusing to write a ROM sector")
        if not 0 <= sector < self.info.sector_count:
            raise ValueError(f"the mouse has no sector {sector}")
        self._call(6, struct.pack(">HHH", sector, 0, size))
        padded = bytes(data).ljust((size + 15) // 16 * 16, b"\x00")
        for i in range(0, len(padded), 16):
            self._call(7, padded[i : i + 16])
        self._call(8)

    def read_directory(self, sector=0x0000):
        data = self.read_sector(sector)
        entries = []
        for i in range(0, len(data) - 2, 4):
            sec = struct.unpack(">H", data[i : i + 2])[0]
            if sec == 0xFFFF:
                break
            entries.append((sec, bool(data[i + 2])))
        return data, entries

    def load(self):
        """Return the user profiles, falling back to ROM copies where user memory is blank."""
        dir_data, entries = self.read_directory()
        self.directory_valid = sector_crc_ok(dir_data) and bool(entries)
        if not self.directory_valid:
            entries = [(i + 1, True) for i in range(self.info.profile_count)]
        profiles = []
        for index, (sector, enabled) in enumerate(entries[: self.info.profile_count]):
            data = self.read_sector(sector)
            from_rom = False
            if not sector_crc_ok(data):
                data = self.read_rom_profile(index)
                from_rom = True
            profiles.append(Profile(index, sector, enabled, bytearray(data), from_rom, self.info.button_count))
        return profiles

    def read_rom_profile(self, index):
        rom_count = self.info.rom_profile_count or 1
        return self.read_sector(ROM_FLAG | ((index % rom_count) + 1))

    def save_directory(self, profiles):
        size = self.info.sector_size
        data = bytearray(b"\xff" * size)
        for i, p in enumerate(profiles):
            struct.pack_into(">HBB", data, 4 * i, p.sector, 1 if p.enabled else 0, 0)
        self.write_sector(0x0000, seal_sector(data))

    def save_profile(self, profile):
        sealed = profile.sealed()
        self.write_sector(profile.sector, sealed)
        if self.read_sector(profile.sector) != sealed:
            raise HidppError(f"verify failed for profile {profile.index + 1}")
        profile.from_rom = False

    def apply(self, profiles, changed):
        """Write changed profiles, keep the device in onboard mode and reload the active one."""
        current = self.get_current_profile()
        for index in sorted(changed["profiles"]):
            self.save_profile(profiles[index])
        if changed.get("directory") or (changed["profiles"] and not self.directory_valid):
            self.save_directory(profiles)
            self.directory_valid = True
        if self.get_mode() != MODE_ONBOARD:
            self.set_mode(MODE_ONBOARD)
        self.set_current_profile(current)

    # -- macros
    def macro_sectors(self):
        """User sectors the profiles do not use: one macro slot each."""
        if getattr(self, "_macro_sectors", None) is None:
            _data, entries = self.read_directory()
            used = {sector for sector, _ in entries} | set(range(1, self.info.profile_count + 1))
            self._macro_sectors = [s for s in range(1, self.info.sector_count) if s not in used]
        return self._macro_sectors

    @property
    def macro_capacity(self):
        return self.info.sector_size - 2

    def load_macros(self):
        """sector -> Macro, None for an empty slot, or the raw sector for a macro GTune cannot edit."""
        out = {}
        for sector in self.macro_sectors():
            data = self.read_sector(sector)
            if not sector_crc_ok(data) or data[0] == OP_END:
                out[sector] = None
                continue
            try:
                out[sector] = Macro.decode(data)
            except (ValueError, IndexError):
                out[sector] = bytes(data)
        return out

    def save_macro(self, sector, macro):
        """Write a macro (or None to empty the slot) and read it back."""
        if sector not in self.macro_sectors():
            raise ValueError(f"sector {sector} is not a macro slot")
        body = macro.encode() if macro is not None else b""
        if len(body) > self.macro_capacity:
            raise ValueError("macro does not fit in one slot")
        sealed = seal_sector(body.ljust(self.info.sector_size, b"\xff"))
        self.write_sector(sector, sealed)
        if self.read_sector(sector) != sealed:
            raise HidppError(f"verify failed for macro slot {sector}")

    def backup(self, directory):
        """Dump every user sector (directory, profiles, macros) and the ROM profiles to JSON so any
        write can be undone."""
        os.makedirs(directory, mode=0o700, exist_ok=True)  # macros can hold typed text
        dump = {"info": self.info.__dict__, "sectors": {}}
        dir_data, entries = self.read_directory()
        dump["sectors"]["0x0000"] = dir_data.hex()
        for sector in sorted(
            {s for s, _ in entries[: self.info.profile_count]} | set(range(1, self.info.sector_count))
        ):
            dump["sectors"][f"{sector:#06x}"] = self.read_sector(sector).hex()
        for i in range(self.info.rom_profile_count):
            sector = ROM_FLAG | (i + 1)
            dump["sectors"][f"{sector:#06x}"] = self.read_sector(sector).hex()
        path = os.path.join(directory, time.strftime("onboard-%Y%m%d-%H%M%S.json"))
        with open(path, "w") as f:
            json.dump(dump, f, indent=1)
        return path

    def check_dump(self, dump):
        """The user sectors of a backup as {sector: bytes}. Raises HidppError when the file is not a
        backup this mouse can take, so nothing is written from a damaged or foreign one."""
        try:
            info = dump.get("info")
            sectors = {int(key, 16): bytes.fromhex(hexdata) for key, hexdata in dump["sectors"].items()}
        except (AttributeError, KeyError, TypeError, ValueError):
            raise HidppError("this file is not a GTune backup") from None
        if info and info != self.info.__dict__:
            raise HidppError("this backup was made from a different mouse model")
        user = {sector: data for sector, data in sectors.items() if not sector & ROM_FLAG}
        if not user:
            raise HidppError("this backup holds no sectors")
        for sector, data in user.items():
            if not 0 <= sector < self.info.sector_count or len(data) != self.info.sector_size:
                raise HidppError(f"sector {sector:#06x} in this backup does not fit this mouse")
        return user

    def restore(self, path, backup_dir=None):
        """Write a backup to the mouse. The whole file is checked before the first write, and with
        `backup_dir` what is on the mouse now is saved there first."""
        try:
            with open(path) as f:
                dump = json.load(f)
        except ValueError:
            raise HidppError("this file is not a GTune backup") from None
        sectors = self.check_dump(dump)
        if backup_dir:
            self.backup(backup_dir)
        for sector, data in sectors.items():
            if not sector_crc_ok(data):
                # A slot that was never written. The mouse refuses a sector without a valid checksum, so
                # if something is stored there now it is emptied instead.
                if self.read_sector(sector) != data:
                    self.write_sector(sector, seal_sector(b"\xff" * len(data)))
                continue
            self.write_sector(sector, data)
        self.set_current_profile(self.get_current_profile())
