"""Razer devices through the OpenRazer daemon. What a device offers is read from its D-Bus object, so a
model only shows the controls the daemon has for it."""

import xml.etree.ElementTree as ET

from . import bus
from .features import Setting

SERVICE = "org.razer"
BUS = "--user"
MISC, DPI, POWER = "razer.device.misc", "razer.device.dpi", "razer.device.power"
LIGHTING = "razer.device.lighting."
# zone -> (interface, prefix in its method names, brightness interface, brightness method stem)
ZONES = {
    "Lighting": ("chroma", "", "brightness", "Brightness"),
    "Logo": ("logo", "Logo", "logo", "LogoBrightness"),
    "Scroll wheel": ("scroll", "Scroll", "scroll", "ScrollBrightness"),
    "Left side": ("left", "Left", "left", "LeftBrightness"),
    "Right side": ("right", "Right", "right", "RightBrightness"),
}
EFFECTS = [(0, "Off", "None"), (1, "Solid", "Static"), (2, "Spectrum", "Spectrum"), (3, "Breathe", "BreathSingle")]
COLOURED = (1, 3)


def devices():
    """[(vendor, product, object path)] for every device the daemon drives; empty without it."""
    try:
        serials = bus.call(BUS, SERVICE, "/org/razer", "razer.devices", "getDevices") or []
        found = []
        for serial in serials:
            path = f"/org/razer/device/{serial}"
            vid, pid = bus.call(BUS, SERVICE, path, MISC, "getVidPid")
            found.append((vid, pid, path))
        return found
    except (bus.BusError, ValueError, TypeError):
        return []


def methods_of(xml):
    """{(interface, method)} from introspection XML."""
    return {(i.get("name"), m.get("name")) for i in ET.fromstring(xml).iter("interface") for m in i.iter("method")}


class Device:
    def __init__(self, path):
        self.path = path

    def _call(self, interface, method, *args):
        return bus.call(BUS, SERVICE, self.path, interface, method, *args)

    def _methods(self):
        return methods_of(bus.busctl(BUS, "introspect", "--xml-interface", SERVICE, self.path))

    def battery(self):
        has = self._methods()
        if (POWER, "getBattery") not in has:
            return None
        level = self._call(POWER, "getBattery")
        charging = (POWER, "isCharging") in has and bool(self._call(POWER, "isCharging"))
        return {"level": round(level) if level else None, "charging": charging, "full": False, "mv": None}

    def firmware(self):
        return self._call(MISC, "getFirmware") if (MISC, "getFirmware") in self._methods() else None

    def settings(self):
        has = self._methods()
        out = []
        if (DPI, "setDPI") in has:
            top = self._call(DPI, "maxDPI") if (DPI, "maxDPI") in has else 16000
            out.append(
                Setting(
                    "razer_dpi",
                    "Sensitivity",
                    "Pointer",
                    "range",
                    lambda _d: self._call(DPI, "getDPI")[0],
                    lambda _d, v: self._call(DPI, "setDPI", "qq", v, v),
                    lo=100,
                    hi=top,
                    step=100,
                    fmt=lambda v: f"{v} DPI",
                )
            )
        if (MISC, "setPollRate") in has:
            rates = [125, 500, 1000]
            if (MISC, "getSupportedPollRates") in has:
                rates = sorted(self._call(MISC, "getSupportedPollRates"))
            out.append(
                Setting(
                    "razer_rate",
                    "Report rate",
                    "Pointer",
                    "choice",
                    lambda _d: self._call(MISC, "getPollRate"),
                    lambda _d, v: self._call(MISC, "setPollRate", "q", v),
                    choices=[(hz, f"{hz} Hz") for hz in rates],
                )
            )
        for name, zone in ZONES.items():
            out += self._zone(has, name, *zone)
        if (POWER, "setIdleTime") in has:
            out.append(
                Setting(
                    "razer_idle",
                    "Turn off when idle",
                    "Device",
                    "choice",
                    lambda _d: self._call(POWER, "getIdleTime") if (POWER, "getIdleTime") in has else None,
                    lambda _d, v: self._call(POWER, "setIdleTime", "q", v),
                    choices=[(60, "1 min"), (300, "5 min"), (600, "10 min"), (900, "15 min")],
                )
            )
        return out

    def _zone(self, has, name, lighting, prefix, bright_lighting, bright_stem):
        out = []
        interface = LIGHTING + lighting
        offered = [(n, text) for n, text, stem in EFFECTS if (interface, f"set{prefix}{stem}") in has]
        if offered:

            def write(_dev, value):
                effect = int(value.get("effect", 1))
                stem = next(stem for n, _text, stem in EFFECTS if n == effect)
                color = str(value.get("color", "#00ff00")).lstrip("#")
                rgb = ["yyy", *(int(color[i : i + 2], 16) for i in (0, 2, 4))] if effect in COLOURED else []
                self._call(interface, f"set{prefix}{stem}", *rgb)

            out.append(
                Setting(
                    f"razer_{lighting}",
                    name,
                    "Lighting",
                    "light",
                    lambda _d: None,
                    write,
                    choices=offered,
                    colorless=(0, 2),
                )
            )
        bright = LIGHTING + bright_lighting
        if (bright, f"set{bright_stem}") in has:
            out.append(
                Setting(
                    f"razer_{lighting}_brightness",
                    f"{name} brightness",
                    "Lighting",
                    "range",
                    lambda _d: round(self._call(bright, f"get{bright_stem}")),
                    lambda _d, v: self._call(bright, f"set{bright_stem}", "d", v),
                    lo=0,
                    hi=100,
                    step=5,
                    fmt=lambda v: f"{v}%",
                )
            )
        return out
