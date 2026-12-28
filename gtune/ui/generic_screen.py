"""The page of any other device, built from what it reports."""

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QWidget,
)

from .. import features as F
from ..hidpp import HidppError
from . import generic_art
from . import theme as T
from .common import Panel, hbox, hline, label, muted_text, stage, vbox
from .widgets import (
    Segmented,
)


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
    """Any Logitech device without a page of its own. Its controls are built from the features the
    device reports (features.build), so nothing here is specific to a model."""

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
        self.note = muted_text(
            "GTune has not been tested with this model. The controls on the left are built from "
            "what the device says it supports, and your choices are sent again each time it is found."
        )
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
        try:
            with self.device.open(timeout=0.4) as dev:
                if F.load_saved().get(self.device.ident):
                    F.apply_saved(self.device, dev)
                self.loaded = True
                self.battery = F.battery(self.device, dev)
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
                self.settings = F.build(self.device, dev)
                if not self.loaded:
                    F.apply_saved(self.device, dev, self.settings)
                self.values = {}
                for setting in self.settings:
                    try:
                        self.values[setting.key] = setting.read(dev)
                    except (HidppError, IndexError):
                        self.values[setting.key] = None
                self.battery = F.battery(self.device, dev)
                firmware = F.firmware(dev)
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
                "This device reports nothing GTune can change. Its battery and firmware are shown on the right."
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

            def pick():
                c = QColorDialog.getColor(QColor(state["color"]), self, setting.label)
                if c.isValid():
                    state["color"] = c.name()
                    paint()
                    if state["effect"] in (None, 0, 3):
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

    def change(self, setting, value):
        try:
            with self.device.open(timeout=0.8) as dev:
                setting.write(dev, value)
        except (HidppError, OSError, ValueError) as e:
            self.status(f"{self.device.title} did not take that ({e}). Is it awake?")
            return
        F.remember(self.device.ident, setting.key, value)
        shown = (
            dict(setting.choices).get(value, value)
            if setting.kind == "choice"
            else setting.text(value)
            if setting.kind == "range"
            else ("on" if value is True else "off" if value is False else "set")
        )
        self.status(f"{setting.label}: {shown}")
        if setting.kind == "light":
            self.art.zone_colors = {0: QColor(value["color"]) if value.get("effect") else None}
            self.art.update()
