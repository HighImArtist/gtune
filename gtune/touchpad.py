"""Touchpad settings through KWin's libinput devices on D-Bus (org.kde.KWin /org/kde/KWin/InputDevice/eventN).

KWin applies a change at once and writes it to ~/.config/kcminputrc itself, so settings survive replugging and
reboots and show up in System Settings too. Only what the touchpad reports as supported is offered.
"""

import json
import re
import subprocess

SERVICE = "org.kde.KWin"
IFACE = "org.kde.KWin.InputDevice"
PREFIX = "/org/kde/KWin/InputDevice/"

# setting -> (D-Bus type, property that says the pad supports it, or None when always there)
SETTINGS = {
    "enabled": ("b", "supportsDisableEvents"),
    "disableEventsOnExternalMouse": ("b", "supportsDisableEventsOnExternalMouse"),
    "pointerAcceleration": ("d", "supportsPointerAcceleration"),
    "pointerAccelerationProfileFlat": ("b", "supportsPointerAccelerationProfileFlat"),
    "pointerAccelerationProfileAdaptive": ("b", "supportsPointerAccelerationProfileAdaptive"),
    "tapToClick": ("b", "tapFingerCount"),
    "tapAndDrag": ("b", "tapFingerCount"),
    "tapDragLock": ("b", "tapFingerCount"),
    "lmrTapButtonMap": ("b", "supportsLmrTapButtonMap"),
    "naturalScroll": ("b", "supportsNaturalScroll"),
    "scrollTwoFinger": ("b", "supportsScrollTwoFinger"),
    "scrollEdge": ("b", "supportsScrollEdge"),
    "scrollFactor": ("d", None),
    "clickMethodAreas": ("b", "supportsClickMethodAreas"),
    "clickMethodClickfinger": ("b", "supportsClickMethodClickfinger"),
    "disableWhileTyping": ("b", "supportsDisableWhileTyping"),
    "leftHanded": ("b", "supportsLeftHanded"),
    "middleEmulation": ("b", "supportsMiddleEmulation"),
}

# What "Defaults" sets: the pad's own default where libinput reports one, otherwise this value.
DEFAULTS = {"enabled": True, "disableEventsOnExternalMouse": False, "scrollFactor": 1.0}


class TouchpadError(RuntimeError):
    pass


def _busctl(*args):
    try:
        r = subprocess.run(["busctl", "--user", *args], capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise TouchpadError(f"busctl failed: {e}") from e
    if r.returncode != 0:
        raise TouchpadError(r.stderr.strip() or "busctl failed")
    return r.stdout


def _get(path, prop):
    return json.loads(_busctl("--json=short", "get-property", SERVICE, path, IFACE, prop))["data"]


def device_paths():
    out = _busctl("tree", "--list", SERVICE)
    return [line.strip() for line in out.splitlines() if re.fullmatch(PREFIX + r"event\d+", line.strip())]


def find_touchpad():
    """The first touchpad KWin knows, or None. Its event number changes when it is replugged."""
    for path in device_paths():
        try:
            if _get(path, "touchpad"):
                return Touchpad(path)
        except TouchpadError:
            continue
    return None


class Touchpad:
    def __init__(self, path):
        self.path = path
        self.name = _get(path, "name")
        self.vendor = _get(path, "vendor")
        self.product = _get(path, "product")
        self.supported = {}
        for key, (_t, support) in SETTINGS.items():
            if support is None:
                self.supported[key] = True
            elif support == "tapFingerCount":
                self.supported[key] = _get(path, support) > 0
            else:
                self.supported[key] = bool(_get(path, support))
        self.tap_fingers = _get(path, "tapFingerCount")

    @property
    def label(self):
        """Readable name: drops the vendor prefix and the trailing 'Touchpad' the kernel adds."""
        name = re.sub(r"\s+Touchpad$", "", self.name).replace("_", " ")
        return name.split(" ", 1)[1] if name.lower().startswith("telink ") else name

    def get(self, key):
        return _get(self.path, key)

    def state(self):
        return {key: self.get(key) for key, ok in self.supported.items() if ok}

    def set(self, key, value):
        if not self.supported.get(key):
            raise TouchpadError(f"This touchpad does not support {key}")
        kind = SETTINGS[key][0]
        text = ("true" if value else "false") if kind == "b" else f"{float(value):.3f}"
        _busctl("set-property", SERVICE, self.path, IFACE, key, kind, text)

    def default(self, key):
        if key in DEFAULTS:
            return DEFAULTS[key]
        if key == "pointerAcceleration":
            return _get(self.path, "defaultPointerAcceleration")
        for name in ("default" + key[0].upper() + key[1:], key + "EnabledByDefault"):
            try:
                return _get(self.path, name)
            except TouchpadError:
                continue
        return None

    def reset(self):
        for key in self.state():
            value = self.default(key)
            if value is not None:
                self.set(key, value)
