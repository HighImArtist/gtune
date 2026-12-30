"""The page of a mouse: sensitivity, buttons, lighting and profiles."""

import subprocess

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QAction, QColor
from PyQt6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QColorDialog,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .. import agent as A
from .. import devices as D
from .. import headset as H
from .. import profiles as P
from ..hidpp import HidppError
from ..mouse import BACKUP_DIR, open_mouse
from . import g502, generic_art
from . import theme as T
from .common import (
    RATES,
    SWATCHES,
    UDEV_RULE,
    Panel,
    Rail,
    RecordButton,
    dot,
    hbox,
    hline,
    label,
    muted_text,
    stage,
    vbox,
)
from .macros import MacroDialog
from .widgets import (
    DeviceView,
    DpiTrack,
    IconButton,
    ProfilePicker,
    Segmented,
)


class MouseScreen(QWidget):
    """A mouse with onboard profiles. `device` is the one this screen is for; without one it takes the
    first such mouse it finds."""

    def __init__(self, status, device=None, denied=False, opened=None):
        super().__init__()
        self.status = status
        self.target = device
        self.denied = denied  # a Logitech device was found that this user may not open
        self.session = None
        self.gshift = False
        self.loading = False
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(0, 0, 0, 0)
        self.root.setSpacing(0)
        self.topbar = QWidget()  # profile controls; the window shows them in its top bar
        self.topbar_row = QHBoxLayout(self.topbar)
        self.topbar_row.setContentsMargins(0, 0, 0, 0)
        self.topbar_row.setSpacing(8)
        self.connect_device(opened)

    # -- lifecycle
    def connect_device(self, opened=None):
        """`opened` is an open_mouse() result made before the page was built."""
        for lay in (self.root, self.topbar_row):
            while lay.count():
                item = lay.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
        if self.session:
            self.session.close()
        nothing = (None, "permission" if self.denied else "missing")
        self.session, error = opened or (open_mouse(self.target) if self.target else nothing)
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
            text = (
                "GTune needs permission to talk to the mouse. Run this once, then click Try again:\n\n"
                f"sudo cp '{UDEV_RULE}' /etc/udev/rules.d/ && sudo udevadm control --reload-rules "
                "&& sudo udevadm trigger"
            )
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
        box = vbox(
            "stretch",
            label("Mouse not available", "title"),
            msg,
            8,
            retry,
            "stretch",
            spacing=14,
            margins=(60, 40, 60, 40),
        )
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
        row.addWidget(
            Rail(
                [
                    ("assign", "Assignments"),
                    ("sensitivity", "Sensitivity (DPI)"),
                    ("lighting", "Lighting"),
                    ("game", "Game profiles"),
                ],
                self.pages,
            )
        )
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
        tabs = Segmented(
            [(0, "Mouse"), (1, "Keys"), (2, "Media"), (3, "System"), (4, "Macros"), (5, "Off")], style="tab"
        )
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

        self.cat_stack.addWidget(
            command_list([(P.MOUSE_BUTTONS.get(n, f"Mouse button {n}"), P.Binding.mouse(n)) for n in range(1, 9)])
        )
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
            f"QListWidget::item:selected {{ background: rgba(0,184,252,0.18); color: {T.INK}; }}"
        )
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
            + "Macros are stored on the mouse and play on any PC. Click one to put it on the selected button."
        )

    def macro_dialog(self, sector, macro):
        slots = list(self.session.macros)
        names = self.session.button_names()
        users = (
            ", ".join(
                f"profile {p + 1} · {names[b]}" + (" (G-Shift)" if g else "")
                for p, b, g in self.session.macro_users(sector)
            )
            if macro
            else ""
        )
        dialog = MacroDialog(
            self,
            macro,
            self.session.macro_name(sector),
            self.session.onboard.macro_capacity,
            f"slot {slots.index(sector) + 1} of {len(slots)}",
            users,
        )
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
        for mark, text in (
            (dot(T.ACCENT), "Stage"),
            (dot(T.SNIPER), "Sniper stage"),
            (dot(T.CANVAS, ring=T.INK), "Default stage"),
        ):
            b.addWidget(hbox(mark, 6, muted_text(text), "stretch", spacing=4))
        b.addSpacing(10)
        for text in (
            "Drag a marker, or focus the track and use the arrow keys (Shift for bigger steps).",
            "The DPI buttons step through the stages that are on. Hold the sniper button to drop "
            "to the sniper stage until you let go.",
        ):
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
        self.effect = Segmented(
            [(P.LED_OFF, "Off"), (P.LED_ON, "Fixed"), (P.LED_CYCLE, "Cycle"), (P.LED_BREATHING, "Breathe")]
        )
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
        intro = QLabel(
            "Like G HUB's game detection: when a window you list here gets focus, the mouse "
            "switches to its profile, and switches back when you leave it. The GTune agent in the "
            "system tray does this, along with headset battery alerts."
        )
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
        tip = QLabel(
            "Start the game, click back to GTune, then press Refresh list: the game shows up with its "
            "window title. Steam games usually appear as steam_app_<number>."
        )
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
        row.setStyleSheet(
            f"QWidget#rule {{ background: {T.PANEL}; border: 1px solid {T.HAIRLINE}; border-radius: 3px; }}"
        )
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
        self.has_gshift = any(p.binding(b).kind == "special" and p.binding(b).raw[1] == 0x0B for b in range(len(names)))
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
        self.device.zone_colors = self.light_view.zone_colors  # the mouse glows in its colours on every page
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
        self.device.zone_colors = self.light_view.zone_colors  # the mouse glows in its colours on every page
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
        if (
            QMessageBox.question(
                self,
                "Factory defaults",
                f"Replace profile {p.index + 1} with the mouse's factory profile? "
                "Nothing is written until you click Save to mouse.",
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        _, err = self.guarded(lambda: self.session.factory_reset(p.index))
        if not err:
            self.status("Factory profile loaded · click Save to mouse to write it")
        self.refresh()

    def restore_backup(self):
        path, _ = QFileDialog.getOpenFileName(self, "Restore onboard memory", BACKUP_DIR, "GTune backups (*.json)")
        if not path:
            return
        if (
            QMessageBox.question(self, "Restore", "Write this backup to the mouse now?")
            != QMessageBox.StandardButton.Yes
        ):
            return
        _, err = self.guarded(lambda: self.session.onboard.restore(path, BACKUP_DIR))
        if not err:
            self.status("Backup restored")
        self.revert()
