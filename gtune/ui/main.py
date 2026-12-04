"""GTune main window: home screen with the devices, then per device a section rail, a settings panel
on the left and the device on its stage."""

import json
import os
import subprocess
import sys

from PyQt6.QtCore import QPointF, QProcess, Qt, QTimer
from PyQt6.QtGui import QAction, QColor, QPainter
from PyQt6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QColorDialog, QComboBox, QFileDialog, QGridLayout, QHBoxLayout,
    QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox,
    QPushButton, QScrollArea, QSlider, QSpinBox, QStackedWidget, QToolButton,
    QVBoxLayout, QWidget,
)

from .. import headset as H
from .. import agent as A
from .. import battery as B
from .. import voice as V
from .. import touchpad as TP
from .. import profiles as P
from .. import devices as D
from .. import features as F
from ..hidpp import HidppError
from ..mouse import BACKUP_DIR, open_mouse
from . import art, g502, generic_art
from . import theme as T
from .charge import ChargeBar, ChargeChart, HeadsetView, level_color
from .macros import MacroDialog
from .widgets import (
    BatteryGauge, DeviceTile, DeviceView, DpiTrack, EqGraph, IconButton, LevelMeter, ProfilePicker, RailButton,
    Segmented, Stage,
)

UDEV_RULE = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                         "udev", "70-gtune.rules")
SWATCHES = ["#00b8fc", "#00e5c0", "#35d07f", "#c6ff3d", "#ffd400", "#ffad33", "#ff5a1f",
            "#ff2e4d", "#ff3db8", "#a64dff", "#5b5cff", "#ffffff"]
RATES = [(125, "125"), (250, "250"), (500, "500"), (1000, "1000 Hz")]
AUTO_OFF = [(0, "Off"), (5, "5"), (10, "10"), (15, "15"), (30, "30"), (60, "60"), (90, "90")]
BATTERY_LIVE_MS, BATTERY_IDLE_MS = 3_000, 30_000       # how often the headset is read: page open / in the background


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
        Qt.Key.Key_Return: "Enter", Qt.Key.Key_Enter: "Enter", Qt.Key.Key_Escape: "Esc",
        Qt.Key.Key_Backspace: "Backspace", Qt.Key.Key_Tab: "Tab", Qt.Key.Key_Space: "Space",
        Qt.Key.Key_Delete: "Delete", Qt.Key.Key_Insert: "Insert", Qt.Key.Key_Home: "Home",
        Qt.Key.Key_End: "End", Qt.Key.Key_PageUp: "PageUp", Qt.Key.Key_PageDown: "PageDown",
        Qt.Key.Key_Left: "Left", Qt.Key.Key_Right: "Right", Qt.Key.Key_Up: "Up", Qt.Key.Key_Down: "Down",
        Qt.Key.Key_Print: "PrintScreen", Qt.Key.Key_Pause: "Pause", Qt.Key.Key_CapsLock: "CapsLock",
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
        if key in (Qt.Key.Key_Control, Qt.Key.Key_Shift, Qt.Key.Key_Alt, Qt.Key.Key_Meta, Qt.Key.Key_Super_L,
                   Qt.Key.Key_AltGr):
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
        m = e.modifiers()
        bits = ((0x01 if m & Qt.KeyboardModifier.ControlModifier else 0)
                | (0x02 if m & Qt.KeyboardModifier.ShiftModifier else 0)
                | (0x04 if m & Qt.KeyboardModifier.AltModifier else 0)
                | (0x08 if m & Qt.KeyboardModifier.MetaModifier else 0))
        self.setChecked(False)
        self.on_record(bits, P.KEY_USAGES[name])


# ----------------------------------------------------------------------------- mouse

class MouseScreen(QWidget):
    """A mouse with onboard profiles. `device` is the one this screen is for; without one it takes the
    first such mouse it finds."""

    def __init__(self, status, device=None, denied=False):
        super().__init__()
        self.status = status
        self.target = device
        self.denied = denied                # a Logitech device was found that this user may not open
        self.session = None
        self.gshift = False
        self.loading = False
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(0, 0, 0, 0)
        self.root.setSpacing(0)
        self.topbar = QWidget()         # profile controls; the window shows them in its top bar
        self.topbar_row = QHBoxLayout(self.topbar)
        self.topbar_row.setContentsMargins(0, 0, 0, 0)
        self.topbar_row.setSpacing(8)
        self.connect_device()

    # -- lifecycle
    def connect_device(self):
        for lay in (self.root, self.topbar_row):
            while lay.count():
                item = lay.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
        if self.session:
            self.session.close()
        self.session, error = open_mouse(self.target) if self.target else (None, "permission" if self.denied else "missing")
        if self.session:
            self.build()
        else:
            self.build_empty(error)

    def retry(self):
        """Look for the mouse again: it may have been plugged in, woken up or moved to another port."""
        scan = D.discover()
        same = [d for d in scan.devices if self.target and d.ident == self.target.ident]
        self.target = same[0] if same else (scan.first("mouse") if self.target is None else self.target)
        self.denied = bool(scan.denied)
        self.connect_device()

    @property
    def title(self):
        return self.target.title if self.target else "Mouse"

    def build_empty(self, error):
        if error == "permission":
            text = ("GTune needs permission to talk to the mouse. Run this once, then click Try again:\n\n"
                    f"sudo cp '{UDEV_RULE}' /etc/udev/rules.d/ && sudo udevadm control --reload-rules "
                    "&& sudo udevadm trigger")
        else:
            text = "No supported Logitech mouse is connected. Plug it in and click Try again."
        msg = QLabel(text)
        msg.setObjectName("body")
        msg.setWordWrap(True)
        msg.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        msg.setMaximumWidth(620)
        retry = QPushButton("Try again")
        retry.setObjectName("primary")
        retry.clicked.connect(lambda: self.retry())
        box = vbox("stretch", label("Mouse not available", "title"), msg, 8, retry, "stretch", spacing=14,
                   margins=(60, 40, 60, 40))
        self.root.addWidget(box)

    def build(self):
        body = QWidget()
        row = QHBoxLayout(body)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.pages = QStackedWidget()
        # The G502 family has its own drawings; any other mouse gets a plain one with its buttons placed
        # by what they do out of the box.
        known = self.session.known_model
        self.views = g502.VIEWS if known else generic_art.mouse_views(self.session.factory_buttons())
        self.zone_names = {0: "DPI indicator", 1: "Logo"} if known else {0: "Lighting zone 1", 1: "Lighting zone 2"}
        row.addWidget(Rail([("assign", "Assignments"), ("sensitivity", "Sensitivity (DPI)"),
                            ("lighting", "Lighting"), ("game", "Game profiles")], self.pages))
        row.addWidget(self.pages, 1)
        self.build_profile_bar()
        self.pages.addWidget(self.build_assign())
        self.pages.addWidget(self.build_dpi())
        self.pages.addWidget(self.build_lighting())
        self.pages.addWidget(self.build_games())
        self.root.addWidget(body, 1)
        self.root.addWidget(self.build_footer())
        self.fill_profiles()
        self.profile_combo.setCurrentIndex(self.session.active)
        self.fill_macros()
        self.refresh()

    def build_profile_bar(self):
        lay = self.topbar_row
        self.profile_combo = ProfilePicker()
        self.profile_combo.setToolTip("Choose the onboard profile to edit")
        self.profile_combo.currentIndexChanged.connect(self.refresh)
        lay.addWidget(self.profile_combo)
        self.activate_btn = QPushButton("Use now")
        self.activate_btn.setToolTip("Make this the profile the mouse uses right now")
        self.activate_btn.clicked.connect(self.make_active)
        lay.addWidget(self.activate_btn)
        more = IconButton("more", "Profile options")
        more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(more)
        menu.addAction("Rename profile…", self.rename_profile)
        self.cycle_action = QAction("Include in profile cycle", menu, checkable=True)
        self.cycle_action.toggled.connect(self.on_cycle)
        menu.addAction(self.cycle_action)
        menu.addSeparator()
        menu.addAction("Load factory defaults for this profile", self.factory_reset)
        menu.addAction("Reload from mouse", self.revert)
        menu.addSeparator()
        menu.addAction("Restore a backup…", self.restore_backup)
        menu.addAction("Open backup folder", lambda: subprocess.Popen(["xdg-open", BACKUP_DIR]))
        firmware = H.firmware_text(getattr(self.session, "devnode", None))
        if firmware:
            menu.addSeparator()
            menu.addAction(f"Firmware {firmware}").setEnabled(False)
        more.setMenu(menu)
        lay.addWidget(more)

    def build_footer(self):
        foot = QWidget()
        foot.setObjectName("footer")
        foot.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        lay = QHBoxLayout(foot)
        lay.setContentsMargins(24, 10, 18, 10)
        self.dirty_dot = QLabel()
        self.dirty_dot.setFixedSize(8, 8)
        lay.addWidget(self.dirty_dot)
        self.dirty_label = QLabel("")
        self.dirty_label.setObjectName("body")
        lay.addWidget(self.dirty_label, 1)
        self.revert_btn = QPushButton("Discard changes")
        self.revert_btn.setObjectName("ghost")
        self.revert_btn.clicked.connect(self.revert)
        lay.addWidget(self.revert_btn)
        self.save_btn = QPushButton("Save to mouse")
        self.save_btn.setObjectName("primary")
        self.save_btn.clicked.connect(self.apply)
        lay.addWidget(self.save_btn)
        return foot

    # -- assignments
    def build_assign(self):
        page = QWidget()
        row = QHBoxLayout(page)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.layer = Segmented([(False, "Default"), (True, "G-Shift")])
        self.layer.set_value(False)
        self.layer.changed.connect(self.on_layer)
        self.layer_hint = QLabel("")
        self.layer_hint.setObjectName("muted")
        self.device = DeviceView("assign", self.views)
        self.device.selected.connect(self.on_pick_button)
        layers = hbox("stretch", self.layer, 14, self.layer_hint, "stretch")
        layers.setFixedHeight(36)
        row.addWidget(self.build_command_panel())
        row.addWidget(stage(layers, self.device, margins=(28, 20, 28, 8)), 1)
        return page

    def build_command_panel(self):
        panel = Panel("Assignments")
        b = panel.body
        self.sel_name = label("")
        self.sel_action = label("", "value")
        self.sel_action.setWordWrap(True)
        b.addWidget(self.sel_name)
        b.addWidget(self.sel_action)
        b.addSpacing(8)
        tabs = Segmented([(0, "Mouse"), (1, "Keys"), (2, "Media"), (3, "System"), (4, "Macros"), (5, "Off")],
                         style="tab")
        tabs.layout().setSpacing(14)
        self.cat_group = tabs.group
        b.addWidget(tabs)
        b.addWidget(hline())
        b.addSpacing(4)
        self.cat_stack = QStackedWidget()
        self.command_group = QButtonGroup(self)
        self.command_group.setExclusive(False)

        def command_list(entries):
            w = QWidget()
            lay = QVBoxLayout(w)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(1)
            for text, binding in entries:
                btn = QPushButton(text)
                btn.setObjectName("command")
                btn.setCheckable(True)
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.setProperty("raw", binding.raw)
                btn.clicked.connect(lambda _c, bb=binding: self.assign(bb))
                self.command_group.addButton(btn)
                lay.addWidget(btn)
            lay.addStretch(1)
            return w

        self.cat_stack.addWidget(command_list(
            [(P.MOUSE_BUTTONS.get(n, f"Mouse button {n}"), P.Binding.mouse(n)) for n in range(1, 9)]))
        self.cat_stack.addWidget(self.build_keys())
        self.cat_stack.addWidget(command_list([(name, P.Binding.consumer(u)) for u, name in P.CONSUMER.items()]))
        self.cat_stack.addWidget(command_list([(name, P.Binding.special(c)) for c, name in P.SPECIALS.items()]))
        self.cat_stack.addWidget(self.build_macros())
        self.cat_stack.addWidget(command_list([("Do nothing", P.Binding.disabled())]))
        self.cat_group.idClicked.connect(self.cat_stack.setCurrentIndex)
        b.addWidget(self.cat_stack, 1)
        return panel

    def build_keys(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        lay.addWidget(RecordButton(lambda mods, usage: self.assign(P.Binding.key(mods, usage))))
        lay.addWidget(label("Or build one"))
        mods = QHBoxLayout()
        mods.setSpacing(6)
        self.mod_chips = []
        for bit, name in P.MODIFIERS[:4]:
            chip = QPushButton(name)
            chip.setObjectName("chip")
            chip.setCheckable(True)
            chip.setProperty("bit", bit)
            self.mod_chips.append(chip)
            mods.addWidget(chip)
        lay.addLayout(mods)
        self.key_filter = QLineEdit()
        self.key_filter.setPlaceholderText("Find a key (e.g. F5, Space, C)")
        lay.addWidget(self.key_filter)
        self.key_list = QListWidget()
        self.key_list.setMinimumHeight(220)
        self.key_list.setStyleSheet(
            f"QListWidget {{ background: {T.RAISED}; border: 1px solid {T.HAIRLINE_STRONG}; border-radius: 3px; padding: 4px; }}"
            f"QListWidget::item {{ padding: 6px 8px; border-radius: 4px; color: {T.BODY}; }}"
            f"QListWidget::item:hover {{ background: {T.STRONG}; color: {T.INK}; }}"
            f"QListWidget::item:selected {{ background: rgba(0,184,252,0.18); color: {T.INK}; }}")
        for name, usage in sorted(P.KEY_USAGES.items(), key=lambda kv: kv[1]):
            item = QListWidgetItem(name)
            item.setData(Qt.ItemDataRole.UserRole, usage)
            self.key_list.addItem(item)
        self.key_filter.textChanged.connect(self.filter_keys)
        self.key_list.itemActivated.connect(self.assign_key_item)
        self.key_list.itemClicked.connect(self.assign_key_item)
        lay.addWidget(self.key_list, 1)
        return w

    # -- macros
    def build_macros(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.macro_rows = QVBoxLayout()
        self.macro_rows.setSpacing(1)
        lay.addLayout(self.macro_rows)
        self.macro_buttons = []
        new = QPushButton("Record a new macro…")
        new.setMinimumHeight(40)
        new.clicked.connect(self.new_macro)
        lay.addWidget(new)
        self.macro_hint = muted_text("")
        self.macro_hint.setWordWrap(True)
        lay.addWidget(self.macro_hint)
        lay.addStretch(1)
        return w

    def fill_macros(self):
        """The macros in the mouse's slots: click one to put it on the selected button."""
        if not self.session or not hasattr(self, "macro_rows"):
            return
        for btn in self.macro_buttons:
            self.command_group.removeButton(btn)
        self.macro_buttons = []
        while self.macro_rows.count():
            item = self.macro_rows.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        macros = self.session.macros
        for sector, macro in macros.items():
            if macro is None:
                continue
            foreign = isinstance(macro, bytes)
            binding = P.Binding.macro(sector)
            btn = QPushButton(self.session.macro_name(sector))
            btn.setObjectName("command")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setProperty("raw", binding.raw)
            btn.setToolTip("Made by another program; GTune keeps it as it is" if foreign else macro.describe(12))
            btn.clicked.connect(lambda _c, bb=binding: self.assign(bb))
            self.command_group.addButton(btn)
            self.macro_buttons.append(btn)
            edit = QPushButton("Edit")
            edit.setObjectName("ghost")
            edit.setEnabled(not foreign)
            edit.setAccessibleName(f"Edit {btn.text()}")
            edit.clicked.connect(lambda _c, s=sector: self.edit_macro(s))
            row = hbox(btn, edit, spacing=4)
            row.layout().setStretch(0, 1)
            self.macro_rows.addWidget(row)
        used = sum(1 for m in macros.values() if m is not None)
        self.macro_hint.setText(
            (f"{used} of {len(macros)} slots used. " if macros else "This mouse has no room for macros. ")
            + "Macros are stored on the mouse and play on any PC. Click one to put it on the selected button.")

    def macro_dialog(self, sector, macro):
        slots = list(self.session.macros)
        names = self.session.button_names()
        users = ", ".join(f"profile {p + 1} · {names[b]}" + (" (G-Shift)" if g else "")
                          for p, b, g in self.session.macro_users(sector)) if macro else ""
        dialog = MacroDialog(self, macro, self.session.macro_name(sector), self.session.onboard.macro_capacity,
                             f"slot {slots.index(sector) + 1} of {len(slots)}", users)
        return dialog if dialog.exec() else None

    def new_macro(self):
        sector = self.session.free_macro_slot()
        if sector is None:
            self.status("All macro slots are in use: delete a macro first")
            return
        dialog = self.macro_dialog(sector, None)
        if dialog:
            self.session.set_macro(sector, dialog.macro, dialog.name)
            self.fill_macros()
            self.refresh()
            self.status(f"Macro “{dialog.name}” added · click it to put it on a button, then Save to mouse")

    def edit_macro(self, sector):
        dialog = self.macro_dialog(sector, self.session.macros[sector])
        if not dialog:
            return
        if dialog.deleted:
            self.session.set_macro(sector, None)
            self.status("Macro deleted · click Save to mouse to clear its slot")
        else:
            self.session.set_macro(sector, dialog.macro, dialog.name)
            self.status(f"Macro “{dialog.name}” changed · click Save to mouse to write it")
        self.fill_macros()
        self.refresh()

    def describe(self, binding):
        """What a button does, with a macro shown by its name."""
        if binding.kind != "macro":
            return binding.describe()
        macro = self.session.macros.get(binding.macro_sector)
        return "Macro · " + self.session.macro_name(binding.macro_sector) if macro is not None else "Macro (empty slot)"

    def filter_keys(self, text):
        t = text.strip().lower()
        for i in range(self.key_list.count()):
            item = self.key_list.item(i)
            item.setHidden(bool(t) and t not in item.text().lower())

    def assign_key_item(self, item):
        bits = sum(c.property("bit") for c in self.mod_chips if c.isChecked())
        self.assign(P.Binding.key(bits, item.data(Qt.ItemDataRole.UserRole)))

    # -- sensitivity
    def build_dpi(self):
        page = QWidget()
        row = QHBoxLayout(page)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        panel = Panel("Sensitivity (DPI)")
        row.addWidget(panel)
        content = QWidget()
        row.addWidget(content, 1)
        lay = QVBoxLayout(content)
        lay.setContentsMargins(36, 30, 36, 24)
        lay.setSpacing(16)
        self.lo, self.hi, self.step = self.dpi_limits()
        lay.addWidget(label("DPI speeds"))
        self.track = DpiTrack()
        self.track.changed.connect(self.on_track)
        lay.addWidget(self.track)
        lay.addWidget(hline())

        grid = QGridLayout()
        grid.setHorizontalSpacing(22)
        grid.setVerticalSpacing(10)
        for col, text in enumerate(["Stage", "On", "DPI", "Default", "Sniper"]):
            grid.addWidget(label(text), 0, col)
        self.stage_on, self.stage_spin = [], []
        self.default_group, self.shift_group = QButtonGroup(self), QButtonGroup(self)
        for i in range(P.DPI_SLOTS):
            badge = QLabel(str(i + 1))
            badge.setFixedSize(26, 26)
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            badge.setFont(T.font(10, T.QFont.Weight.Bold, display=True))
            badge.setStyleSheet(f"background: {T.RAISED}; border-radius: 13px; color: {T.BODY};")
            on = QCheckBox()
            on.setAccessibleName(f"Stage {i + 1} on")
            on.toggled.connect(self.on_stage_widgets)
            spin = QSpinBox()
            spin.setRange(self.lo, self.hi)
            spin.setSingleStep(self.step)
            spin.setKeyboardTracking(False)
            spin.setFixedWidth(120)
            spin.setAccessibleName(f"Stage {i + 1} DPI")
            spin.valueChanged.connect(self.on_stage_widgets)
            d = QPushButton("Default")
            d.setObjectName("chip")
            d.setCheckable(True)
            s = QPushButton("Sniper")
            s.setObjectName("chip")
            s.setCheckable(True)
            self.default_group.addButton(d, i)
            self.shift_group.addButton(s, i)
            for col, wdg in enumerate([badge, on, spin, d, s]):
                grid.addWidget(wdg, i + 1, col, Qt.AlignmentFlag.AlignLeft)
            self.stage_on.append(on)
            self.stage_spin.append(spin)
        self.default_group.idClicked.connect(lambda _i: self.on_stage_widgets())
        self.shift_group.idClicked.connect(lambda _i: self.on_stage_widgets())
        grid.setColumnStretch(5, 1)
        lay.addLayout(grid)
        lay.addStretch(1)

        b = panel.body
        b.addWidget(label("Report rate"))
        self.rate = Segmented(RATES)
        self.rate.changed.connect(lambda _v: self.on_stage_widgets())
        b.addWidget(hbox(self.rate, "stretch"))
        b.addSpacing(10)
        b.addWidget(hline())
        b.addSpacing(6)
        b.addWidget(label("On the track"))
        for mark, text in ((dot(T.ACCENT), "Stage"), (dot(T.SNIPER), "Sniper stage"),
                           (dot(T.CANVAS, ring=T.INK), "Default stage")):
            b.addWidget(hbox(mark, 6, muted_text(text), "stretch", spacing=4))
        b.addSpacing(10)
        for text in ("Drag a marker, or focus the track and use the arrow keys (Shift for bigger steps).",
                     "The DPI buttons step through the stages that are on. Hold the sniper button to drop "
                     "to the sniper stage until you let go."):
            hint = QLabel(text)
            hint.setObjectName("muted")
            hint.setWordWrap(True)
            b.addWidget(hint)
        b.addStretch(1)
        return page

    def dpi_limits(self):
        try:
            r = self.session.dev.dpi_range()
            if isinstance(r, tuple):
                return r
            if r:
                return min(r), max(r), 50
        except HidppError:
            pass
        return 100, 25600, 50

    # -- lighting
    def build_lighting(self):
        page = QWidget()
        row = QHBoxLayout(page)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.light_view = DeviceView("light", self.views)
        self.light_view.zone_names = dict(self.zone_names)
        self.light_view.selected.connect(self.on_pick_zone)
        panel = Panel("Lighting")
        row.addWidget(panel)
        row.addWidget(stage(self.light_view, margins=(28, 20, 28, 8)), 1)
        b = panel.body
        self.zone_tabs = Segmented([(z, name) for z, name in self.light_view.zone_names.items()], style="tab")
        self.zone_tabs.changed.connect(self.on_pick_zone)
        b.addWidget(self.zone_tabs)
        b.addWidget(hline())
        b.addSpacing(6)
        self.sync_zones = QCheckBox("Same effect on both zones")
        self.sync_zones.setChecked(True)
        b.addWidget(self.sync_zones)
        b.addSpacing(8)
        b.addWidget(label("Effect"))
        self.effect = Segmented([(P.LED_OFF, "Off"), (P.LED_ON, "Fixed"), (P.LED_CYCLE, "Cycle"),
                                 (P.LED_BREATHING, "Breathe")])
        self.effect.changed.connect(lambda _v: self.on_led())
        b.addWidget(self.effect)
        b.addSpacing(8)
        self.color_label = label("Colour")
        b.addWidget(self.color_label)
        grid = QGridLayout()
        grid.setSpacing(8)
        self.swatch_group = QButtonGroup(self)
        for i, hexcolor in enumerate(SWATCHES):
            sw = QPushButton()
            sw.setObjectName("swatch")
            sw.setCheckable(True)
            sw.setFixedSize(30, 30)
            sw.setToolTip(hexcolor.upper())
            sw.setAccessibleName(f"Colour {hexcolor}")
            sw.setStyleSheet(f"QPushButton#swatch {{ background: {hexcolor}; }}")
            sw.setProperty("hex", hexcolor)
            self.swatch_group.addButton(sw, i)
            grid.addWidget(sw, i // 6, i % 6)
        self.swatch_group.idClicked.connect(self.on_swatch)
        b.addLayout(grid)
        self.custom_color = QPushButton("Custom colour…")
        self.custom_color.clicked.connect(self.pick_color)
        b.addWidget(self.custom_color)
        b.addSpacing(8)
        self.period_label = label("Speed")
        b.addWidget(self.period_label)
        self.period = QSlider(Qt.Orientation.Horizontal)
        self.period.setRange(1000, 20000)
        self.period.setSingleStep(500)
        self.period.setPageStep(2000)
        self.period.setInvertedAppearance(True)
        self.period.setAccessibleName("Effect speed")
        self.period.valueChanged.connect(lambda _v: self.on_led())
        b.addWidget(self.period)
        self.bright_label = label("Brightness")
        b.addWidget(self.bright_label)
        self.bright = QSlider(Qt.Orientation.Horizontal)
        self.bright.setRange(1, 100)
        self.bright.setAccessibleName("Brightness")
        self.bright.valueChanged.connect(lambda _v: self.on_led())
        b.addWidget(self.bright)
        b.addStretch(1)
        self.zone = 0
        self.zone_rgb = (0, 184, 252)
        return page

    # -- games
    def build_games(self):
        from PyQt6.QtWidgets import QComboBox
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(40, 22, 40, 24)
        lay.setSpacing(14)
        lay.addWidget(label("Game profiles", "title"))
        intro = QLabel("Like G HUB's game detection: when a window you list here gets focus, the mouse "
                       "switches to its profile, and switches back when you leave it. The GTune agent in the "
                       "system tray does this, along with headset battery alerts.")
        intro.setObjectName("body")
        intro.setWordWrap(True)
        intro.setMaximumWidth(760)
        lay.addWidget(intro)

        self.agent_dot = dot(T.MUTED)
        self.agent_label = QLabel("")
        self.agent_label.setObjectName("body")
        self.agent_start = QPushButton("Start agent")
        self.agent_start.clicked.connect(self.start_agent)
        self.autostart = QCheckBox("Start with my session")
        self.autostart.setChecked(A.autostart_enabled())
        self.autostart.toggled.connect(A.set_autostart)
        lay.addWidget(hbox(self.agent_dot, 4, self.agent_label, 12, self.agent_start, "stretch", self.autostart))
        lay.addWidget(hline())

        self.games_on = QCheckBox("Switch mouse profile automatically")
        self.games_on.toggled.connect(self.save_game_settings)
        self.games_default = QComboBox()
        self.games_default.addItem("The profile I was using", None)
        for i in range(len(self.session.profiles)):
            self.games_default.addItem(f"Profile {i + 1}", i + 1)
        self.games_default.activated.connect(self.save_game_settings)
        lay.addWidget(hbox(self.games_on, "stretch", label("Outside games, use"), 10, self.games_default))

        lay.addWidget(label("Games"))
        self.rules_box = QVBoxLayout()
        self.rules_box.setSpacing(6)
        lay.addLayout(self.rules_box)

        lay.addSpacing(6)
        lay.addWidget(label("Add a game"))
        self.recent_combo = QComboBox()
        self.recent_combo.setMinimumWidth(380)
        self.recent_combo.setEditable(True)
        self.recent_combo.lineEdit().setPlaceholderText("Pick a recent window or type its app id")
        self.add_profile = QComboBox()
        for i in range(len(self.session.profiles)):
            self.add_profile.addItem(f"Profile {i + 1}", i + 1)
        add = QPushButton("Add")
        add.setObjectName("primary")
        add.clicked.connect(self.add_rule)
        refresh = QPushButton("Refresh list")
        refresh.setObjectName("ghost")
        refresh.clicked.connect(self.fill_recent)
        lay.addWidget(hbox(self.recent_combo, self.add_profile, add, refresh, "stretch"))
        tip = QLabel("Start the game, click back to GTune, then press Refresh list: the game shows up with its "
                     "window title. Steam games usually appear as steam_app_<number>.")
        tip.setObjectName("muted")
        tip.setWordWrap(True)
        lay.addWidget(tip)
        lay.addStretch(1)

        self.agent_timer = QTimer(self)
        self.agent_timer.timeout.connect(self.update_agent_state)
        self.agent_timer.start(3000)
        self.load_games()
        return page

    def load_games(self):
        g = A.load_games()
        self.games_loading = True
        self.games_on.setChecked(bool(g.get("enabled", True)))
        i = self.games_default.findData(g.get("default_profile"))
        self.games_default.setCurrentIndex(max(0, i))
        self.games_loading = False
        while self.rules_box.count():
            item = self.rules_box.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if not g.get("rules"):
            self.rules_box.addWidget(muted_text("No games yet."))
        for idx, rule in enumerate(g.get("rules", [])):
            self.rules_box.addWidget(self.rule_row(idx, rule))
        self.fill_recent()
        self.update_agent_state()

    def rule_row(self, idx, rule):
        from PyQt6.QtWidgets import QComboBox
        row = QWidget()
        row.setObjectName("rule")
        row.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        row.setStyleSheet(f"QWidget#rule {{ background: {T.PANEL}; border: 1px solid {T.HAIRLINE}; border-radius: 3px; }}")
        lay = QHBoxLayout(row)
        lay.setContentsMargins(14, 8, 10, 8)
        title = QLabel(rule.get("name") or rule["app"])
        title.setFont(T.font(11, T.QFont.Weight.DemiBold))
        lay.addWidget(vbox(title, muted_text(rule["app"]), spacing=0), 1)
        prof = QComboBox()
        for i in range(len(self.session.profiles)):
            prof.addItem(f"Profile {i + 1}", i + 1)
        prof.setCurrentIndex(max(0, prof.findData(int(rule["profile"]))))
        prof.activated.connect(lambda _i, k=idx, c=prof: self.edit_rule(k, profile=c.currentData()))
        lay.addWidget(prof)
        remove = QPushButton("Remove")
        remove.setObjectName("ghost")
        remove.clicked.connect(lambda _c, k=idx: self.edit_rule(k, remove=True))
        lay.addWidget(remove)
        return row

    def edit_rule(self, idx, profile=None, remove=False):
        g = A.load_games()
        if remove:
            g["rules"].pop(idx)
        else:
            g["rules"][idx]["profile"] = profile
        A.save_games(g)
        self.load_games()

    def save_game_settings(self, *_):
        if getattr(self, "games_loading", False):
            return
        g = A.load_games()
        g["enabled"] = self.games_on.isChecked()
        g["default_profile"] = self.games_default.currentData()
        A.save_games(g)

    def fill_recent(self):
        self.recent_combo.clear()
        for r in A.load_recent():
            caption = r.get("caption") or r["app"]
            self.recent_combo.addItem(f"{caption}  —  {r['app']}", r)
        self.recent_combo.setCurrentIndex(-1)

    def add_rule(self):
        data = self.recent_combo.currentData()
        text = self.recent_combo.currentText().strip()
        if data and text.endswith(data["app"]):
            app, name = data["app"], data.get("caption") or data["app"]
        else:
            app = name = text
        if not app:
            self.status("Pick a window or type an app id first")
            return
        g = A.load_games()
        g["rules"] = [r for r in g.get("rules", []) if r["app"].lower() != app.lower()]
        g["rules"].append({"app": app, "name": name[:60], "profile": self.add_profile.currentData()})
        A.save_games(g)
        self.load_games()
        self.status(f"{name[:40]} → profile {self.add_profile.currentData()}")

    def update_agent_state(self):
        running = A.agent_running()
        self.agent_dot.setStyleSheet(f"background: {T.SUCCESS if running else T.MUTED}; border-radius: 5px;")
        self.agent_label.setText("Agent running in the system tray" if running else "Agent not running")
        self.agent_start.setVisible(not running)

    def start_agent(self):
        A.start_agent_detached()
        QTimer.singleShot(2500, self.update_agent_state)
        self.status("Starting the GTune agent…")

    # -- refresh
    def current(self):
        return self.session.profiles[max(0, self.profile_combo.currentIndex())]

    def fill_profiles(self):
        self.loading = True
        sel = self.profile_combo.currentIndex()
        self.profile_combo.clear()
        for p in self.session.profiles:
            text = f"Profile {p.index + 1}" + (f" · {p.name}" if p.name else "")
            if p.index == self.session.active:
                text += "   (in use)"
            self.profile_combo.addItem(text)
        if sel >= 0:
            self.profile_combo.setCurrentIndex(sel)
        self.loading = False

    def refresh(self):
        if self.loading or not self.session:
            return
        self.loading = True
        p = self.current()
        self.activate_btn.setEnabled(p.index != self.session.active)
        self.activate_btn.setText("In use" if p.index == self.session.active else "Use now")
        self.cycle_action.setChecked(p.enabled)

        names = self.session.button_names()
        self.has_gshift = any(p.binding(b).kind == "special" and p.binding(b).raw[1] == 0x0B
                              for b in range(len(names)))
        if not self.has_gshift and self.gshift:
            self.gshift = False
            self.layer.set_value(False)
        self.layer.set_enabled_value(True, self.has_gshift)
        self.layer_hint.setText("" if self.has_gshift else "Assign G-Shift to a button to unlock a second layer")
        self.device.set_items([(n, self.describe(p.binding(i, self.gshift))) for i, n in enumerate(names)])
        self.update_selection()

        self.track.set_state(p.dpis, p.default_dpi_slot, p.shift_dpi_slot, self.lo, self.hi, self.step)
        for i, dpi in enumerate(p.dpis):
            self.stage_on[i].setChecked(dpi > 0)
            self.stage_spin[i].setEnabled(dpi > 0)
            if dpi:
                self.stage_spin[i].setValue(dpi)
        for group, slot in ((self.default_group, p.default_dpi_slot), (self.shift_group, p.shift_dpi_slot)):
            if 0 <= slot < P.DPI_SLOTS:
                group.button(slot).setChecked(True)
        self.rate.set_value(p.report_rate_hz)

        self.light_view.zone_colors = {z: self.zone_color(p.led(z)) for z in range(P.LED_ZONES)}
        self.light_view.update()
        self.device.zone_colors = self.light_view.zone_colors       # the mouse glows in its colours on every page
        self.device.update()
        self.load_zone()
        self.loading = False
        self.update_dirty()

    @staticmethod
    def zone_color(led):
        if led.mode == P.LED_OFF:
            return None
        if led.mode == P.LED_CYCLE:
            return QColor("#a64dff")
        return QColor(*led.color)

    def update_selection(self):
        i = self.device.current
        names = self.session.button_names()
        p = self.current()
        b = p.binding(i, self.gshift)
        self.sel_name.setText(names[i] + (" · G-Shift" if self.gshift else ""))
        self.sel_action.setText(self.describe(b))
        cat = {"mouse": 0, "key": 1, "consumer": 2, "special": 3, "macro": 4, "disabled": 5}.get(b.kind, 0)
        self.cat_group.button(cat).setChecked(True)
        self.cat_stack.setCurrentIndex(cat)
        for btn in self.command_group.buttons():
            btn.setChecked(bytes(btn.property("raw")) == b.raw)
        if b.kind == "key":
            for chip in self.mod_chips:
                chip.setChecked(bool(b.raw[2] & chip.property("bit")))

    def load_zone(self):
        p = self.current()
        led = p.led(self.zone)
        self.zone_tabs.set_value(self.zone)
        self.light_view.set_current(self.zone)
        known = led.mode in P.LED_MODES
        self.effect.set_value(led.mode if known else None)
        self.zone_rgb = led.color
        hexcolor = "#%02x%02x%02x" % self.zone_rgb
        for sw in self.swatch_group.buttons():
            sw.setChecked(sw.property("hex") == hexcolor)
        self.period.setValue(led.period_ms or 8000)
        self.bright.setValue(led.brightness)
        self.style_led_controls(led.mode)

    def style_led_controls(self, mode):
        colored = mode in (P.LED_ON, P.LED_BREATHING)
        timed = mode in (P.LED_CYCLE, P.LED_BREATHING)
        for w in self.swatch_group.buttons() + [self.custom_color, self.color_label]:
            w.setEnabled(colored)
        for w in (self.period, self.bright, self.period_label, self.bright_label):
            w.setEnabled(timed)

    def update_dirty(self):
        dirty = self.session.dirty
        self.dirty_label.setText("Unsaved changes" if dirty else "Everything is saved on the mouse")
        self.dirty_dot.setStyleSheet(f"background: {T.SNIPER if dirty else T.SUCCESS}; border-radius: 4px;")
        self.save_btn.setEnabled(dirty)
        self.revert_btn.setEnabled(dirty)

    # -- edits
    def on_layer(self, value):
        self.gshift = bool(value)
        self.refresh()

    def on_pick_button(self, _i):
        self.update_selection()

    def assign(self, binding):
        p = self.current()
        p.set_binding(self.device.current, binding, self.gshift)
        self.session.mark(p.index)
        self.refresh()
        self.status(f"{self.session.button_names()[self.device.current]} → {self.describe(binding)}")

    def on_track(self, slot, dpi):
        if self.loading:
            return
        self.stage_spin[slot].setValue(dpi)

    def on_stage_widgets(self, *_):
        if self.loading:
            return
        p = self.current()
        values = []
        for on, spin in zip(self.stage_on, self.stage_spin):
            spin.setEnabled(on.isChecked())
            values.append(spin.value() if on.isChecked() else 0)
        if not any(values):
            self.stage_on[0].setChecked(True)
            return
        p.dpis = values
        for group, attr in ((self.default_group, "default_dpi_slot"), (self.shift_group, "shift_dpi_slot")):
            slot = group.checkedId()
            if slot < 0 or not values[slot]:
                slot = next(i for i, v in enumerate(values) if v)
                group.button(slot).setChecked(True)
            setattr(p, attr, slot)
        if self.rate.value():
            p.report_rate_hz = self.rate.value()
        self.session.mark(p.index)
        self.track.set_state(p.dpis, p.default_dpi_slot, p.shift_dpi_slot, self.lo, self.hi, self.step)
        self.update_dirty()

    def on_pick_zone(self, zone):
        self.zone = zone
        self.loading = True
        self.load_zone()
        self.loading = False

    def on_swatch(self, i):
        c = QColor(self.swatch_group.button(i).property("hex"))
        self.zone_rgb = (c.red(), c.green(), c.blue())
        self.on_led()

    def pick_color(self):
        c = QColorDialog.getColor(QColor(*self.zone_rgb), self, "Lighting colour")
        if c.isValid():
            self.zone_rgb = (c.red(), c.green(), c.blue())
            for sw in self.swatch_group.buttons():
                sw.setChecked(False)
            self.on_led()

    def on_led(self):
        if self.loading:
            return
        mode = self.effect.value()
        if mode is None:
            return
        self.style_led_controls(mode)
        p = self.current()
        zones = range(P.LED_ZONES) if self.sync_zones.isChecked() else [self.zone]
        for z in zones:
            led = p.led(z)
            led.set(mode, self.zone_rgb, self.period.value(), self.bright.value())
            p.set_led(z, led)
        self.session.mark(p.index)
        self.light_view.zone_colors = {z: self.zone_color(p.led(z)) for z in range(P.LED_ZONES)}
        self.light_view.update()
        self.device.zone_colors = self.light_view.zone_colors       # the mouse glows in its colours on every page
        self.device.update()
        self.update_dirty()

    def on_cycle(self, on):
        if self.loading:
            return
        p = self.current()
        p.enabled = on
        self.session.mark(p.index, directory=True)
        self.update_dirty()

    def rename_profile(self):
        p = self.current()
        text, ok = QInputDialog.getText(self, "Rename profile", "Name", text=p.name)
        if ok:
            p.name = text.strip()[:23]
            self.session.mark(p.index)
            self.fill_profiles()
            self.update_dirty()

    # -- device actions
    def guarded(self, fn):
        try:
            return fn(), None
        except (HidppError, OSError) as e:
            QMessageBox.critical(self, "Mouse", f"The mouse did not accept that:\n{e}")
            return None, e

    def apply(self):
        backup, err = self.guarded(self.session.apply)
        if not err:
            self.status(f"Saved to the mouse · previous memory backed up to {backup}")
            self.fill_profiles()
            self.fill_macros()
            self.refresh()

    def revert(self):
        _, err = self.guarded(self.session.reload)
        if not err:
            self.status("Reloaded from the mouse")
        self.fill_profiles()
        self.fill_macros()
        self.refresh()

    def make_active(self):
        index = self.profile_combo.currentIndex()
        if self.session.dirty:
            self.status("Save or discard your changes first: switching profiles reloads the mouse's copy")
            return
        _, err = self.guarded(lambda: self.session.activate(index))
        if not err:
            self.status(f"Profile {index + 1} is now in use")
        self.fill_profiles()
        self.refresh()

    def factory_reset(self):
        p = self.current()
        if QMessageBox.question(self, "Factory defaults",
                                f"Replace profile {p.index + 1} with the mouse's factory profile? "
                                "Nothing is written until you click Save to mouse.") != QMessageBox.StandardButton.Yes:
            return
        _, err = self.guarded(lambda: self.session.factory_reset(p.index))
        if not err:
            self.status("Factory profile loaded · click Save to mouse to write it")
        self.refresh()

    def restore_backup(self):
        path, _ = QFileDialog.getOpenFileName(self, "Restore onboard memory", BACKUP_DIR, "GTune backups (*.json)")
        if not path:
            return
        if QMessageBox.question(self, "Restore", "Write this backup to the mouse now?") != QMessageBox.StandardButton.Yes:
            return
        _, err = self.guarded(lambda: self.session.onboard.restore(path, BACKUP_DIR))
        if not err:
            self.status("Backup restored")
        self.revert()


# ----------------------------------------------------------------------------- headset

class HeadsetScreen(QWidget):
    def __init__(self, status, on_battery):
        super().__init__()
        self.status = status
        self.on_battery = on_battery
        self.hc = H.HeadsetControl()
        self.eq = H.Equalizer()
        self.target = H.headset_sink_name()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.pages = QStackedWidget()
        row.addWidget(Rail([("equalizer", "Equalizer"), ("mic", "Voice"), ("tune", "Headset")], self.pages))
        self.voice = V.Voice()
        self.pages.addWidget(self.build_eq())
        self.pages.addWidget(self.build_voice())
        self.pages.addWidget(self.build_hw())
        self.pages.currentChanged.connect(self.on_page)
        row.addWidget(self.pages, 1)
        self.push_timer = QTimer(self)
        self.push_timer.setSingleShot(True)
        self.push_timer.setInterval(50)
        self.push_timer.timeout.connect(self.push_eq)
        QTimer.singleShot(0, self.sync_headset_eq)
        # The battery is read by a child process so a slow answer never stalls the window.
        self.reader = QProcess(self)
        self.reader.finished.connect(self.on_battery_read)
        self.reader.errorOccurred.connect(lambda _e: self.show_battery(None))
        self.poll = QTimer(self)
        self.poll.timeout.connect(self.read_battery)
        self.poll.start(BATTERY_IDLE_MS)
        QTimer.singleShot(0, self.read_battery)

    def showEvent(self, e):
        super().showEvent(e)
        self.poll.setInterval(BATTERY_LIVE_MS)
        self.read_battery()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.poll.setInterval(BATTERY_IDLE_MS)

    # -- equalizer
    def build_eq(self):
        page = QWidget()
        row = QHBoxLayout(page)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        center = QWidget()
        cl = QVBoxLayout(center)
        cl.setContentsMargins(36, 26, 36, 24)
        cl.setSpacing(14)
        self.hw = H.HeadsetDevice()
        if self.eq.state.get("mode") not in ("headset", "pc") or (self.eq.state["mode"] == "headset" and not self.hw.has_eq):
            self.eq.state["mode"] = "headset" if self.hw.has_eq and not self.eq.state.get("enabled") else "pc"
        self.eq_mode = Segmented([("headset", "In the headset"), ("pc", "On this PC")])
        self.eq_mode.set_value(self.eq.state["mode"])
        self.eq_mode.set_enabled_value("headset", self.hw.has_eq)
        self.eq_mode.changed.connect(self.set_eq_mode)
        self.eq_on = QCheckBox("Equalizer on")
        self.eq_on.setChecked(self.eq_is_on())
        self.eq_on.toggled.connect(self.toggle_eq)
        cl.addWidget(hbox(self.eq_mode, 20, self.eq_on, "stretch"))
        self.graph = EqGraph(H.BANDS, self.eq.band_response_db)
        self.graph.step = 1.0 if self.eq.state["mode"] == "headset" else 0.5
        self.graph.changed.connect(self.on_graph)
        cl.addWidget(self.graph, 1)
        tip = QLabel("Drag a point up or down. Double-click resets a band. With the graph focused, "
                     "← → pick a band and ↑ ↓ move it one step.")
        tip.setObjectName("muted")
        tip.setWordWrap(True)
        cl.addWidget(tip)
        self.eq_dot = dot(T.MUTED)
        self.eq_state = QLabel("")
        self.eq_state.setObjectName("body")
        cl.addWidget(hbox(self.eq_dot, 4, self.eq_state, "stretch"))
        row.addWidget(center, 1)

        panel = Panel("Equalizer", 300)
        b = panel.body
        b.addWidget(label("Presets"))
        self.preset_box = QVBoxLayout()
        self.preset_box.setSpacing(1)
        b.addLayout(self.preset_box)
        b.addSpacing(8)
        save = QPushButton("Save current as preset…")
        save.clicked.connect(self.save_preset)
        b.addWidget(save)
        self.delete_btn = QPushButton("Delete this preset")
        self.delete_btn.setObjectName("ghost")
        self.delete_btn.clicked.connect(self.delete_preset)
        b.addWidget(self.delete_btn)
        b.addStretch(1)
        row.insertWidget(0, panel)
        self.preset_group = QButtonGroup(self)
        self.fill_presets()
        self.graph.set_gains(self.eq.state["gains"])
        self.update_eq_state()
        return page

    def all_presets(self):
        return {**H.PRESETS, **self.eq.state.get("custom", {})}

    def fill_presets(self):
        for btn in self.preset_group.buttons():
            self.preset_group.removeButton(btn)
            btn.deleteLater()
        for name in self.all_presets():
            btn = QPushButton(name)
            btn.setObjectName("command")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setChecked(name == self.eq.state.get("preset"))
            btn.clicked.connect(lambda _c, n=name: self.load_preset(n))
            self.preset_group.addButton(btn)
            self.preset_box.addWidget(btn)
        self.delete_btn.setEnabled(self.eq.state.get("preset") in self.eq.state.get("custom", {}))

    def load_preset(self, name):
        self.eq.state["preset"] = name
        self.graph.set_gains(self.all_presets()[name])
        self.eq.state["gains"] = [float(g) for g in self.all_presets()[name]]
        self.push_timer.start()
        self.delete_btn.setEnabled(name in self.eq.state.get("custom", {}))
        self.update_eq_state()

    def on_graph(self, gains):
        self.eq.state["gains"] = gains
        if self.eq.state.get("preset") != "Custom":
            self.eq.state["preset"] = "Custom"
            self.preset_group.setExclusive(False)
            for btn in self.preset_group.buttons():
                btn.setChecked(False)
            self.preset_group.setExclusive(True)
            self.delete_btn.setEnabled(False)
        self.push_timer.start()

    def save_preset(self):
        name, ok = QInputDialog.getText(self, "Save preset", "Preset name")
        name = name.strip()
        if not ok or not name:
            return
        if name in H.PRESETS:
            name += " (mine)"
        self.eq.state.setdefault("custom", {})[name] = list(self.eq.state["gains"])
        self.eq.state["preset"] = name
        self.eq.save_state()
        self.fill_presets()
        self.status(f"Preset “{name}” saved")

    def delete_preset(self):
        name = self.eq.state.get("preset")
        if name in self.eq.state.get("custom", {}):
            del self.eq.state["custom"][name]
            self.eq.state["preset"] = "Custom"
            self.eq.save_state()
            self.fill_presets()
            self.status(f"Preset “{name}” deleted")

    def eq_is_on(self):
        if self.eq.state["mode"] == "headset":
            return bool(self.eq.state.get("hw_enabled"))
        return bool(self.eq.state.get("enabled")) and self.eq.running()

    def push_eq(self):
        """Send the curve to whichever equalizer is in use."""
        gains = self.eq.state["gains"]
        if self.eq.state["mode"] == "pc":
            self.eq.set_gains(gains, self.target)
            return
        self.eq.save_state()
        if self.eq.state.get("hw_enabled") and not self.hw.write_eq(gains):
            self.status("The headset did not take the equalizer setting. Is it switched on?")

    def sync_headset_eq(self):
        """A headset that was off may have lost its curve: put the saved one back."""
        if self.eq.state["mode"] != "headset" or not self.eq.state.get("hw_enabled"):
            return
        want = [int(round(g)) for g in self.eq.state["gains"]]
        have = self.hw.read_eq()
        if have is not None and have != want:
            self.hw.write_eq(want)

    def set_eq_mode(self, mode):
        was_on = self.eq_on.isChecked()
        if was_on:
            self.eq_on.setChecked(False)            # switches the current one off
        self.eq.state["mode"] = mode
        self.graph.step = 1.0 if mode == "headset" else 0.5
        if mode == "headset":
            self.eq.state["gains"] = [float(round(g)) for g in self.eq.state["gains"]]
            self.graph.set_gains(self.eq.state["gains"])
        self.eq.save_state()
        if was_on:
            self.eq_on.setChecked(True)
        self.update_eq_state()

    def update_eq_state(self):
        on, headset = self.eq_on.isChecked(), self.eq.state["mode"] == "headset"
        self.eq_dot.setStyleSheet(f"background: {T.SUCCESS if on else T.MUTED}; border-radius: 5px;")
        if headset:
            self.eq_state.setText(("Active · " if on else "Off · ") + "the curve is stored in the headset itself, "
                                  "in whole dB, and applies to every app, with GTune closed and on other devices too.")
        elif on:
            self.eq_state.setText(f"Active · all sound goes through “{H.device_label()} (GTune EQ)” on this PC. "
                                  "Changes apply instantly, in 0.5 dB steps.")
        else:
            self.eq_state.setText("Off · switch it on to hear the curve. Your edits are kept either way."
                                  + ("" if self.hw.has_eq else " (This headset did not report an equalizer of its own.)"))

    def toggle_eq(self, on):
        if self.eq.state["mode"] == "headset":
            ok = self.hw.write_eq(self.eq.state["gains"] if on else [0] * len(H.BANDS))
            if ok:
                self.eq.state["hw_enabled"] = on
                self.eq.save_state()
            else:
                self.status("The headset did not answer. Is it switched on?")
                self.eq_on.blockSignals(True)
                self.eq_on.setChecked(not on)
                self.eq_on.blockSignals(False)
            self.update_eq_state()
            return
        if not self.target:
            self.target = H.headset_sink_name()
        if on and not self.target:
            self.status("Headset output not found. Is the receiver plugged in?")
            self.eq_on.setChecked(False)
            return
        ok, msg = (self.eq.enable if on else self.eq.disable)(self.target)
        if not ok:
            QMessageBox.warning(self, "Equalizer", msg)
            self.eq_on.blockSignals(True)
            self.eq_on.setChecked(False)
            self.eq_on.blockSignals(False)
        self.update_eq_state()

    # -- voice
    # -- hardware
    # -- voice
    def build_voice(self):
        self.voice_loading = True
        page = QWidget()
        row = QHBoxLayout(page)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        center = QWidget()
        cl = QVBoxLayout(center)
        cl.setContentsMargins(36, 26, 36, 24)
        cl.setSpacing(12)
        self.voice_on = QCheckBox("Use as my microphone")
        self.voice_on.setChecked(bool(self.voice.state.get("enabled")) and self.voice.running())
        self.voice_on.toggled.connect(self.toggle_voice)
        self.test_btn = QPushButton("Record a 6 s test")
        self.test_btn.setToolTip("Records what apps would hear, then plays it back to you")
        self.test_btn.clicked.connect(self.mic_test)
        self.test_proc = QProcess(self)
        self.test_proc.finished.connect(self.mic_test_step)
        self.test_stage = None
        cl.addWidget(hbox(self.voice_on, "stretch", self.test_btn))
        self.voice_status = self.muted("")
        cl.addWidget(self.voice_status)
        cl.addWidget(label("Mic level"))
        self.meter = LevelMeter()
        cl.addWidget(self.meter)

        self.voice_sliders, self.voice_switches, self.voice_groups = {}, {}, {}

        def slider(key, title):
            lo, hi, step, unit = V.RANGES[key]
            sld = QSlider(Qt.Orientation.Horizontal)
            sld.setRange(round(lo / step), round(hi / step))
            sld.setMinimumWidth(150)
            sld.setAccessibleName(title)
            value = label("", "value")
            value.setFixedWidth(84)
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            name = QLabel(title)
            name.setObjectName("body")
            name.setFixedWidth(104)
            sld.valueChanged.connect(lambda v, k=key: self.voice_values[k].setText(self.voice_text(k, v)))
            sld.valueChanged.connect(lambda _v, k=key: None if self.voice_loading else self.voice_touch(k))
            self.voice_sliders[key] = sld
            self.voice_values[key] = value
            return hbox(name, sld, 8, value, spacing=6)

        def switch(key, title, tip=""):
            sw = QCheckBox(title)
            sw.setToolTip(tip)
            sw.toggled.connect(lambda on, k=key: self.voice_change(**{k: on}))
            self.voice_switches[key] = sw
            return sw

        def group(key, title, tip, *keys_titles):
            """A stage: its switch, then its sliders, greyed out while the stage is off."""
            rows = [slider(k, t) for k, t in keys_titles]
            self.voice_groups[key] = [k for k, _t in keys_titles]
            return vbox(switch(key, title, tip), *rows, spacing=6)

        self.voice_values = {}
        self.mic_level = QSlider(Qt.Orientation.Horizontal)
        self.mic_level.setRange(0, 100)
        self.mic_level.setMinimumWidth(150)
        self.mic_level.setAccessibleName("Microphone level")
        self.mic_level_value = label("", "value")
        self.mic_level_value.setFixedWidth(84)
        self.mic_level_value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.mic_level.valueChanged.connect(lambda v: self.mic_level_value.setText(f"{v}%"))
        self.mic_level.sliderReleased.connect(lambda: V.set_mic_volume(self.mic_level.value() / 100))
        mic_name = QLabel("Microphone")
        mic_name.setObjectName("body")
        mic_name.setFixedWidth(104)
        mic_name.setToolTip("The headset microphone's own level, for every app")
        levels = vbox(label("Levels"), hbox(mic_name, self.mic_level, 8, self.mic_level_value, spacing=6),
                      slider("input_db", "Input gain"), slider("level_db", "Output level"), spacing=6)
        eq = vbox(label("Voice EQ"), group("eq_on", "Shape the voice", "Three bands: body, presence and air",
                                           ("eq_low_db", "Low"), ("eq_mid_db", "Mid"), ("eq_high_db", "High")), spacing=6)
        cl.addWidget(hbox(levels, 36, eq, spacing=0))
        cl.addWidget(hline())
        cl.addWidget(label("Cleanup"))
        cl.addWidget(hbox(switch("noise_suppression", "Noise reduction", "Removes fans, hum and background noise"), 26,
                          switch("transient_suppression", "Keyboard click suppression", "Softens key and mouse clicks"), 26,
                          switch("gain_control", "Automatic level", "Rides your level for you; leave off when the compressor is on"),
                          "stretch", spacing=0))
        cl.addWidget(hline())
        self.advanced_on = QCheckBox("Advanced controls")
        self.advanced_on.toggled.connect(self.show_advanced)
        cl.addWidget(self.advanced_on)
        left = vbox(
            group("hpf_on", "High-pass filter", "Cuts rumble below the voice", ("hpf_hz", "Frequency")), 10,
            group("gate_on", "Expander / gate", "Turns the mic down between words (orange line on the meter)",
                  ("gate_db", "Threshold"), ("gate_range_db", "Reduction"), ("gate_attack_ms", "Attack"),
                  ("gate_hold_ms", "Hold"), ("gate_release_ms", "Release")), 10,
            group("limit_on", "Limiter", "Nothing gets louder than this, so shouting does not clip",
                  ("limit_db", "Ceiling")), "stretch", spacing=6)
        right = vbox(
            group("deess_on", "De-esser", "Turns sharp “s” sounds down",
                  ("deess_db", "Threshold"), ("deess_ratio", "Ratio"), ("deess_hz", "Frequency")), 10,
            group("comp_on", "Compressor", "Evens out quiet and loud speech",
                  ("comp_db", "Threshold"), ("comp_ratio", "Ratio"), ("comp_attack_ms", "Attack"),
                  ("comp_release_ms", "Release"), ("comp_makeup_db", "Makeup gain")), "stretch", spacing=6)
        self.advanced = hbox(left, 36, right, spacing=0)
        cl.addWidget(self.advanced)
        missing = V.missing_plugins()
        if missing:
            note = QLabel("Missing: " + ", ".join(missing) + ". Run install.sh to add the gate, de-esser, compressor "
                          "and limiter; until then those stages are skipped.")
            note.setObjectName("warn")
            note.setWordWrap(True)
            cl.addWidget(note)
        cl.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(center)
        row.addWidget(scroll, 1)

        panel = Panel("Voice", 300)
        b = panel.body
        b.addWidget(label("Presets"))
        self.voice_presets = QButtonGroup(self)
        self.voice_preset_box = QVBoxLayout()
        self.voice_preset_box.setSpacing(1)
        b.addLayout(self.voice_preset_box)
        b.addSpacing(8)
        save = QPushButton("Save current as preset…")
        save.clicked.connect(self.save_voice_preset)
        b.addWidget(save)
        self.voice_delete = QPushButton("Delete this preset")
        self.voice_delete.setObjectName("ghost")
        self.voice_delete.clicked.connect(self.delete_voice_preset)
        b.addWidget(self.voice_delete)
        b.addSpacing(10)
        b.addWidget(self.muted(f"Apps record from “{H.device_label()} Mic (GTune voice)”. Everything changes live except "
                               "the three cleanup switches, which restart the chain for a moment."))
        b.addStretch(1)
        row.insertWidget(0, panel)

        self.voice_pending = set()
        self.voice_timer = QTimer(self)
        self.voice_timer.setSingleShot(True)
        self.voice_timer.setInterval(120)
        self.voice_timer.timeout.connect(self.push_voice_sliders)
        self.fill_voice_presets()
        self.load_voice()
        return page

    @staticmethod
    def voice_text(key, ticks):
        _lo, _hi, step, unit = V.RANGES[key]
        v = ticks * step
        if unit == "dB":
            return f"{v:+g} dB" if v else "0 dB"
        return f"{v:g}:1" if unit == ":1" else f"{v:g} {unit}"

    def fill_voice_presets(self):
        for btn in self.voice_presets.buttons():
            self.voice_presets.removeButton(btn)
            btn.deleteLater()
        for name in self.voice.all_presets():
            btn = QPushButton(name)
            btn.setObjectName("command")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setChecked(name == self.voice.state.get("preset"))
            btn.clicked.connect(lambda _c, n=name: self.voice_preset(n))
            self.voice_presets.addButton(btn)
            self.voice_preset_box.addWidget(btn)
        self.voice_delete.setEnabled(self.voice.state.get("preset") in self.voice.state.get("custom", {}))

    def load_voice(self):
        """Put the saved settings on the controls."""
        self.voice_loading = True
        state = self.voice.state
        for key, sld in self.voice_sliders.items():
            sld.setValue(round(state[key] / V.RANGES[key][2]))
            self.voice_values[key].setText(self.voice_text(key, sld.value()))
        for key, sw in self.voice_switches.items():
            sw.setChecked(bool(state[key]))
        for key, members in self.voice_groups.items():
            for member in members:
                self.voice_sliders[member].setEnabled(bool(state[key]))
        level = V.mic_volume()
        self.mic_level.setEnabled(level is not None)
        self.mic_level.setValue(round((level or 0) * 100))
        self.mic_level_value.setText(f"{self.mic_level.value()}%" if level is not None else "—")
        self.advanced_on.setChecked(bool(state.get("show_advanced")))
        self.advanced.setVisible(self.advanced_on.isChecked())
        self.meter.gate_db = state["gate_db"] if state["gate_on"] else None
        self.meter.update()
        self.voice_loading = False
        self.update_voice_status()

    def show_advanced(self, on):
        self.advanced.setVisible(on)
        if not self.voice_loading:
            self.voice.state["show_advanced"] = on
            self.voice.save_state()

    def update_voice_status(self):
        if self.voice_on.isChecked():
            self.voice_status.setText("On · apps that use your default microphone hear the processed voice. "
                                      "The meter shows the level going into the gate.")
        else:
            self.voice_status.setText("Off · apps hear the raw headset mic. Your settings are kept, and the meter "
                                      "shows the raw mic so you can still set the gate.")

    def voice_change(self, **changes):
        if getattr(self, "voice_loading", False):
            return
        if set(changes) & set(V.PRESET_KEYS) and self.voice.state.get("preset") != "Custom":
            self.voice.state["preset"] = "Custom"
            self.voice_presets.setExclusive(False)
            for btn in self.voice_presets.buttons():
                btn.setChecked(False)
            self.voice_presets.setExclusive(True)
            self.voice_delete.setEnabled(False)
        ok, msg = self.voice.update(**changes)
        for key in set(changes) & set(self.voice_groups):
            for member in self.voice_groups[key]:
                self.voice_sliders[member].setEnabled(bool(changes[key]))
        self.meter.gate_db = self.voice.state["gate_db"] if self.voice.state["gate_on"] else None
        self.meter.update()
        if not ok:
            self.status(f"Voice chain: {msg}")
        if V.RESTART_KEYS & set(changes):
            QTimer.singleShot(400, self.start_meter)

    def voice_touch(self, key):
        self.voice_pending.add(key)
        self.voice_timer.start()

    def push_voice_sliders(self):
        if getattr(self, "voice_loading", False):
            return
        values = {k: self.voice_sliders[k].value() * V.RANGES[k][2] for k in self.voice_pending}
        self.voice_pending.clear()
        if values:
            self.voice_change(**values)

    def voice_preset(self, name):
        values = self.voice.all_presets()[name]
        self.voice.state["preset"] = name
        ok, msg = self.voice.update(**values)
        self.load_voice()
        self.voice_delete.setEnabled(name in self.voice.state.get("custom", {}))
        self.status(f"Voice preset “{name}”" if ok else f"Voice chain: {msg}")

    def save_voice_preset(self):
        name, ok = QInputDialog.getText(self, "Save preset", "Preset name")
        name = name.strip()
        if not ok or not name:
            return
        if name in V.PRESETS:
            name += " (mine)"
        self.voice.state.setdefault("custom", {})[name] = {k: self.voice.state[k] for k in V.PRESET_KEYS}
        self.voice.state["preset"] = name
        self.voice.save_state()
        self.fill_voice_presets()
        self.status(f"Voice preset “{name}” saved")

    def delete_voice_preset(self):
        name = self.voice.state.get("preset")
        if name in self.voice.state.get("custom", {}):
            del self.voice.state["custom"][name]
            self.voice.state["preset"] = "Custom"
            self.voice.save_state()
            self.fill_voice_presets()
            self.status(f"Voice preset “{name}” deleted")

    def toggle_voice(self, on):
        ok, msg = self.voice.enable() if on else self.voice.disable()
        if not ok:
            QMessageBox.warning(self, "Voice", msg)
            self.voice_on.blockSignals(True)
            self.voice_on.setChecked(False)
            self.voice_on.blockSignals(False)
        self.update_voice_status()
        QTimer.singleShot(400, self.start_meter)

    # -- mic test: record what apps would hear, then play it back
    def mic_test(self):
        if self.test_stage:
            return
        source = V.VOICE_SOURCE if self.voice.running() else V.headset_mic_name()
        if not source:
            self.status("Headset microphone not found. Is the receiver plugged in?")
            return
        self.test_file = os.path.join(os.path.expanduser("~/.cache/gtune"), "mic-test.wav")
        os.makedirs(os.path.dirname(self.test_file), mode=0o700, exist_ok=True)
        self.test_stage = "record"
        self.test_btn.setEnabled(False)
        self.test_btn.setText("Recording… speak now")
        self.test_proc.start("pw-record", ["--target", source, "--channels", "1", self.test_file])
        QTimer.singleShot(6000, lambda: self.test_stage == "record" and self.test_proc.terminate())

    def mic_test_step(self, *_):
        if self.test_stage == "record" and os.path.exists(self.test_file):
            self.test_stage = "play"
            self.test_btn.setText("Playing it back…")
            self.test_proc.start("pw-play", [self.test_file])
            return
        self.test_stage = None
        try:
            os.remove(self.test_file)       # a recording of the user's voice: not kept after playback
        except OSError:
            pass
        self.test_btn.setEnabled(True)
        self.test_btn.setText("Record a 6 s test")

    def start_meter(self):
        if self.pages.currentIndex() != 1:
            return
        target = V.CLEAN_SOURCE if self.voice.running() else V.headset_mic_name()
        if target:
            self.meter.start(target)

    def on_page(self, index):
        if index == 1:
            self.start_meter()
        else:
            self.meter.stop()

    def build_hw(self):
        page = QWidget()
        row = QHBoxLayout(page)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)

        panel = Panel("Headset", 380)
        b = panel.body
        self.sidetone = QSlider(Qt.Orientation.Horizontal)
        self.sidetone.setRange(0, 128)
        self.sidetone.setAccessibleName("Sidetone")
        self.sidetone_value = label("0%", "value")
        self.sidetone_value.setMinimumWidth(48)
        self.sidetone_value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.sidetone.valueChanged.connect(lambda v: self.sidetone_value.setText(f"{round(v / 1.28)}%"))
        self.sidetone.sliderReleased.connect(self.apply_sidetone)
        self.sidetone.valueChanged.connect(lambda _v: None if self.sidetone.isSliderDown() else self.st_timer.start())
        self.st_timer = QTimer(self)
        self.st_timer.setSingleShot(True)
        self.st_timer.setInterval(300)
        self.st_timer.timeout.connect(self.apply_sidetone)
        b.addWidget(label("Sidetone"))
        b.addWidget(self.muted("Hear your own voice in the headset"))
        b.addWidget(hbox(self.sidetone, 12, self.sidetone_value))
        b.addSpacing(18)
        self.auto_off = Segmented(AUTO_OFF)
        self.auto_off.changed.connect(self.apply_inactive)
        b.addWidget(label("Turn off when idle"))
        b.addWidget(self.muted("Minutes without sound before it switches itself off. The headset can't report "
                               "its current setting, so pick one."))
        b.addWidget(hbox(self.auto_off, "stretch"))
        if not self.hc.available:
            b.addSpacing(18)
            note = QLabel("HeadsetControl is not installed, so these settings and the battery are unavailable. "
                          "See README.md.")
            note.setObjectName("warn")
            note.setWordWrap(True)
            b.addWidget(note)
            self.sidetone.setEnabled(False)
            self.auto_off.setEnabled(False)
        b.addStretch(1)
        firmware = self.hw.firmware()
        if firmware:
            b.addWidget(self.muted(f"Headset firmware {firmware}"))
        row.addWidget(panel)

        # Stage: the headset, and beside it the charge as it is right now.
        self.view = HeadsetView()
        self.level_text = label("—", "hero")
        self.level_text.setAccessibleName("Headset battery level")
        self.state_text = label("", "state")
        self.state_text.setFont(T.font(12, T.QFont.Weight.DemiBold, display=True, caps=True, spacing=8))
        self.eta_text = QLabel("")
        self.eta_text.setObjectName("body")
        self.live_dot = dot(T.HAIRLINE_STRONG)
        self.live_text = label("Not connected")
        self.live_fade = QTimer(self)
        self.live_fade.setSingleShot(True)
        self.live_fade.setInterval(450)
        self.live_fade.timeout.connect(lambda: self.live_dot.setStyleSheet(
            f"background: {T.ACCENT_PRESS}; border-radius: 5px;"))
        self.bar = ChargeBar()
        self.stats = {}
        stat_row = []
        for key, name in (("voltage", "Voltage"), ("rate", "Charging at"), ("runtime", "Per charge")):
            name_label, value = label(name), label("—", "value")
            self.stats[key] = (name_label, value)
            stat_row += [vbox(name_label, value, spacing=2), 28]
        self.battery_note = self.muted("")
        self.chart = ChargeChart()
        card = vbox(
            hbox(label("Battery"), "stretch", self.live_dot, 2, self.live_text),
            hbox(self.level_text, 18, vbox("stretch", self.state_text, self.eta_text, "stretch", spacing=2), "stretch"),
            self.bar, 6,
            hbox(*stat_row[:-1], "stretch", spacing=0), 2,
            self.battery_note, 14,
            label("Last 6 hours"), self.chart,
            spacing=10)
        card.setFixedWidth(420)
        area = Stage()
        al = QHBoxLayout(area)
        al.setContentsMargins(24, 20, 44, 20)
        al.setSpacing(28)
        al.addWidget(self.view, 1)
        al.addWidget(vbox("stretch", card, "stretch", spacing=0))
        row.addWidget(area, 1)
        return page

    @staticmethod
    def muted(text):
        lab = QLabel(text)
        lab.setObjectName("muted")
        lab.setWordWrap(True)
        return lab

    # -- battery, live
    def read_battery(self):
        if not self.hc.available:
            self.show_battery(None)
        elif self.reader.state() == QProcess.ProcessState.NotRunning:
            self.reader.start(self.hc.binary, ["-o", "JSON"])

    def on_battery_read(self, *_):
        try:
            devices = json.loads(bytes(self.reader.readAllStandardOutput()).decode()).get("devices") or []
            bat = (devices[0].get("battery") or {}) if devices else {}
        except (ValueError, AttributeError):
            bat = {}
        raw, state = bat.get("level", -1), bat.get("status", "")
        if raw is None or raw < 0 or state not in ("BATTERY_AVAILABLE", "BATTERY_CHARGING"):
            self.show_battery(None)
            return
        charging = state == "BATTERY_CHARGING"
        B.record(raw, charging, bat.get("voltage_mv"))
        info = B.reading(raw, charging, bat.get("voltage_mv"))
        self.show_battery(info)

    def show_battery(self, info):
        """Put one reading on the page; None means the headset is off, out of range or unreadable."""
        level = info["level"] if info else None
        if level is None:
            self.view.set_state(False, False)
            self.bar.set_state(None, False)
            self.level_text.setText("—")
            self.level_text.setStyleSheet(f"color: {T.MUTED};")
            self.state_text.setText("Headset off" if self.hc.available else "Unavailable")
            self.state_text.setStyleSheet(f"color: {T.MUTED};")
            self.eta_text.setText("Switch it on to see the charge" if self.hc.available
                                  else "HeadsetControl is not installed")
            self.live_dot.setStyleSheet(f"background: {T.HAIRLINE_STRONG}; border-radius: 5px;")
            self.live_text.setText("Not connected")
            for _name, value in self.stats.values():
                value.setText("—")
            self.battery_note.setText("")
            self.chart.set_points(B.history())
            self.on_battery(None)
            return
        charging, full = info["charging"], info["full"]
        low = level <= 15 and not charging
        self.view.set_state(True, charging)
        self.bar.set_state(level, charging, full)
        self.level_text.setText(f"{level}%")
        self.level_text.setStyleSheet(f"color: {T.DANGER if low else T.INK};")
        self.state_text.setText("Fully charged" if full else "Charging" if charging else "On battery")
        self.state_text.setStyleSheet(f"color: {level_color(level, charging).name()};")
        rate_name, rate_value = self.stats["rate"]
        if charging:
            self.eta_text.setText("You can unplug it" if full else B.describe(info))
            rate_name.setText("Charging at")
            rate_value.setText("—" if full else f"+{info['rate']:.2f} % / min")
        else:
            left = info.get("minutes")
            rate_name.setText("Time left")
            rate_value.setText(f"about {B.span_text(left)}" if left else "—")
            self.eta_text.setText("Charge it soon" if low else "")
        mv = info["voltage"]
        self.stats["voltage"][1].setText(f"{mv / 1000:.3f} V" if mv else "—")
        hours = info.get("runtime_h")
        self.stats["runtime"][1].setText(f"about {hours:g} h" if hours else "—")
        self.stats["runtime"][1].setToolTip(
            f"Measured from your own use; Logitech rates a new headset at {B.RATED_HOURS} h or more." if hours
            else "Measured after about an hour of use on battery with GTune or its tray agent running.")
        self.battery_note.setText(B.source_note(info))
        self.chart.set_points(B.history())
        self.live_dot.setStyleSheet(f"background: {T.ACCENT_HOVER}; border-radius: 5px;")
        self.live_fade.start()
        seconds = self.poll.interval() // 1000
        self.live_text.setText(f"Live · read every {seconds} s")
        self.on_battery(info)

    def apply_sidetone(self):
        ok, msg = self.hc.set_sidetone(self.sidetone.value())
        self.status(f"Sidetone {self.sidetone_value.text()}" if ok else f"Sidetone failed: {msg}")

    def apply_inactive(self, minutes):
        ok, msg = self.hc.set_inactive_time(minutes)
        self.status(("Auto-off disabled" if minutes == 0 else f"Turns off after {minutes} min idle")
                    if ok else f"Auto-off failed: {msg}")


# ----------------------------------------------------------------------------- touchpad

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

    def __init__(self, status):
        super().__init__()
        self.status = status
        self.pad = None
        self.loading = False
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(0, 0, 0, 0)
        self.page = None
        self.connect_device()

    def connect_device(self):
        if self.page:
            self.root.removeWidget(self.page)
            self.page.deleteLater()
        try:
            self.pad = TP.find_touchpad()
        except TP.TouchpadError:
            self.pad = None
        self.page = self.build() if self.pad else self.build_empty()
        self.root.addWidget(self.page)
        if self.pad:
            self.refresh()

    def build_empty(self):
        msg = QLabel("No touchpad found. Plug it in and click Try again. GTune reads touchpads through KWin, "
                     "so this needs a Plasma session.")
        msg.setObjectName("body")
        msg.setWordWrap(True)
        msg.setMaximumWidth(620)
        retry = QPushButton("Try again")
        retry.setObjectName("primary")
        retry.clicked.connect(self.connect_device)
        return vbox("stretch", label("Touchpad not available", "title"), msg, 8, retry, "stretch", spacing=14,
                    margins=(60, 40, 60, 40))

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
        lay.addWidget(hbox(label("Touchpad", "title"), "stretch", *( [self.on_switch, 18] if self.on_switch else []),
                           reset))

        grid = QGridLayout()
        grid.setHorizontalSpacing(28)
        grid.setVerticalSpacing(18)
        grid.setColumnMinimumWidth(0, 200)
        rows = []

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
            rows.append((self.row_label("Pointer speed", "Middle is libinput's default"),
                         hbox(self.speed, 14, self.speed_value, "stretch")))
        if ok["pointerAccelerationProfileFlat"] and ok["pointerAccelerationProfileAdaptive"]:
            self.accel = Segmented([("adaptive", "Adaptive"), ("flat", "Flat")])
            self.accel.changed.connect(lambda v: self.write(
                "pointerAccelerationProfileFlat" if v == "flat" else "pointerAccelerationProfileAdaptive", True))
            rows.append((self.row_label("Acceleration", "Adaptive: faster swipes go further. Flat: same distance "
                                        "at any speed"), hbox(self.accel, "stretch")))
        if ok["tapToClick"]:
            fingers = pad.tap_fingers
            taps = vbox(self.switch("tapToClick", "Tap to click"),
                        self.switch("tapAndDrag", "Double-tap and hold to drag"),
                        self.switch("tapDragLock", "Keep dragging after lifting your finger briefly"), spacing=10)
            rows.append((self.row_label("Tapping", f"The pad senses taps with up to {fingers} fingers"), taps))
            if ok["lmrTapButtonMap"] and fingers >= 2:
                self.tapmap = Segmented([(False, "Right click"), (True, "Middle click")])
                self.tapmap.changed.connect(lambda v: self.write("lmrTapButtonMap", v))
                note = ("Three fingers do the other one" if fingers >= 3 else "")
                rows.append((self.row_label("Two-finger tap", note), hbox(self.tapmap, "stretch")))
        if ok["clickMethodAreas"] and ok["clickMethodClickfinger"]:
            self.rclick = Segmented([("areas", "Bottom-right corner"), ("clickfinger", "Two-finger press")])
            self.rclick.changed.connect(lambda v: self.write(
                "clickMethodClickfinger" if v == "clickfinger" else "clickMethodAreas", True))
            rows.append((self.row_label("Right click", "When you press the pad down"), hbox(self.rclick, "stretch")))
        if ok["scrollTwoFinger"] or ok["scrollEdge"]:
            methods = [(m, t) for m, t, k in (("twofinger", "Two fingers", "scrollTwoFinger"),
                                              ("edge", "Right edge", "scrollEdge")) if ok[k]]
            self.scroll_method = Segmented(methods)
            self.scroll_method.changed.connect(lambda v: self.write(
                "scrollEdge" if v == "edge" else "scrollTwoFinger", True))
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
            rows.append((self.row_label("Scroll speed", "100% is the default"),
                         hbox(self.scroll_speed, 14, self.scroll_value, "stretch")))
        extras = [(k, t) for k, t in (
            ("disableWhileTyping", "Ignore the pad while typing"),
            ("disableEventsOnExternalMouse", "Turn off while a mouse is plugged in"),
            ("middleEmulation", "Press left and right together for middle click"),
            ("leftHanded", "Left-handed (swap left and right click)")) if ok[k]]
        if extras:
            rows.append((self.row_label("Behaviour", ""), vbox(*[self.switch(k, t) for k, t in extras], spacing=10)))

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

    def muted_info(self):
        pad = self.pad
        lab = HeadsetScreen.muted(f"{pad.name}  ·  USB {pad.vendor:04x}:{pad.product:04x}\n"
                                  "Changes apply at once and Plasma keeps them; you'll see them in "
                                  "System Settings too.")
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



# ----------------------------------------------------------------------------- window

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
        generic_art.draw(p, self.kind, self.rect().toRectF().adjusted(30, 20, -30, -20), accent=T.ACCENT,
                         zone_colors=self.zone_colors)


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
        self.note = muted_text("GTune has not been tested with this model. The controls on the left are built from "
                               "what the device says it supports, and your choices are sent again each time it is found.")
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
        while body.count() > 2:                 # keep the title and its spacing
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
        facts = [self.device.kind_label + (" · through a receiver" if self.device.via_receiver else ""),
                 battery_text(self.battery), f"Firmware {firmware}" if firmware else ""]
        self.line.setText("   ·   ".join(x for x in facts if x))
        if error is not None:
            msg = muted_text("The device did not answer. A wireless device sleeps when it is not used: move it or press "
                             "a key, then click “Read the device again”.")
            msg.setWordWrap(True)
            body.addWidget(msg)
            body.addStretch(1)
            return
        if not self.settings:
            msg = muted_text("This device reports nothing GTune can change. Its battery and firmware are shown on the right.")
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
            at = lambda pos, s=setting: s.lo + pos * max(1, s.step)        # noqa: E731
            if value is not None:
                slider.setValue(round((int(value) - setting.lo) / max(1, setting.step)))
            shown.setText(setting.text(at(slider.value())) if value is not None else "—")
            slider.valueChanged.connect(lambda pos, s=setting, lab=shown: lab.setText(s.text(at(pos))))
            # Dragging sends once, on release; the keyboard sends each step.
            slider.sliderReleased.connect(lambda s=setting, sl=slider: self.change(s, at(sl.value())))
            slider.valueChanged.connect(lambda pos, s=setting, sl=slider: None if sl.isSliderDown() else self.change(s, at(pos)))
            widget = vbox(muted_text(setting.label), hbox(slider, shown, spacing=10), spacing=4)
        else:                                   # a lighting zone: effect and colour
            state = dict(value) if isinstance(value, dict) else {"effect": None, "color": "#00b8fc"}
            swatch = QPushButton()
            swatch.setFixedSize(34, 30)
            swatch.setAccessibleName(f"{setting.label} colour")
            paint = lambda: swatch.setStyleSheet(      # noqa: E731
                f"background: {state['color']}; border: 1px solid {T.HAIRLINE_STRONG}; border-radius: 3px;")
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
                        state["effect"] = 1         # a colour only shows with an effect that uses one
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
        shown = dict(setting.choices).get(value, value) if setting.kind == "choice" else \
            setting.text(value) if setting.kind == "range" else ("on" if value is True else "off" if value is False else "set")
        self.status(f"{setting.label}: {shown}")
        if setting.kind == "light":
            self.art.zone_colors = {0: QColor(value["color"]) if value.get("effect") else None}
            self.art.update()


class TileRow(QScrollArea):
    """The row of device tiles; with more than fit, the wheel moves it sideways."""

    def wheelEvent(self, e):
        bar = self.horizontalScrollBar()
        if bar.maximum() > 0:
            bar.setValue(bar.value() - (e.angleDelta().y() or e.angleDelta().x()))
            e.accept()
        else:
            super().wheelEvent(e)


class HomeScreen(QWidget):
    """Every device that was found, side by side; pick one to set it up."""

    def __init__(self, open_device, rescan):
        super().__init__()
        self.open_device = open_device
        self.mouse = DeviceTile("mouse", "Mouse", width=344)
        self.headset = DeviceTile("headset", "Headset", width=344)
        self.touchpad = DeviceTile("touchpad", "Touchpad", width=344)
        self.row = QHBoxLayout()
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(28)
        inner = QWidget()
        inner.setLayout(self.row)
        self.scroll = TileRow()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        self.scroll.setWidget(inner)
        self.scroll.setFixedHeight(566)
        self.empty = muted_text("")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        again = QPushButton("Look for devices again")
        again.setObjectName("ghost")
        again.clicked.connect(rescan)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(40, 20, 40, 24)
        lay.addStretch(1)
        lay.addWidget(self.scroll)
        lay.addWidget(self.empty)
        lay.addStretch(1)
        lay.addWidget(hbox("stretch", again, "stretch"))

    def set_tiles(self, tiles, note=""):
        """tiles: [(tile, screen index)], in the order to show them."""
        while self.row.count():
            item = self.row.takeAt(0)
            if item.widget():
                item.widget().setParent(None)
        self.row.addStretch(1)
        for tile, index in tiles:
            tile.setFixedWidth(344 if len(tiles) <= 3 else 286)      # four fit side by side; more scroll
            try:
                tile.clicked.disconnect()
            except TypeError:
                pass
            tile.clicked.connect(lambda _c=False, i=index: self.open_device(i))
            self.row.addWidget(tile)
            tile.show()
        self.row.addStretch(1)
        self.empty.setText(note)
        self.empty.setVisible(bool(note))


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

        scan = D.discover()
        self.scan = scan
        self.headset_seen = False           # HeadsetControl answered, whatever the brand
        self.screens = QStackedWidget()
        self.home = HomeScreen(self.open_device, self.rescan)
        self.mouse = MouseScreen(self.show_status, scan.first("mouse"), bool(scan.denied))
        self.headset = HeadsetScreen(self.show_status, self.on_battery)
        self.touchpad = TouchpadScreen(self.show_status)
        self.titles = ["GTune", self.mouse.title, H.device_label(), "Touchpad"]
        self.hints = ["", "Settings are stored on the mouse", "", "Saved by Plasma"]
        for screen, controls in ((self.home, QWidget()), (self.mouse, self.mouse.topbar),
                                 (self.headset, hbox("stretch", self.top_gauge, 12, self.top_battery, "stretch", spacing=0)),
                                 (self.touchpad, QWidget())):
            self.screens.addWidget(screen)
            self.center.addWidget(controls)
        self.extras = []                    # further devices: [(screen, top bar controls, home tile)]
        self.add_extras()
        col.addWidget(self.screens, 1)
        self.setCentralWidget(root)
        self.statusBar().setSizeGripEnabled(False)
        for text, keys, slot in (
                ("Quit", "Ctrl+Q", self.close),
                ("All devices", "Alt+Left", lambda: self.open_device(self.HOME)),
                ("Save", "Ctrl+S", self.save_current)):
            action = QAction(text, self)
            action.setShortcut(keys)
            action.triggered.connect(slot)
            self.addAction(action)
        self.open_device(self.HOME)
        QTimer.singleShot(400, self.start_extras)

    # -- the devices that were found
    def mouse_screens(self):
        return [self.mouse] + [screen for screen, _c, _t in self.extras if isinstance(screen, MouseScreen)]

    def add_extras(self):
        """A screen and a home tile for every device beyond the first mouse and the first headset."""
        first_headset = self.scan.first("headset")
        for device in self.scan.devices:
            if device in (self.mouse.target, first_headset):
                continue
            if device.role == "mouse":
                screen = MouseScreen(self.show_status, device)
                controls, hint = screen.topbar, "Settings are stored on the mouse"
                known = bool(screen.session and screen.session.known_model)
                tile = DeviceTile("mouse" if known else "art:mouse", device.title, width=344)
            else:
                screen = GenericScreen(device, self.show_status)
                controls, hint = QWidget(), "Sent again whenever the device is found"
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
        self.scan = D.discover()
        found = [d for d in self.scan.devices if self.mouse.target and d.ident == self.mouse.target.ident]
        if not self.mouse.session or not found:
            self.mouse.target = found[0] if found else self.scan.first("mouse")
            self.mouse.denied = bool(self.scan.denied)
            self.mouse.connect_device()
        self.titles[1], self.titles[2] = self.mouse.title, H.device_label()
        self.add_extras()
        self.open_device(self.HOME)
        self.start_extras()
        count = len(self.scan.devices)
        self.show_status(f"{count} Logitech device{'' if count == 1 else 's'} found")

    def save_current(self):
        screen = self.screens.currentWidget()
        if not isinstance(screen, MouseScreen):
            screen = self.mouse
        if screen.session and screen.session.dirty:
            screen.apply()

    def refresh_home(self):
        """The tiles for what is there now, each with its status line."""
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
                tile.set_sub(f"Profile {session.active + 1} in use"
                             + ("  ·  unsaved changes" if session.dirty else ""))
            else:
                tile.zone_colors = {}
                tile.set_sub("Needs permission: click for the one-time step")
            tiles.append((tile, self.MOUSE))
        if self.scan.first("headset") or self.headset_seen:
            self.home.headset.setText(self.titles[self.HEADSET])
            self.home.headset.setAccessibleName(self.titles[self.HEADSET])
            tiles.append((self.home.headset, self.HEADSET))
        for offset, (screen, _controls, tile) in enumerate(self.extras):
            if isinstance(screen, MouseScreen):
                s2 = screen.session
                tile.zone_colors = {z: MouseScreen.zone_color(s2.profiles[s2.active].led(z))
                                    for z in range(P.LED_ZONES)} if s2 else {}
                tile.set_sub(f"Profile {s2.active + 1} in use" if s2 else "Not connected")
            else:
                tile.set_sub(screen.summary())
            tiles.append((tile, 4 + offset))
        if not self.touchpad.pad:
            self.touchpad.connect_device()
        self.home.touchpad.set_sub(self.touchpad.summary())
        tiles.append((self.home.touchpad, self.TOUCHPAD))
        note = "" if self.scan.devices or self.scan.denied or self.headset_seen else \
            "No Logitech device answered. Plug one in or wake it, then look again."
        self.home.set_tiles(tiles, note)

    def open_device(self, index):
        """Show the home screen (0) or one device's screen, and that screen's top bar."""
        self.screens.setCurrentIndex(index)
        self.center.setCurrentIndex(index)
        self.back.setVisible(index != self.HOME)
        self.mark.setText(self.titles[index].upper())
        self.mark.setFont(T.font(15 if index == self.HOME else 13, T.QFont.Weight.DemiBold, display=True,
                                 spacing=22 if index == self.HOME else 12))
        self.hint.setText(self.hints[index])
        if index == self.HEADSET:
            self.headset.on_page(self.headset.pages.currentIndex())
        else:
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
        self.top_battery.setToolTip((B.describe(info) if info else "") or
                                    ("Headset battery" if level is not None else "Headset not connected"))
        self.top_battery.setStyleSheet(f"color: {color or T.BODY};")

    def show_status(self, text):
        self.statusBar().showMessage(text, 8000)

    def closeEvent(self, event):
        self.headset.meter.stop()
        if any(m.session and m.session.dirty for m in self.mouse_screens()):
            if QMessageBox.question(self, "Unsaved changes",
                                    "Discard the changes you have not saved to the mouse?") != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("GTune")
    app.setDesktopFileName("gtune")
    app.setStyle("Fusion")
    T.load_fonts()
    app.setPalette(T.palette())
    app.setFont(T.font(10.5))
    app.setStyleSheet(T.switch_images())
    win = Window()
    win.show()
    sys.exit(app.exec())
