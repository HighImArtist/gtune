"""Macro recorder: press keys and they become steps with their real timing; edit the steps, pick how the
macro repeats, and it is stored in one of the mouse's macro slots with the next save."""

import time

from PyQt6.QtCore import QEvent, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMenu,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from .. import profiles as P
from . import theme as T
from .widgets import Segmented

QT_MODIFIERS = {
    Qt.Key.Key_Control: 0x01,
    Qt.Key.Key_Shift: 0x02,
    Qt.Key.Key_Alt: 0x04,
    Qt.Key.Key_Meta: 0x08,
    Qt.Key.Key_Super_L: 0x08,
    Qt.Key.Key_Super_R: 0x80,
    Qt.Key.Key_AltGr: 0x40,
}
QT_NAMES = {
    Qt.Key.Key_Return: "Enter",
    Qt.Key.Key_Enter: "NumEnter",
    Qt.Key.Key_Escape: "Esc",
    Qt.Key.Key_Backspace: "Backspace",
    Qt.Key.Key_Tab: "Tab",
    Qt.Key.Key_Backtab: "Tab",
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
    Qt.Key.Key_NumLock: "NumLock",
    Qt.Key.Key_ScrollLock: "ScrollLock",
}
REPEATS = [("once", "Play once"), ("held", "Repeat while held"), ("toggle", "Repeat until pressed again")]
CLICK_HOLD_MS = 30


def key_of(event):
    """(modifier bits, HID usage) for a Qt key event, or None for a key a macro cannot hold.
    The scan code is the physical key, which is what the mouse replays; the Qt key is the fallback."""
    code = event.nativeScanCode() - 8
    if code in P.EVDEV_MODIFIERS:
        return P.EVDEV_MODIFIERS[code], 0
    if code in P.EVDEV_USAGES:
        return 0, P.EVDEV_USAGES[code]
    try:
        key = Qt.Key(event.key())
    except ValueError:
        key = None
    if key in QT_MODIFIERS:
        return QT_MODIFIERS[key], 0
    name = QT_NAMES.get(key)
    if name is None and key is not None and Qt.Key.Key_F1.value <= key.value <= Qt.Key.Key_F24.value:
        name = f"F{key.value - Qt.Key.Key_F1.value + 1}"
    if name is None and 0x20 < event.key() < 0x7F:
        name = chr(event.key()).upper()
    usage = P.KEY_USAGES.get(name)
    return (0, usage) if usage else None


class Recorder(QPushButton):
    """Click to start, press keys, click again to stop. Reports each press and release with the time
    since the one before it."""

    recorded = pyqtSignal(object, int)  # Step, ms since the previous event (0 for the first)

    def __init__(self):
        super().__init__("Start recording")
        self.setCheckable(True)
        self.setMinimumHeight(44)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.down = set()
        self.last = None
        self.toggled.connect(self.on_toggle)

    def on_toggle(self, on):
        self.down.clear()
        self.last = None
        self.setText("Recording · press your keys, then click here to stop" if on else "Start recording")
        if on:
            self.setFocus()

    def event(self, e):
        kind = e.type()
        if self.isChecked() and kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease, QEvent.Type.ShortcutOverride):
            # Everything typed belongs to the macro: no Esc closing the dialog, no Tab moving focus.
            if kind != QEvent.Type.ShortcutOverride and not e.isAutoRepeat():
                self.take(e, kind == QEvent.Type.KeyPress)
            e.accept()
            return True
        return super().event(e)

    def take(self, e, press):
        key = key_of(e)
        if key is None:
            return
        if press and key in self.down:
            return  # already held: a repeat the system did not mark as one
        if press:
            self.down.add(key)
        elif key not in self.down:
            return  # the release of the key that started the recording
        else:
            self.down.discard(key)
        now = time.monotonic()
        gap = 0 if self.last is None else max(1, round((now - self.last) * 1000))
        self.last = now
        self.recorded.emit(P.Step("key_down" if press else "key_up", key[1], key[0]), gap)

    def focusOutEvent(self, e):
        if self.isChecked():
            self.setChecked(False)
        super().focusOutEvent(e)


class MacroDialog(QDialog):
    """Create or edit one macro. After exec(): `macro` and `name` hold the result, or `deleted` is set."""

    def __init__(self, parent, macro, name, capacity, slot_text, users_text=""):
        super().__init__(parent)
        self.setWindowTitle("Edit macro" if macro else "Record a macro")
        self.setMinimumSize(520, 640)
        self.capacity = capacity
        self.slot_text = slot_text
        self.editing = macro is not None
        self.steps = [P.Step(s.kind, s.value, s.mods, s.raw) for s in macro.steps] if macro else []
        self.macro, self.name, self.deleted = None, name, False

        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(10)
        lay.addWidget(self.caption("Name"))
        self.name_edit = QLineEdit(name)
        self.name_edit.setMaxLength(32)
        lay.addWidget(self.name_edit)

        self.recorder = Recorder()
        self.recorder.recorded.connect(self.on_recorded)
        lay.addWidget(self.recorder)
        lay.addWidget(
            self.note(
                "Keys are recorded with the pauses you leave between them. Mouse clicks and extra "
                "waits are added with the buttons under the list."
            )
        )

        lay.addWidget(self.caption("Steps"))
        self.list = QListWidget()
        self.list.setStyleSheet(
            f"QListWidget {{ background: {T.RAISED}; border: 1px solid {T.HAIRLINE_STRONG}; border-radius: 3px; padding: 4px; }}"
            f"QListWidget::item {{ padding: 5px 8px; border-radius: 4px; color: {T.BODY}; }}"
            f"QListWidget::item:selected {{ background: rgba(0,184,252,0.18); color: {T.INK}; }}"
        )
        self.list.setAccessibleName("Macro steps")
        lay.addWidget(self.list, 1)

        row = QHBoxLayout()
        row.setSpacing(8)
        add_wait = QPushButton("Add wait…")
        add_wait.clicked.connect(self.add_wait)
        add_click = QPushButton("Add click")
        menu = QMenu(add_click)
        for n, text in P.MOUSE_BUTTONS.items():
            menu.addAction(text, lambda n=n: self.add_click(n))
        add_click.setMenu(menu)
        remove = QPushButton("Remove step")
        remove.clicked.connect(self.remove_step)
        clear = QPushButton("Clear")
        clear.setObjectName("ghost")
        clear.clicked.connect(self.clear_steps)
        for w in (add_wait, add_click, remove):
            row.addWidget(w)
        row.addStretch(1)
        row.addWidget(clear)
        lay.addLayout(row)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.wait_ms = QSpinBox()
        self.wait_ms.setRange(1, 5000)
        self.wait_ms.setValue(50)
        self.wait_ms.setSuffix(" ms")
        self.wait_ms.setAccessibleName("Wait between steps")
        same = QPushButton("Same wait between all steps")
        same.clicked.connect(lambda: self.set_waits(self.wait_ms.value()))
        none = QPushButton("No waits")
        none.setObjectName("ghost")
        none.clicked.connect(lambda: self.set_waits(0))
        row.addWidget(self.wait_ms)
        row.addWidget(same)
        row.addStretch(1)
        row.addWidget(none)
        lay.addLayout(row)

        lay.addSpacing(4)
        lay.addWidget(self.caption("When the button is pressed"))
        self.repeat = Segmented(REPEATS)
        self.repeat.set_value(macro.repeat if macro else "once")
        self.repeat.changed.connect(lambda _v: self.show_size())
        lay.addWidget(self.repeat)
        self.state = self.note("")
        lay.addWidget(self.state)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.delete_btn = QPushButton("Delete macro")
        self.delete_btn.setObjectName("ghost")
        self.delete_btn.setVisible(self.editing)
        self.delete_btn.setEnabled(not users_text)
        self.delete_btn.clicked.connect(self.delete)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        self.save_btn = QPushButton("Save macro")
        self.save_btn.setObjectName("primary")
        self.save_btn.clicked.connect(self.save)
        for w in (cancel, self.save_btn):
            w.setAutoDefault(False)
        row.addWidget(self.delete_btn)
        row.addStretch(1)
        row.addWidget(cancel)
        row.addWidget(self.save_btn)
        lay.addLayout(row)
        if users_text:
            lay.addWidget(
                self.note(f"In use on {users_text}. Give that button another action before deleting this macro.")
            )
        for btn in self.findChildren(QPushButton):
            btn.setAutoDefault(False)
        self.fill()

    @staticmethod
    def caption(text):
        lab = QLabel(text)
        lab.setObjectName("label")
        lab.setFont(T.font(8.5, T.QFont.Weight.DemiBold, display=True, caps=True, spacing=8))
        return lab

    @staticmethod
    def note(text):
        lab = QLabel(text)
        lab.setObjectName("muted")
        lab.setWordWrap(True)
        return lab

    # -- steps
    def fill(self, select=None):
        self.list.clear()
        for step in self.steps:
            self.list.addItem(("      " if step.kind == "delay" else "") + step.describe())
        if select is not None and self.steps:
            self.list.setCurrentRow(max(0, min(select, len(self.steps) - 1)))
        elif self.steps:
            self.list.scrollToBottom()
        self.show_size()

    def built(self):
        return P.Macro(list(self.steps), self.repeat.value() or "once").tidied()

    def show_size(self):
        used = len(self.built().encode())
        actions = sum(1 for s in self.steps if s.kind != "delay")
        fits = used <= self.capacity
        text = (
            f"{used} of {self.capacity} bytes · {self.slot_text}"
            if fits
            else f"Too long: {used} bytes, {self.capacity} fit in one slot. Remove steps or waits."
        )
        if fits and self.repeat.value() == "toggle":
            text += " · it keeps playing until you press the button again; unplugging the mouse always stops it"
        self.state.setText(text)
        self.state.setStyleSheet("" if fits else f"color: {T.DANGER};")
        self.save_btn.setEnabled(fits and actions > 0)

    def insert_at(self):
        row = self.list.currentRow()
        return row + 1 if row >= 0 else len(self.steps)

    def on_recorded(self, step, gap):
        if gap and self.steps:
            self.steps.append(P.Step("delay", gap))
        self.steps.append(step)
        self.fill()

    def add_wait(self):
        ms, ok = QInputDialog.getInt(self, "Add wait", "Milliseconds", 100, 1, P.MAX_DELAY)
        if ok:
            at = self.insert_at()
            self.steps.insert(at, P.Step("delay", ms))
            self.fill(at)

    def add_click(self, button):
        at = self.insert_at()
        self.steps[at:at] = [P.Step("button_down", button), P.Step("delay", CLICK_HOLD_MS), P.Step("button_up", button)]
        self.fill(at + 2)

    def remove_step(self):
        row = self.list.currentRow()
        if 0 <= row < len(self.steps):
            del self.steps[row]
            self.fill(row)

    def clear_steps(self):
        self.steps = []
        self.fill()

    def set_waits(self, ms):
        """The same wait between every two steps, or none at all."""
        actions = [s for s in self.steps if s.kind != "delay"]
        self.steps = []
        for i, step in enumerate(actions):
            if i and ms:
                self.steps.append(P.Step("delay", ms))
            self.steps.append(step)
        self.fill()

    # -- result
    def save(self):
        self.recorder.setChecked(False)
        self.macro = self.built()
        self.name = self.name_edit.text().strip() or self.name
        self.accept()

    def delete(self):
        self.deleted = True
        self.accept()
