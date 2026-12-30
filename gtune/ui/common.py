"""Small building blocks the screens share."""

import os

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QButtonGroup,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .. import profiles as P
from . import theme as T
from .widgets import (
    RailButton,
    Stage,
)

UDEV_RULE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "udev", "70-gtune.rules"
)


SWATCHES = [
    "#00b8fc",
    "#00e5c0",
    "#35d07f",
    "#c6ff3d",
    "#ffd400",
    "#ffad33",
    "#ff5a1f",
    "#ff2e4d",
    "#ff3db8",
    "#a64dff",
    "#5b5cff",
    "#ffffff",
]


RATES = [(125, "125"), (250, "250"), (500, "500"), (1000, "1000 Hz")]


AUTO_OFF = [(0, "Off"), (5, "5"), (10, "10"), (15, "15"), (30, "30"), (60, "60"), (90, "90")]


def label(text, kind="label"):
    lab = QLabel(text)
    lab.setObjectName(kind)
    if kind == "label":
        lab.setFont(T.font(8.5, T.QFont.Weight.DemiBold, display=True, caps=True, spacing=8))
    elif kind == "title":
        lab.setFont(T.font(17, T.QFont.Weight.Medium, display=True, caps=True, spacing=10))
    elif kind == "value":
        lab.setFont(T.font(13, T.QFont.Weight.DemiBold, display=True))
    return lab


def dot(color, ring=None):
    d = QLabel()
    d.setFixedSize(10, 10)
    border = f"border: 2px solid {ring};" if ring else ""
    d.setStyleSheet(f"background: {color}; border-radius: 5px; {border}")
    return d


def muted_text(text):
    lab = QLabel(text)
    lab.setObjectName("muted")
    return lab


def hline():
    w = QWidget()
    w.setFixedHeight(1)
    w.setStyleSheet(f"background: {T.HAIRLINE};")
    return w


def vbox(*widgets, spacing=8, margins=(0, 0, 0, 0)):
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    for item in widgets:
        if item == "stretch":
            lay.addStretch(1)
        elif isinstance(item, int):
            lay.addSpacing(item)
        else:
            lay.addWidget(item)
    return w


def hbox(*widgets, spacing=8):
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(spacing)
    for item in widgets:
        if item == "stretch":
            lay.addStretch(1)
        elif isinstance(item, int):
            lay.addSpacing(item)
        else:
            lay.addWidget(item)
    return w


class Rail(QWidget):
    def __init__(self, items, stack):
        super().__init__()
        self.setObjectName("rail")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setFixedWidth(64)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 14, 0, 14)
        lay.setSpacing(2)
        self.group = QButtonGroup(self)
        for i, (icon_name, caption) in enumerate(items):
            b = RailButton(icon_name, caption)
            self.group.addButton(b, i)
            lay.addWidget(b)
        lay.addStretch(1)
        self.group.idClicked.connect(stack.setCurrentIndex)
        stack.currentChanged.connect(lambda i: self.group.button(i).setChecked(True))
        self.group.button(0).setChecked(True)


class Panel(QScrollArea):
    """Left-hand settings panel: the section title, then its controls."""

    def __init__(self, title, width=360):
        super().__init__()
        self.setWidgetResizable(True)
        self.setFixedWidth(width)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner = QWidget()
        inner.setObjectName("panel")
        inner.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.body = QVBoxLayout(inner)
        self.body.setContentsMargins(24, 22, 22, 22)
        self.body.setSpacing(10)
        self.body.addWidget(label(title, "title"))
        self.body.addSpacing(8)
        self.setWidget(inner)
        self.setStyleSheet(f"QScrollArea {{ background: {T.PANEL}; border-right: 1px solid {T.HAIRLINE}; }}")


def stage(*widgets, spacing=14, margins=(36, 24, 36, 20)):
    """The lit area right of the panel that holds the device."""
    w = Stage()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.addWidget(vbox(*widgets, spacing=spacing, margins=margins))
    return w


class RecordButton(QPushButton):
    """Click, then press a key combination; emits it as (modifier_bits, hid_usage)."""

    QT_NAMES = {
        Qt.Key.Key_Return: "Enter",
        Qt.Key.Key_Enter: "Enter",
        Qt.Key.Key_Escape: "Esc",
        Qt.Key.Key_Backspace: "Backspace",
        Qt.Key.Key_Tab: "Tab",
        Qt.Key.Key_Space: "Space",
        Qt.Key.Key_Delete: "Delete",
        Qt.Key.Key_Insert: "Insert",
        Qt.Key.Key_Home: "Home",
        Qt.Key.Key_End: "End",
        Qt.Key.Key_PageUp: "PageUp",
        Qt.Key.Key_PageDown: "PageDown",
        Qt.Key.Key_Left: "Left",
        Qt.Key.Key_Right: "Right",
        Qt.Key.Key_Up: "Up",
        Qt.Key.Key_Down: "Down",
        Qt.Key.Key_Print: "PrintScreen",
        Qt.Key.Key_Pause: "Pause",
        Qt.Key.Key_CapsLock: "CapsLock",
        Qt.Key.Key_Menu: "Menu",
    }

    def __init__(self, on_record):
        super().__init__("Record a shortcut")
        self.on_record = on_record
        self.setCheckable(True)
        self.setMinimumHeight(40)
        self.toggled.connect(lambda on: self.setText("Press the keys now…" if on else "Record a shortcut"))

    def keyPressEvent(self, e):
        if not self.isChecked():
            return super().keyPressEvent(e)
        key = Qt.Key(e.key())
        if key in (
            Qt.Key.Key_Control,
            Qt.Key.Key_Shift,
            Qt.Key.Key_Alt,
            Qt.Key.Key_Meta,
            Qt.Key.Key_Super_L,
            Qt.Key.Key_AltGr,
        ):
            return
        name = self.QT_NAMES.get(key)
        if name is None and Qt.Key.Key_F1.value <= key.value <= Qt.Key.Key_F24.value:
            name = f"F{key.value - Qt.Key.Key_F1.value + 1}"
        if name is None:
            text = e.text().upper()
            name = text if text in P.KEY_USAGES else None
        if name is None:
            self.setText("Not supported, try another key")
            return
        self.scan_code = e.nativeScanCode()  # which physical key, for drivers that want that
        m = e.modifiers()
        bits = (
            (0x01 if m & Qt.KeyboardModifier.ControlModifier else 0)
            | (0x02 if m & Qt.KeyboardModifier.ShiftModifier else 0)
            | (0x04 if m & Qt.KeyboardModifier.AltModifier else 0)
            | (0x08 if m & Qt.KeyboardModifier.MetaModifier else 0)
        )
        self.setChecked(False)
        self.on_record(bits, P.KEY_USAGES[name])
