"""The page of any other device, built from what it (or its driver) reports."""

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QSpinBox,
    QWidget,
)

from .. import brands
from .. import features as F
from ..hidpp import HidppError
from . import generic_art
from . import theme as T
from .common import Panel, RecordButton, hbox, hline, label, muted_text, stage, vbox
from .widgets import (
    Segmented,
)


# Linux input codes, for naming a recorded shortcut
MODIFIERS = {0x01: (29, "Ctrl"), 0x02: (42, "Shift"), 0x04: (56, "Alt"), 0x08: (125, "Super")}
KEY_NAMES = {1: "Esc", 14: "Backspace", 15: "Tab", 28: "Enter", 57: "Space", 87: "F11", 88: "F12", 111: "Delete"}
KEY_NAMES.update({29: "Ctrl", 97: "Ctrl", 42: "Shift", 54: "Shift", 56: "Alt", 100: "AltGr", 125: "Super"})
KEY_NAMES.update({102: "Home", 103: "Up", 104: "PageUp", 105: "Left", 106: "Right", 107: "End", 108: "Down"})
KEY_NAMES.update({109: "PageDown", 110: "Insert", **{59 + i: f"F{i + 1}" for i in range(10)}})
for _first, _row in ((2, "1234567890"), (16, "QWERTYUIOP"), (30, "ASDFGHJKL"), (44, "ZXCVBNM")):
    KEY_NAMES.update({_first + i: ch for i, ch in enumerate(_row)})


def shortcut(modifier_bits, code):
    """The binding for a recorded key combination: press the modifiers and the key, then let go."""
    keys = [key for bit, (key, _name) in MODIFIERS.items() if modifier_bits & bit] + [code]
    return "macro:" + " ".join([f"+{k}" for k in keys] + [f"-{k}" for k in reversed(keys)])


def binding_name(text):
    """A recorded binding as people write it ("Ctrl+C")."""
    kind, _, arg = text.partition(":")
    if kind == "key":
        return KEY_NAMES.get(int(arg), f"Key {arg}")
    pressed = [int(event[1:]) for event in arg.split() if event.startswith("+")]
    return "+".join(KEY_NAMES.get(k, f"Key {k}") for k in pressed) or "Macro"


class DeviceArt(QWidget):
    """The picture of a device GTune has no drawing of, on the stage."""

    def __init__(self, kind):
        super().__init__()
        self.kind = kind
        self.zone_colors = {}
        self.setMinimumSize(320, 300)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        generic_art.draw(
            p,
            self.kind,
            self.rect().toRectF().adjusted(30, 20, -30, -20),
            accent=T.ACCENT,
            zone_colors=self.zone_colors,
        )


def battery_text(info):
    """One line for a battery reading from features.battery."""
    if not info:
        return ""
    level = f"{info['level']}%" if info["level"] is not None else "level unknown"
    state = "fully charged" if info["full"] else "charging" if info["charging"] else ""
    return "Battery " + level + (f" · {state}" if state else "")


class GenericScreen(QWidget):
    """Any device without a page of its own. Its controls are the settings its device object builds
    (from HID++ features, or from another maker's driver), so nothing here is specific to a model."""

    def __init__(self, device, status):
        super().__init__()
        self.device, self.status = device, status
        self.settings, self.values, self.controls = [], {}, {}
        self.battery = None
        self.loaded = False
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.panel = Panel("Settings", 420)
        row.addWidget(self.panel)
        self.art = DeviceArt(device.kind)
        self.name = label(device.title, "title")
        self.line = QLabel("")
        self.line.setObjectName("body")
        self.note = muted_text(device.note)
        self.note.setWordWrap(True)
        self.note.setMaximumWidth(520)
        again = QPushButton("Read the device again")
        again.setObjectName("ghost")
        again.clicked.connect(self.load)
        info = vbox(self.name, self.line, 4, self.note, 6, hbox(again, "stretch"), spacing=6)
        info.setMaximumWidth(540)
        row.addWidget(stage(self.art, hbox("stretch", info, "stretch"), margins=(36, 24, 36, 36)), 1)

    @property
    def title(self):
        return self.device.title

    def summary(self):
        where = "through a receiver" if self.device.via_receiver else ""
        parts = [self.device.kind_label, where, battery_text(self.battery).replace("Battery ", "")]
        return "  ·  ".join(x for x in parts if x)

    def startup(self):
        """Send the remembered choices again and read the battery for the home tile. Quiet when the
        device is asleep; the choices are then sent when its page is opened."""
        if isinstance(self.device, brands.Device) and not F.load_saved().get(self.device.ident):
            self.battery = self.device.reading
            return
        try:
            with self.device.open(timeout=0.4) as dev:
                if F.load_saved().get(self.device.ident):
                    F.apply_saved(self.device, dev)
                self.loaded = True
                self.battery = self.device.battery_of(dev)
        except (HidppError, OSError):
            pass

    def load(self):
        """Ask the device what it supports and what it is set to, and (re)build the controls."""
        body = self.panel.body
        while body.count() > 2:  # keep the title and its spacing
            item = body.takeAt(2)
            if item.widget():
                item.widget().deleteLater()
        self.controls, firmware, error = {}, None, None
        try:
            with self.device.open(timeout=0.8) as dev:
                self.settings = self.device.build(dev)
                if not self.loaded:
                    F.apply_saved(self.device, dev, self.settings)
                self.values = {}
                for setting in self.settings:
                    try:
                        self.values[setting.key] = setting.read(dev)
                    except (HidppError, OSError, IndexError, TypeError):
                        self.values[setting.key] = None
                self.battery = self.device.battery_of(dev)
                firmware = self.device.firmware_of(dev)
            self.loaded = True
        except (HidppError, OSError) as e:
            error = e
        saved = F.load_saved().get(self.device.ident, {})
        facts = [
            self.device.kind_label + (" · through a receiver" if self.device.via_receiver else ""),
            battery_text(self.battery),
            f"Firmware {firmware}" if firmware else "",
        ]
        self.line.setText("   ·   ".join(x for x in facts if x))
        if error is not None:
            msg = muted_text(
                "The device did not answer. A wireless device sleeps when it is not used: move it or press "
                "a key, then click “Read the device again”."
            )
            msg.setWordWrap(True)
            body.addWidget(msg)
            body.addStretch(1)
            return
        if not self.settings:
            msg = muted_text(
                "There is nothing GTune can change on this device. What it does report is shown on the right."
            )
            msg.setWordWrap(True)
            body.addWidget(msg)
        group = None
        for setting in self.settings:
            if setting.group != group:
                group = setting.group
                if body.count() > 2:
                    body.addSpacing(6)
                    body.addWidget(hline())
                body.addWidget(label(group))
            value = self.values.get(setting.key)
            if value is None:
                value = saved.get(setting.key)
            body.addWidget(self.control(setting, value))
        body.addStretch(1)
        lit = [QColor(v["color"]) for k, v in saved.items() if isinstance(v, dict) and v.get("effect") and "color" in v]
        self.art.zone_colors = dict(enumerate(lit))
        self.art.update()

    # -- one control per setting
    def control(self, setting, value):
        kind = setting.kind
        if kind == "toggle":
            box = QCheckBox(setting.label)
            box.setChecked(bool(value))
            box.toggled.connect(lambda on, s=setting: self.change(s, bool(on)))
            widget = box
        elif kind == "choice":
            widget = vbox(muted_text(setting.label), self.picker(setting, value), spacing=4)
        elif kind == "binding":
            widget = self.binding(setting, value)
        elif kind == "dpis":
            widget = self.dpis(setting, value)
        elif kind == "color":
            widget = self.color(setting, value)
        elif kind == "range":
            slider = QSlider(Qt.Orientation.Horizontal)
            steps = max(1, (setting.hi - setting.lo) // max(1, setting.step))
            slider.setRange(0, steps)
            slider.setAccessibleName(setting.label)
            shown = QLabel("")
            shown.setObjectName("value")
            shown.setMinimumWidth(96)
            shown.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            at = lambda pos, s=setting: s.lo + pos * max(1, s.step)  # noqa: E731
            if value is not None:
                slider.setValue(round((int(value) - setting.lo) / max(1, setting.step)))
            shown.setText(setting.text(at(slider.value())) if value is not None else "—")
            slider.valueChanged.connect(lambda pos, s=setting, lab=shown: lab.setText(s.text(at(pos))))
            # Dragging sends once, on release; the keyboard sends each step.
            slider.sliderReleased.connect(lambda s=setting, sl=slider: self.change(s, at(sl.value())))
            slider.valueChanged.connect(
                lambda pos, s=setting, sl=slider: None if sl.isSliderDown() else self.change(s, at(pos))
            )
            widget = vbox(muted_text(setting.label), hbox(slider, shown, spacing=10), spacing=4)
        else:  # a lighting zone: effect and colour
            state = dict(value) if isinstance(value, dict) else {"effect": None, "color": "#00b8fc"}
            swatch = QPushButton()
            swatch.setFixedSize(34, 30)
            swatch.setAccessibleName(f"{setting.label} colour")
            paint = lambda: swatch.setStyleSheet(  # noqa: E731
                f"background: {state['color']}; border: 1px solid {T.HAIRLINE_STRONG}; border-radius: 3px;"
            )
            paint()
            effects = Segmented(setting.choices)
            effects.set_value(state["effect"])

            def send(s=setting):
                if state["effect"] is not None:
                    self.change(s, dict(state))

            def pick(s=setting):
                c = QColorDialog.getColor(QColor(state["color"]), self, setting.label)
                if c.isValid():
                    state["color"] = c.name()
                    paint()
                    if state["effect"] is None or state["effect"] in s.colorless:
                        state["effect"] = 1  # a colour only shows with an effect that uses one
                        effects.set_value(1)
                    send()

            def effect(v):
                state["effect"] = v
                send()

            effects.changed.connect(effect)
            swatch.clicked.connect(pick)
            widget = vbox(muted_text(setting.label), hbox(effects, swatch, "stretch", spacing=10), spacing=4)
        self.controls[setting.key] = widget
        if setting.hint:
            hint = muted_text(setting.hint)
            hint.setWordWrap(True)
            return vbox(widget, hint, spacing=2)
        return widget

    def picker(self, setting, value):
        if len(setting.choices) <= 4 and sum(len(t) for _v, t in setting.choices) <= 34:
            seg = Segmented(setting.choices)
            seg.set_value(value)
            seg.changed.connect(lambda v, s=setting: self.change(s, v))
            return seg
        combo = QComboBox()
        combo.setAccessibleName(setting.label)
        for v, text in setting.choices:
            combo.addItem(text, v)
        index = combo.findData(value)
        combo.setCurrentIndex(index)
        combo.activated.connect(lambda i, s=setting, c=combo: self.change(s, c.itemData(i)))
        return combo

    def binding(self, setting, value):
        """What a button does: a choice of actions, or a key combination recorded on the keyboard."""
        choices = list(setting.choices)
        if value is not None and value not in dict(choices):
            choices.append((value, binding_name(value)))
        combo = QComboBox()
        combo.setAccessibleName(setting.label)
        for v, text in choices:
            combo.addItem(text, v)
        combo.setCurrentIndex(combo.findData(value))
        combo.activated.connect(lambda i, s=setting, c=combo: self.change(s, c.itemData(i)))
        row = [combo]
        if setting.records:

            def record(bits, _usage, s=setting, c=combo):
                text = shortcut(bits, keys.scan_code - 8)  # X and Wayland count keys from 8
                c.addItem(binding_name(text), text)
                c.setCurrentIndex(c.count() - 1)
                self.change(s, text)

            keys = RecordButton(record)
            keys.setText("Record")
            row.append(keys)
        return vbox(muted_text(setting.label), hbox(*row, "stretch", spacing=8), spacing=4)

    def dpis(self, setting, value):
        """The DPI presets the mouse cycles through, as a row of numbers."""
        values = list(value or [setting.lo])
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        boxes = []

        def send(s=setting):
            self.change(s, [box.value() for box in boxes])

        def add(number, s=setting):
            box = QSpinBox()
            box.setRange(s.lo, s.hi)
            box.setSingleStep(s.step)
            box.setValue(number)
            box.setKeyboardTracking(False)
            box.setAccessibleName(f"{s.label} {len(boxes) + 1}")
            box.valueChanged.connect(lambda _v: send())
            lay.insertWidget(len(boxes), box)
            boxes.append(box)

        def more():
            if len(boxes) < setting.count:
                add(boxes[-1].value())
                send()

        def fewer():
            if len(boxes) > 1:
                boxes.pop().deleteLater()
                send()

        for number in values[: setting.count]:
            add(number)
        for text, slot in (("+", more), ("−", fewer)):
            button = QPushButton(text)
            button.setObjectName("ghost")
            button.setFixedWidth(30)
            button.clicked.connect(slot)
            lay.addWidget(button)
        lay.addStretch(1)
        return vbox(muted_text(setting.label), row, spacing=4)

    def color(self, setting, value):
        swatch = QPushButton(value or "Choose…")
        swatch.setAccessibleName(setting.label)

        def paint(color):
            if color and color.startswith("#"):
                swatch.setStyleSheet(f"background: {color}; border: 1px solid {T.HAIRLINE_STRONG}; border-radius: 3px;")

        def pick(s=setting):
            c = QColorDialog.getColor(QColor(value or "#00b8fc"), self, s.label)
            if c.isValid():
                swatch.setText(c.name())
                paint(c.name())
                self.change(s, c.name())

        paint(value)
        swatch.clicked.connect(lambda: pick())
        row = [swatch]
        if setting.off:
            off = QPushButton("Off")
            off.setObjectName("ghost")
            off.clicked.connect(lambda _c, s=setting: self.change(s, "off"))
            row.append(off)
        return vbox(muted_text(setting.label), hbox(*row, "stretch", spacing=8), spacing=4)

    def change(self, setting, value):
        try:
            with self.device.open(timeout=0.8) as dev:
                setting.write(dev, value)
        except (HidppError, OSError, ValueError, TypeError, KeyError) as e:
            self.status(f"{self.device.title} did not take that ({e}). Is it awake?")
            return
        if setting.remember:
            F.remember(self.device.ident, setting.key, value)
        shown = (
            dict(setting.choices).get(value, value)
            if setting.kind in ("choice", "binding")
            else setting.text(value)
            if setting.kind == "range"
            else ("on" if value is True else "off" if value is False else "set")
        )
        self.status(f"{setting.label}: {shown}")
        if setting.kind == "light":
            self.art.zone_colors = {0: QColor(value["color"]) if value.get("effect") else None}
            self.art.update()
        if setting.reload:
            QTimer.singleShot(0, self.load)  # after this control's own signal has returned
