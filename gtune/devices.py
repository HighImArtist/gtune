"""Find every Logitech device that speaks HID++ 2.0: on its own cable, over Bluetooth, or behind a
Unifying, Bolt or Lightspeed receiver. What a device can do is read from the device itself (its
feature list), so models GTune has never seen still get the controls they support."""

import re
import struct
from dataclasses import dataclass

from . import features as F
from .hidpp import FEATURE_NAME, Hidpp20, HidppError, find_hidpp_devices

DIRECT = 0xFF
RECEIVER_SLOTS = range(1, 7)
# Feature 0x0005 function 2. 0-7 as Solaar lists them; 8 read from a PRO X Wireless.
KINDS = {
    0: "keyboard",
    1: "remote",
    2: "keyboard",
    3: "mouse",
    4: "touchpad",
    5: "trackball",
    6: "presenter",
    7: "receiver",
    8: "headset",
    9: "webcam",
    10: "wheel",
    11: "joystick",
    12: "gamepad",
    13: "dock",
    14: "speaker",
    15: "microphone",
}
KIND_WORDS = (
    ("headset", "headset"),
    ("keyboard", "keyboard"),
    ("mouse", "mouse"),
    ("trackball", "trackball"),
    ("touchpad", "touchpad"),
    ("webcam", "webcam"),
    ("speaker", "speaker"),
)
KIND_LABELS = {
    "keyboard": "Keyboard",
    "mouse": "Mouse",
    "headset": "Headset",
    "trackball": "Trackball",
    "touchpad": "Touchpad",
    "presenter": "Presenter",
    "remote": "Remote",
    "webcam": "Webcam",
    "wheel": "Racing wheel",
    "joystick": "Joystick",
    "gamepad": "Gamepad",
    "dock": "Dock",
    "speaker": "Speaker",
    "microphone": "Microphone",
    "device": "Device",
}
ONBOARD_PROFILES = 0x8100


@dataclass(frozen=True)
class Device:
    devnode: str
    index: int  # 0xFF on its own link, 1-6 behind a receiver
    pid: int  # USB/Bluetooth product id of the node it was found on
    name: str
    kind: str  # mouse, keyboard, headset, ... or "device"
    features: tuple  # HID++ feature ids the device reports
    note = (
        "GTune has not been tested with this model. The controls on the left are built from "
        "what the device says it supports, and your choices are sent again each time it is found."
    )

    def has(self, feature_id):
        return feature_id in self.features

    def open(self, timeout=1.0):
        return Hidpp20(self.devnode, self.index, timeout)

    def build(self, dev):
        return F.build(self, dev)

    def battery_of(self, dev):
        return F.battery(self, dev)

    def firmware_of(self, dev):
        return F.firmware(dev)

    @property
    def via_receiver(self):
        return self.index != DIRECT

    @property
    def ident(self):
        """Stable key for saved settings: product and name, not the hidraw number (that changes)."""
        slug = re.sub(r"[^a-z0-9]+", "-", self.name.lower()).strip("-")
        return f"{self.pid:04x}-{slug}" + (f"-{self.index}" if self.via_receiver else "")

    @property
    def title(self):
        return short_name(self.name)

    @property
    def kind_label(self):
        return KIND_LABELS.get(self.kind, "Device")

    @property
    def role(self):
        """Which screen fits: the full mouse page (onboard profiles), the headset page, or the page
        built from the feature list."""
        if self.has(ONBOARD_PROFILES):
            return "mouse"
        if self.kind == "headset":
            return "headset"
        return "generic"


def short_name(name):
    """ "Logitech G502 HERO Gaming Mouse" -> "G502 HERO": the name as it is printed on the box."""
    name = re.sub(r"^Logitech\s+", "", name.strip())
    return (
        re.sub(
            r"\s+(Wireless\s+)?(Gaming\s+)?(Mouse|Headset|Keyboard)$",
            lambda m: " Wireless" if m.group(1) else "",
            name,
            flags=re.I,
        ).strip()
        or "Logitech device"
    )


@dataclass
class Scan:
    devices: list
    denied: list  # names of nodes this user may not open (udev rule missing)

    def first(self, role):
        return next((d for d in self.devices if d.role == role), None)


def describe(dev, devnode, index, pid, fallback_name):
    """Ask an open HID++ 2.0 device who it is."""
    features = tuple(fid for _i, fid in dev.list_features())
    name, kind = "", None
    if FEATURE_NAME in features:
        try:
            name = dev.name().strip("\x00 ")
            kind = KINDS.get(dev.call(FEATURE_NAME, 2)[0])
        except HidppError:
            pass
    name = name or fallback_name or "Logitech device"
    if kind in (None, "receiver"):
        low = name.lower()
        kind = next((k for word, k in KIND_WORDS if word in low), "device")
    return Device(devnode, index, pid, name, kind, features)


def _probe(opener, devnode, index, pid, hid_name, timeout):
    """A Device, None when nothing HID++ 2.0 answers there, or "denied"."""
    try:
        dev = opener(devnode, index, timeout)
    except PermissionError:
        return "denied"
    except OSError:
        return None
    try:
        if dev.protocol_version()[0] < 2:
            return None
        return describe(dev, devnode, index, pid, hid_name if index == DIRECT else "")
    except (HidppError, OSError, IndexError, ValueError, struct.error):
        return None  # asleep, absent, a receiver itself, or an old HID++ 1.0 device
    finally:
        dev.close()


def discover(nodes=None, opener=Hidpp20):
    """Scan the Logitech HID++ nodes. A node that does not answer as a device itself is treated as a
    receiver and its six slots are tried; a sleeping device there shows up once it wakes."""
    devices, denied = [], []
    for devnode, _vid, pid, hid_name in find_hidpp_devices() if nodes is None else nodes:
        found = _probe(opener, devnode, DIRECT, pid, hid_name, 0.4)
        if found == "denied":
            denied.append(hid_name or devnode)
            continue
        if found is not None:
            devices.append(found)
            continue
        for slot in RECEIVER_SLOTS:
            behind = _probe(opener, devnode, slot, pid, hid_name, 0.15)
            if isinstance(behind, Device):
                devices.append(behind)
    return Scan(devices, denied)
