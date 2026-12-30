"""SteelSeries mice through rivalcfg, when it is installed (libratbag covers only some of them). The
mouse cannot be asked what it is set to, so GTune remembers what it wrote."""

from .features import Setting

# targets a button can have besides the mouse's own buttons: rivalcfg's name, the field of the
# device profile that says the mouse supports it, and what to call it
SPECIAL_TARGETS = [
    ("dpi", "button_dpi_switch", "Next DPI preset"),
    ("scrollup", "button_scroll_up", "Wheel up"),
    ("scrolldown", "button_scroll_down", "Wheel down"),
    ("disabled", "button_disable", "Disabled"),
]
MOUSE_BUTTONS = {"button1": "Left click", "button2": "Right click", "button3": "Middle click",
                 "button4": "Back", "button5": "Forward"}  # fmt: skip


def _library():
    try:
        from rivalcfg import devices, mouse
    except ImportError:
        return None, None
    return devices, mouse


def installed():
    return _library()[0] is not None


def mice():
    """{(vendor, product)} of the plugged mice rivalcfg drives."""
    devices, _mouse = _library()
    if devices is None:
        return set()
    try:
        return {(d["vendor_id"], d["product_id"]) for d in devices.list_plugged_devices()}
    except OSError:
        return set()


def button_targets(info):
    """[(target, text)] for everything this mouse's buttons can be set to."""
    out = [(name.lower(), MOUSE_BUTTONS.get(name.lower(), name)) for name in info["buttons"]]
    taken = {name for name, _text in out}
    out += [
        (name, text) for name, field, text in SPECIAL_TARGETS if name not in taken and info.get(field) is not None
    ]
    if info.get("button_multimedia") is not None:
        from rivalcfg.handlers.buttons import layout_multimedia

        out += [(key.lower(), key) for key in layout_multimedia.layout]
    if info.get("button_keyboard") is not None:
        from rivalcfg.handlers.buttons import layout_qwerty

        taken = {name for name, _text in out}
        out += [(key.lower(), f"Key {key}") for key in layout_qwerty.layout if key.lower() not in taken]
    return out


def dpi_list(text):
    """The DPI values in rivalcfg's "800, 1600" or "800:800, 1600:1600"."""
    firsts = (part.split(":")[0].strip() for part in str(text).split(","))
    return [int(v) for v in firsts if v.isdigit()]


def buttons_value(info, chosen):
    """What rivalcfg takes for {button name: target}, defaults for the rest. As a dict, not its
    "buttons(...)" text, which cannot spell keys such as "=" or ";"."""
    targets = {name.lower(): chosen.get(name, spec["default"]) for name, spec in info["buttons"].items()}
    return {"buttons": {**targets, "layout": "qwerty"}}


class Mouse:
    def __init__(self, vid, pid, saved, open_mouse=None):
        self.vid, self.pid = vid, pid
        self.saved = saved  # what GTune wrote before, {key: value}
        self.open_mouse = open_mouse or (lambda: _library()[1].get_mouse(vid, pid))

    def _apply(self, name, *args):
        mouse = self.open_mouse()
        try:
            getattr(mouse, f"set_{name}")(*args)
            mouse.save()
        finally:
            mouse.close()

    def battery(self):
        mouse = self.open_mouse()
        try:
            info = mouse.battery
        finally:
            mouse.close()
        if info.get("level") is None:
            return None
        return {"level": info["level"], "charging": bool(info.get("is_charging")), "full": False, "mv": None}

    def firmware(self):
        return None

    def settings(self):
        mouse = self.open_mouse()
        try:
            specs = mouse.mouse_profile["settings"]
        finally:
            mouse.close()
        out = []
        for name, info in specs.items():
            out += self._controls(name, info)
        return out

    def _controls(self, name, info):
        kind = info.get("value_type")
        key, label = f"ss_{name}", info.get("label", name.replace("_", " "))

        def setting(group, shown, default, write, **extra):
            # Saved on the mouse, so it is remembered for the page but not sent again at start.
            return Setting(key, label, group, shown, lambda _d: self.saved.get(key, default), write,
                           reapply=False, **extra)  # fmt: skip

        send = lambda _d, value: self._apply(name, value)  # noqa: E731
        if kind == "choice":
            choices = [(value, str(value)) for value in info["choices"]]
            return [setting("Pointer" if "rate" in name else "Device", "choice", info.get("default"), send,
                            choices=choices)]  # fmt: skip
        if kind == "range":
            lo, hi, step = info["input_range"]
            return [setting("Device", "range", info.get("default"), send, lo=lo, hi=hi, step=step)]
        if kind == "range_choice":
            lo, hi, step = info["input_range"]
            return [setting("Device", "range", info.get("default"), send, lo=lo, hi=hi, step=step)]
        if kind and kind.startswith("multidpi"):
            lo, hi, step = info["input_range"]
            default = dpi_list(info.get("default", lo))
            write = lambda _d, values: self._apply(name, ", ".join(map(str, values)))  # noqa: E731
            return [setting("Pointer", "dpis", default, write, lo=lo, hi=hi, step=step,
                            count=info.get("max_preset_count", 5))]  # fmt: skip
        if kind in ("rgbcolor", "rgbgradient", "rgbgradientv2", "reactive_rgbcolor"):
            return [setting("Lighting", "color", None, send, off=kind == "reactive_rgbcolor")]
        if kind in (None, "none"):  # a command without a value, such as the rainbow effect
            group = "Lighting" if "effect" in name else "Device"
            return [setting(group, "choice", None, lambda _d, _v: self._apply(name), choices=[(1, "Start")])]
        if kind == "buttons":
            return self._button_controls(name, info)
        return []

    def _button_controls(self, name, info):
        out = []
        targets = button_targets(info)
        for button, spec in info["buttons"].items():

            def write(_dev, target, button=button):
                chosen = {b: self.saved[f"ss_{name}_{b}"] for b in info["buttons"] if f"ss_{name}_{b}" in self.saved}
                chosen[button] = target
                self._apply(name, buttons_value(info, chosen))
                self.saved[f"ss_{name}_{button}"] = target

            key = f"ss_{name}_{button}"
            out.append(
                Setting(
                    key,
                    button.replace("Button", "Button "),
                    "Buttons and keys",
                    "choice",
                    lambda _d, key=key, spec=spec: self.saved.get(key, spec["default"].lower()),
                    write,
                    choices=targets,
                    reapply=False,
                )
            )
        return out
