"""GTune main window: home screen with the devices, then per device a section rail, a settings panel
on the left and the device on its stage."""

import sys

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QAction, QIcon
from PyQt6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import battery as B
from .. import brands
from .. import devices as D
from .. import headset as H
from .. import profiles as P
from . import startup
from . import theme as T
from .common import hbox
from .generic_screen import GenericScreen
from .headset_screen import HeadsetScreen
from .home_screen import HomeScreen
from .mouse_screen import MouseScreen
from .touchpad_screen import TouchpadScreen
from .widgets import (
    BatteryGauge,
    DeviceTile,
    IconButton,
)


class Window(QMainWindow):
    HOME, MOUSE, HEADSET, TOUCHPAD = 0, 1, 2, 3

    def __init__(self):
        super().__init__()
        self.setWindowTitle("GTune")
        self.resize(1320, 840)
        self.setMinimumSize(1180, 740)
        root = QWidget()
        root.setObjectName("canvas")
        col = QVBoxLayout(root)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)

        # Top bar: back and the device name, that device's own controls in the middle, a note on the right.
        top = QWidget()
        top.setObjectName("topbar")
        top.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        top.setFixedHeight(64)
        tl = QHBoxLayout(top)
        tl.setContentsMargins(14, 0, 22, 0)
        tl.setSpacing(0)
        self.back = IconButton("back", "All devices (Alt+Left)")
        self.back.clicked.connect(lambda: self.open_device(self.HOME))
        self.mark = QLabel()
        self.mark.setStyleSheet(f"color: {T.INK};")
        left = hbox(self.back, 14, self.mark, "stretch", spacing=0)
        left.setFixedWidth(290)
        self.hint = QLabel()
        self.hint.setObjectName("muted")
        right = hbox("stretch", self.hint, spacing=0)
        right.setFixedWidth(290)
        self.top_gauge = BatteryGauge()
        self.top_battery = QLabel("")
        self.top_battery.setFont(T.font(11, T.QFont.Weight.DemiBold, display=True, caps=True, spacing=8))
        self.center = QStackedWidget()
        tl.addWidget(left)
        tl.addStretch(1)
        tl.addWidget(self.center)
        tl.addStretch(1)
        tl.addWidget(right)
        col.addWidget(top)

        self.headset_seen = False  # HeadsetControl answered, whatever the brand
        self.ready = False  # the device pages exist
        self.screens = QStackedWidget()
        self.home = HomeScreen(self.open_device, self.rescan)
        self.screens.addWidget(self.home)
        self.center.addWidget(QWidget())
        self.titles, self.hints = ["GTune"], [""]
        self.extras = []  # further devices: [(screen, top bar controls, home tile)]
        self.home.set_tiles([], "Looking for your devices…")
        col.addWidget(self.screens, 1)
        self.setCentralWidget(root)
        self.statusBar().setSizeGripEnabled(False)
        for text, keys, slot in (
            ("Quit", "Ctrl+Q", self.close),
            ("All devices", "Alt+Left", lambda: self.open_device(self.HOME)),
            ("Save", "Ctrl+S", self.save_current),
        ):
            action = QAction(text, self)
            action.setShortcut(keys)
            action.triggered.connect(slot)
            self.addAction(action)
        self.open_device(self.HOME)
        self.looker = startup.Looker()
        self.looker.done.connect(self.populate)
        self.looker.more.connect(self.add_others)
        self.looker.start()

    def populate(self, found):
        """Build the device pages from what was found."""
        if isinstance(found, Exception):
            self.home.set_tiles([], f"Looking for devices failed: {found}")
            return
        self.scan, self.others = found.scan, []
        first = found.scan.first("mouse")
        opened = found.mice.get(first.ident) if first else None
        self.mouse = MouseScreen(self.show_status, first, bool(found.scan.denied), opened)
        self.headset = HeadsetScreen(self.show_status, self.on_battery, found.headset)
        self.headset.found = None  # later reads ask the headset again
        self.touchpad = TouchpadScreen(self.show_status, found.touchpad)
        self.has_headset = bool(found.headset.status or found.headset.sink)
        self.titles += [self.mouse.title, H.device_label(found.headset.status), "Touchpad"]
        self.hints += ["Settings are stored on the mouse", "", "Saved by Plasma"]
        for screen, controls in (
            (self.mouse, self.mouse.topbar),
            (self.headset, hbox("stretch", self.top_gauge, 12, self.top_battery, "stretch", spacing=0)),
            (self.touchpad, QWidget()),
        ):
            self.screens.addWidget(screen)
            self.center.addWidget(controls)
        self.add_extras(found.mice)
        self.ready = True
        self.refresh_home()
        QTimer.singleShot(100, self.start_extras)

    def add_others(self, others):
        """The other makers' devices, which are looked for after the Logitech ones."""
        self.others = others
        done = len(self.extras)
        for device in others:
            self.add_screen(device)
        for screen, _controls, tile in self.extras[done:]:
            screen.startup()
            tile.set_sub(screen.summary())
        if self.screens.currentIndex() == self.HOME:
            self.refresh_home()

    # -- the devices that were found
    def mouse_screens(self):
        if not self.ready:
            return []
        return [self.mouse] + [screen for screen, _c, _t in self.extras if isinstance(screen, MouseScreen)]

    def add_extras(self, mice=None):
        """A screen and a home tile for every device beyond the first mouse and the first headset.
        `mice` holds mouse sessions that are already open."""
        first_headset = self.scan.first("headset")
        for device in self.scan.devices + self.others:
            if device not in (self.mouse.target, first_headset):
                self.add_screen(device, (mice or {}).get(device.ident))

    def add_screen(self, device, opened=None):
        if device.role == "mouse":
            screen = MouseScreen(self.show_status, device, opened=opened)
            controls, hint = screen.topbar, "Settings are stored on the mouse"
            known = bool(screen.session and screen.session.known_model)
            tile = DeviceTile("mouse" if known else "art:mouse", device.title, width=344)
        else:
            screen = GenericScreen(device, self.show_status)
            controls, hint = QWidget(), ""
            tile = DeviceTile("headset" if device.kind == "headset" else "art:" + device.kind, device.title, width=344)
            tile.powered = True
            tile.set_sub(screen.summary())
        self.screens.addWidget(screen)
        self.center.addWidget(controls)
        self.titles.append(device.title)
        self.hints.append(hint)
        self.extras.append((screen, controls, tile))

    def start_extras(self):
        for screen, _controls, tile in self.extras:
            if isinstance(screen, GenericScreen):
                screen.startup()
                tile.set_sub(screen.summary())

    def rescan(self):
        """Look for devices again (something was plugged in, woken up or switched on)."""
        if not self.ready:
            return
        if any(m.session and m.session.dirty for m in self.mouse_screens()):
            self.show_status("Save or discard your mouse changes first")
            return
        for screen, controls, tile in self.extras:
            if isinstance(screen, MouseScreen) and screen.session:
                screen.session.close()
            self.screens.removeWidget(screen)
            self.center.removeWidget(controls)
            for w in (screen, controls, tile):
                w.setParent(None)
                w.deleteLater()
        self.extras = []
        del self.titles[4:], self.hints[4:]
        self.scan, self.others = D.discover(), brands.find()
        found = [d for d in self.scan.devices if self.mouse.target and d.ident == self.mouse.target.ident]
        if not self.mouse.session or not found:
            self.mouse.target = found[0] if found else self.scan.first("mouse")
            self.mouse.denied = bool(self.scan.denied)
            self.mouse.connect_device()
        self.titles[1], self.titles[2] = self.mouse.title, H.device_label()
        self.add_extras()
        self.open_device(self.HOME)
        self.start_extras()
        count = len(self.scan.devices) + len(self.others)
        self.show_status(f"{count} device{'' if count == 1 else 's'} found")

    def save_current(self):
        if not self.ready:
            return
        screen = self.screens.currentWidget()
        if not isinstance(screen, MouseScreen):
            screen = self.mouse
        if screen.session and screen.session.dirty:
            screen.apply()

    def refresh_home(self):
        """The tiles for what is there now, each with its status line."""
        if not self.ready:
            return
        tiles = []
        session = self.mouse.session
        if session or self.scan.denied:
            tile = self.home.mouse
            tile.setText(self.mouse.title)
            tile.setAccessibleName(self.mouse.title)
            tile.kind = "mouse" if not session or session.known_model else "art:mouse"
            if session:
                active = session.profiles[session.active]
                tile.zone_colors = {z: MouseScreen.zone_color(active.led(z)) for z in range(P.LED_ZONES)}
                tile.set_sub(f"Profile {session.active + 1} in use" + ("  ·  unsaved changes" if session.dirty else ""))
            else:
                tile.zone_colors = {}
                tile.set_sub("Needs permission: click for the one-time step")
            tiles.append((tile, self.MOUSE))
        if self.scan.first("headset") or self.headset_seen or self.has_headset:
            self.home.headset.setText(self.titles[self.HEADSET])
            self.home.headset.setAccessibleName(self.titles[self.HEADSET])
            tiles.append((self.home.headset, self.HEADSET))
        for offset, (screen, _controls, tile) in enumerate(self.extras):
            if isinstance(screen, MouseScreen):
                s2 = screen.session
                tile.zone_colors = (
                    {z: MouseScreen.zone_color(s2.profiles[s2.active].led(z)) for z in range(P.LED_ZONES)} if s2 else {}
                )
                tile.set_sub(f"Profile {s2.active + 1} in use" if s2 else "Not connected")
            else:
                tile.set_sub(screen.summary())
            tiles.append((tile, 4 + offset))
        if not self.touchpad.pad:
            self.touchpad.connect_device()
        self.home.touchpad.set_sub(self.touchpad.summary())
        tiles.append((self.home.touchpad, self.TOUCHPAD))
        note = (
            ""
            if self.scan.devices or self.others or self.scan.denied or self.headset_seen or self.has_headset
            else "No mouse, keyboard or headset answered. Plug one in or wake it, then look again."
        )
        self.home.set_tiles(tiles, note)

    def open_device(self, index):
        """Show the home screen (0) or one device's screen, and that screen's top bar."""
        self.screens.setCurrentIndex(index)
        self.center.setCurrentIndex(index)
        self.back.setVisible(index != self.HOME)
        self.mark.setText(self.titles[index].upper())
        self.mark.setFont(
            T.font(
                15 if index == self.HOME else 13,
                T.QFont.Weight.DemiBold,
                display=True,
                spacing=22 if index == self.HOME else 12,
            )
        )
        self.hint.setText(self.hints[index])
        if index == self.HEADSET:
            self.headset.on_page(self.headset.pages.currentIndex())
        elif self.ready:
            self.headset.meter.stop()
        if index == self.TOUCHPAD:
            if self.touchpad.pad:
                self.touchpad.refresh()
            else:
                self.touchpad.connect_device()
        if index == self.HOME:
            self.refresh_home()
        screen = self.screens.currentWidget()
        if isinstance(screen, GenericScreen):
            screen.load()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.BackButton:
            self.open_device(self.HOME)
        else:
            super().mousePressEvent(e)

    def on_battery(self, info):
        """A battery reading (see battery.reading) for the home tile and the headset's top bar."""
        level = info["level"] if info else None
        charging = bool(info and info["charging"])
        low = level is not None and level <= 15 and not charging
        if level is None:
            text = "Off or out of range"
        else:
            text = f"{level}%"
            if charging and info["full"]:
                text += "  ·  fully charged"
            elif charging:
                text += "  ·  charging"
                if info["minutes"]:
                    text += f"  ·  {B.span_text(info['minutes'])} to full"
            elif low:
                text += "  ·  charge soon"
        color = T.DANGER if low else (T.ACCENT if charging else None)
        if info and not self.headset_seen:
            self.headset_seen = True
            if self.screens.currentIndex() == self.HOME and not self.scan.first("headset"):
                self.refresh_home()
        tile = self.home.headset
        tile.charging, tile.powered = charging, level is not None
        tile.set_sub(text, color)
        self.top_gauge.set_state(level, charging)
        self.top_battery.setText(text)
        self.top_battery.setToolTip(
            (B.describe(info) if info else "") or ("Headset battery" if level is not None else "Headset not connected")
        )
        self.top_battery.setStyleSheet(f"color: {color or T.BODY};")

    def show_status(self, text):
        self.statusBar().showMessage(text, 8000)

    def closeEvent(self, event):
        if self.ready:
            self.headset.meter.stop()
        if any(m.session and m.session.dirty for m in self.mouse_screens()):
            if (
                QMessageBox.question(self, "Unsaved changes", "Discard the changes you have not saved to the mouse?")
                != QMessageBox.StandardButton.Yes
            ):
                event.ignore()
                return
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("GTune")
    app.setDesktopFileName("gtune")
    app.setWindowIcon(QIcon.fromTheme("gtune"))
    app.setStyle("Fusion")
    T.load_fonts()
    app.setPalette(T.palette())
    app.setFont(T.font(10.5))
    app.setStyleSheet(T.switch_images())
    win = Window()
    win.show()
    sys.exit(app.exec())
