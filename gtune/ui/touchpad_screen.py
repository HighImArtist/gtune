"""The page of the laptop's touchpad."""

from PyQt6.QtCore import QPointF, Qt, QTimer
from PyQt6.QtGui import QPainter
from PyQt6.QtWidgets import (
    QCheckBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from .. import touchpad as TP
from . import art
from . import theme as T
from .common import hbox, label, vbox
from .headset_screen import HeadsetScreen
from .widgets import (
    Segmented,
)


class TouchpadArt(QWidget):
    def __init__(self):
        super().__init__()
        self.right_click, self.scroll = "areas", "twofinger"
        self.setFixedSize(360, 250)

    def set_state(self, right_click, scroll):
        self.right_click, self.scroll = right_click, scroll
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        art.draw_touchpad(p, QPointF(0, 0), 1.0, accent=T.ACCENT, right_click=self.right_click, scroll=self.scroll)


class TouchpadScreen(QWidget):
    """libinput settings KWin exposes for the touchpad. Changes apply at once and KWin saves them."""

    def __init__(self, status, pad):
        super().__init__()
        self.status = status
        self.pad = None
        self.loading = False
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(0, 0, 0, 0)
        self.page = None
        self.show_pad(pad)

    def connect_device(self):
        try:
            self.show_pad(TP.find_touchpad())
        except TP.TouchpadError:
            self.show_pad(None)

    def show_pad(self, pad):
        if self.page:
            self.root.removeWidget(self.page)
            self.page.deleteLater()
        self.pad = pad
        self.page = self.build() if self.pad else self.build_empty()
        self.root.addWidget(self.page)
        if self.pad:
            self.refresh()

    def build_empty(self):
        msg = QLabel(
            "No touchpad found. Plug it in and click Try again. GTune reads touchpads through KWin, "
            "so this needs a Plasma session."
        )
        msg.setObjectName("body")
        msg.setWordWrap(True)
        msg.setMaximumWidth(620)
        retry = QPushButton("Try again")
        retry.setObjectName("primary")
        retry.clicked.connect(lambda: self.connect_device())
        return vbox(
            "stretch",
            label("Touchpad not available", "title"),
            msg,
            8,
            retry,
            "stretch",
            spacing=14,
            margins=(60, 40, 60, 40),
        )

    @staticmethod
    def row_label(title, note):
        return vbox(label(title), HeadsetScreen.muted(note), spacing=4)

    def switch(self, key, text):
        box = QCheckBox(text)
        box.toggled.connect(lambda on: self.write(key, on))
        self.switches[key] = box
        return box

    def build(self):
        pad = self.pad
        ok = pad.supported
        self.switches = {}
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        page = QWidget()
        page.setObjectName("canvas")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(40, 22, 40, 24)
        lay.setSpacing(16)
        self.on_switch = self.switch("enabled", "Touchpad on") if ok["enabled"] else None
        reset = QPushButton("Defaults")
        reset.setObjectName("ghost")
        reset.setToolTip("Put every setting back to the touchpad's defaults")
        reset.clicked.connect(self.reset)
        lay.addWidget(
            hbox(label("Touchpad", "title"), "stretch", *([self.on_switch, 18] if self.on_switch else []), reset)
        )

        grid = QGridLayout()
        grid.setHorizontalSpacing(28)
        grid.setVerticalSpacing(18)
        grid.setColumnMinimumWidth(0, 200)
        rows = self.pointer_rows() + self.tapping_rows() + self.scrolling_rows() + self.behaviour_rows()

        for i, (left, right) in enumerate(rows):
            grid.addWidget(left, i, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(right, i, 1, Qt.AlignmentFlag.AlignTop)
        grid.setColumnStretch(1, 1)
        self.art = TouchpadArt()
        content = QHBoxLayout()
        content.setSpacing(48)
        content.addWidget(vbox(self.art, self.muted_info(), spacing=12), 0, Qt.AlignmentFlag.AlignTop)
        content.addLayout(grid, 1)
        lay.addSpacing(6)
        lay.addLayout(content)
        lay.addStretch(1)
        scroll.setWidget(page)
        return scroll

    def pointer_rows(self):
        """Speed and acceleration."""
        ok, rows = self.pad.supported, []
        if ok["pointerAcceleration"]:
            self.speed = QSlider(Qt.Orientation.Horizontal)
            self.speed.setRange(-100, 100)
            self.speed.setPageStep(10)
            self.speed.setAccessibleName("Pointer speed")
            self.speed.setMinimumWidth(320)
            self.speed_value = label("0", "value")
            self.speed_value.setMinimumWidth(52)
            self.speed_timer = QTimer(self)
            self.speed_timer.setSingleShot(True)
            self.speed_timer.setInterval(120)
            self.speed_timer.timeout.connect(lambda: self.write("pointerAcceleration", self.speed.value() / 100))
            self.speed.valueChanged.connect(self.on_speed)
            rows.append(
                (
                    self.row_label("Pointer speed", "Middle is libinput's default"),
                    hbox(self.speed, 14, self.speed_value, "stretch"),
                )
            )
        if ok["pointerAccelerationProfileFlat"] and ok["pointerAccelerationProfileAdaptive"]:
            self.accel = Segmented([("adaptive", "Adaptive"), ("flat", "Flat")])
            self.accel.changed.connect(
                lambda v: self.write(
                    "pointerAccelerationProfileFlat" if v == "flat" else "pointerAccelerationProfileAdaptive", True
                )
            )
            rows.append(
                (
                    self.row_label(
                        "Acceleration", "Adaptive: faster swipes go further. Flat: same distance at any speed"
                    ),
                    hbox(self.accel, "stretch"),
                )
            )
        return rows

    def tapping_rows(self):
        """Tapping and right click."""
        pad, ok, rows = self.pad, self.pad.supported, []
        if ok["tapToClick"]:
            fingers = pad.tap_fingers
            taps = vbox(
                self.switch("tapToClick", "Tap to click"),
                self.switch("tapAndDrag", "Double-tap and hold to drag"),
                self.switch("tapDragLock", "Keep dragging after lifting your finger briefly"),
                spacing=10,
            )
            rows.append((self.row_label("Tapping", f"The pad senses taps with up to {fingers} fingers"), taps))
            if ok["lmrTapButtonMap"] and fingers >= 2:
                self.tapmap = Segmented([(False, "Right click"), (True, "Middle click")])
                self.tapmap.changed.connect(lambda v: self.write("lmrTapButtonMap", v))
                note = "Three fingers do the other one" if fingers >= 3 else ""
                rows.append((self.row_label("Two-finger tap", note), hbox(self.tapmap, "stretch")))
        if ok["clickMethodAreas"] and ok["clickMethodClickfinger"]:
            self.rclick = Segmented([("areas", "Bottom-right corner"), ("clickfinger", "Two-finger press")])
            self.rclick.changed.connect(
                lambda v: self.write("clickMethodClickfinger" if v == "clickfinger" else "clickMethodAreas", True)
            )
            rows.append((self.row_label("Right click", "When you press the pad down"), hbox(self.rclick, "stretch")))
        return rows

    def scrolling_rows(self):
        """How to scroll and how fast."""
        ok, rows = self.pad.supported, []
        if ok["scrollTwoFinger"] or ok["scrollEdge"]:
            methods = [
                (m, t)
                for m, t, k in (("twofinger", "Two fingers", "scrollTwoFinger"), ("edge", "Right edge", "scrollEdge"))
                if ok[k]
            ]
            self.scroll_method = Segmented(methods)
            self.scroll_method.changed.connect(
                lambda v: self.write("scrollEdge" if v == "edge" else "scrollTwoFinger", True)
            )
            scroll_opts = [hbox(self.scroll_method, "stretch")]
            if ok["naturalScroll"]:
                scroll_opts.append(self.switch("naturalScroll", "Natural scrolling (content follows your fingers)"))
            rows.append((self.row_label("Scrolling", ""), vbox(*scroll_opts, spacing=10)))
        if ok["scrollFactor"]:
            self.scroll_speed = QSlider(Qt.Orientation.Horizontal)
            self.scroll_speed.setRange(10, 300)
            self.scroll_speed.setPageStep(10)
            self.scroll_speed.setAccessibleName("Scroll speed")
            self.scroll_speed.setMinimumWidth(320)
            self.scroll_value = label("100%", "value")
            self.scroll_value.setMinimumWidth(52)
            self.scroll_timer = QTimer(self)
            self.scroll_timer.setSingleShot(True)
            self.scroll_timer.setInterval(120)
            self.scroll_timer.timeout.connect(lambda: self.write("scrollFactor", self.scroll_speed.value() / 100))
            self.scroll_speed.valueChanged.connect(self.on_scroll_speed)
            rows.append(
                (
                    self.row_label("Scroll speed", "100% is the default"),
                    hbox(self.scroll_speed, 14, self.scroll_value, "stretch"),
                )
            )
        return rows

    def behaviour_rows(self):
        """The remaining switches."""
        ok, rows = self.pad.supported, []
        extras = [
            (k, t)
            for k, t in (
                ("disableWhileTyping", "Ignore the pad while typing"),
                ("disableEventsOnExternalMouse", "Turn off while a mouse is plugged in"),
                ("middleEmulation", "Press left and right together for middle click"),
                ("leftHanded", "Left-handed (swap left and right click)"),
            )
            if ok[k]
        ]
        if extras:
            rows.append((self.row_label("Behaviour", ""), vbox(*[self.switch(k, t) for k, t in extras], spacing=10)))
        return rows

    def muted_info(self):
        pad = self.pad
        lab = HeadsetScreen.muted(
            f"{pad.name}  ·  USB {pad.vendor:04x}:{pad.product:04x}\n"
            "Changes apply at once and Plasma keeps them; you'll see them in "
            "System Settings too."
        )
        lab.setMaximumWidth(360)
        return lab

    def on_speed(self, v):
        self.speed_value.setText(f"{v:+d}" if v else "0")
        if not self.loading:
            self.speed_timer.start()

    def on_scroll_speed(self, v):
        self.scroll_value.setText(f"{v}%")
        if not self.loading:
            self.scroll_timer.start()

    def write(self, key, value):
        if self.loading or not self.pad:
            return
        try:
            self.pad.set(key, value)
        except TP.TouchpadError as e:
            self.status(f"Touchpad: {e}")
            self.connect_device()  # replugged pads come back under a new event number
            return
        self.refresh()

    def reset(self):
        try:
            self.pad.reset()
            self.status("Touchpad settings back to defaults")
        except TP.TouchpadError as e:
            self.status(f"Touchpad: {e}")
        self.refresh()

    def refresh(self):
        """Show what KWin has now, so changes made in System Settings appear here too."""
        if not self.pad:
            return
        try:
            st = self.pad.state()
        except TP.TouchpadError:
            self.pad = None
            self.root.removeWidget(self.page)
            self.page.deleteLater()
            self.page = self.build_empty()
            self.root.addWidget(self.page)
            return
        self.loading = True
        try:
            for key, box in self.switches.items():
                box.setChecked(bool(st.get(key)))
            if "tapToClick" in st:
                for key in ("tapAndDrag", "tapDragLock"):
                    self.switches[key].setEnabled(st["tapToClick"])
                self.switches["tapDragLock"].setEnabled(st["tapToClick"] and st["tapAndDrag"])
            if hasattr(self, "speed"):
                self.speed.setValue(round(st["pointerAcceleration"] * 100))
                self.on_speed(self.speed.value())
            if hasattr(self, "accel"):
                self.accel.set_value("flat" if st["pointerAccelerationProfileFlat"] else "adaptive")
            if hasattr(self, "tapmap"):
                self.tapmap.set_value(bool(st["lmrTapButtonMap"]))
                self.tapmap.setEnabled(st.get("tapToClick", True))
            rc = "clickfinger" if st.get("clickMethodClickfinger") else "areas"
            if hasattr(self, "rclick"):
                self.rclick.set_value(rc)
            sm = "edge" if st.get("scrollEdge") else "twofinger"
            if hasattr(self, "scroll_method"):
                self.scroll_method.set_value(sm)
            if hasattr(self, "scroll_speed"):
                self.scroll_speed.setValue(round(st["scrollFactor"] * 100))
                self.on_scroll_speed(self.scroll_speed.value())
            self.art.set_state(rc, sm)
        finally:
            self.loading = False

    def summary(self):
        if not self.pad:
            return "Not connected"
        try:
            st = self.pad.state()
        except TP.TouchpadError:
            return "Not connected"
        if not st.get("enabled", True):
            return "Turned off"
        bits = ["Tap to click" if st.get("tapToClick") else "Press to click"]
        if st.get("naturalScroll"):
            bits.append("natural scrolling")
        return "  ·  ".join(bits)
