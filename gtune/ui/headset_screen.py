"""The page of a headset: sound, microphone and battery."""

import json
import os

from PyQt6.QtCore import QProcess, Qt, QTimer
from PyQt6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import battery as B
from .. import features as F
from .. import headset as H
from .. import voice as V
from . import theme as T
from .charge import ChargeBar, ChargeChart, HeadsetView, level_color
from .common import AUTO_OFF, Panel, Rail, dot, hbox, hline, label, vbox
from .widgets import (
    EqGraph,
    LevelMeter,
    Segmented,
    Stage,
)

ON_OFF = [(1, "On"), (0, "Off")]
# HeadsetControl capability -> (title, command-line flag, choices)
EXTRA_CONTROLS = [
    ("CAP_LIGHTS", "Lights", "--light", ON_OFF),
    ("CAP_VOICE_PROMPTS", "Voice prompts", "--voice-prompt", ON_OFF),
    ("CAP_NOTIFICATION_SOUND", "Test sound", "--notificate", [(0, "Low"), (1, "High")]),
    ("CAP_ROTATE_TO_MUTE", "Lift the boom to mute", "--rotate-to-mute", ON_OFF),
    ("CAP_EQUALIZER_PRESET", "Built-in sound preset", "--equalizer-preset", [(i, str(i + 1)) for i in range(4)]),
    ("CAP_NOISE_FILTER", "Microphone noise filter", "--noise-filter", [(0, "Off"), (1, "Low"), (2, "High")]),
    ("CAP_MICROPHONE_MUTE_LED_BRIGHTNESS", "Mute light", "--microphone-mute-led-brightness",
     [(0, "Off"), (1, "Low"), (2, "Medium"), (3, "High")]),
    ("CAP_MICROPHONE_VOLUME", "Microphone gain (headset)", "--microphone-volume",
     [(32, "25%"), (64, "50%"), (96, "75%"), (128, "100%")]),
    ("CAP_VOLUME_LIMITER", "Volume limiter", "--volume-limiter", ON_OFF),
    ("CAP_ANC", "Noise cancelling", "--anc", [(0, "Off"), (1, "Cancel"), (2, "Ambient")]),
    ("CAP_BT_WHEN_POWERED_ON", "Bluetooth at power-on", "--bt-when-powered-on", ON_OFF),
]

# How often the headset is read: with its page open, and in the background.
BATTERY_LIVE_MS, BATTERY_IDLE_MS = 3_000, 30_000


class HeadsetScreen(QWidget):
    def __init__(self, status, on_battery, found):
        super().__init__()
        self.status = status
        self.on_battery = on_battery
        self.found = found  # what was read from the headset before the page was built (see startup)
        self.hc = found.control
        self.eq = H.Equalizer()
        self.target = found.sink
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
        self.hw = self.found.hardware
        if self.eq.state.get("mode") not in ("headset", "pc") or (
            self.eq.state["mode"] == "headset" and not self.hw.has_eq
        ):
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
        tip = QLabel(
            "Drag a point up or down. Double-click resets a band. With the graph focused, "
            "← → pick a band and ↑ ↓ move it one step."
        )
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
            self.eq_on.setChecked(False)  # switches the current one off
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
            self.eq_state.setText(
                ("Active · " if on else "Off · ") + "the curve is stored in the headset itself, "
                "in whole dB, and applies to every app, with GTune closed and on other devices too."
            )
        elif on:
            self.eq_state.setText(
                f"Active · all sound goes through “{H.device_label()} (GTune EQ)” on this PC. "
                "Changes apply instantly, in 0.5 dB steps."
            )
        else:
            self.eq_state.setText(
                "Off · switch it on to hear the curve. Your edits are kept either way."
                + ("" if self.hw.has_eq else " (This headset did not report an equalizer of its own.)")
            )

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
        self.voice_sliders, self.voice_values, self.voice_switches, self.voice_groups = {}, {}, {}, {}
        page = QWidget()
        row = QHBoxLayout(page)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        center = QWidget()
        cl = QVBoxLayout(center)
        cl.setContentsMargins(36, 26, 36, 24)
        cl.setSpacing(12)
        self.add_mic_test(cl)
        self.add_levels(cl)
        self.add_advanced(cl)
        missing = self.found.missing_plugins
        if missing:
            note = QLabel(
                "Missing: " + ", ".join(missing) + ". Install swh-plugins and tap-plugins (on Fedora ladspa-swh-plugins "
                "and ladspa-tap-plugins) for the gate, de-esser, compressor and limiter; until then those stages "
                "are skipped."
            )
            note.setObjectName("warn")
            note.setWordWrap(True)
            cl.addWidget(note)
        cl.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(center)
        row.addWidget(scroll, 1)
        row.insertWidget(0, self.voice_panel())

        self.voice_pending = set()
        self.voice_timer = QTimer(self)
        self.voice_timer.setSingleShot(True)
        self.voice_timer.setInterval(120)
        self.voice_timer.timeout.connect(self.push_voice_sliders)
        self.fill_voice_presets()
        self.load_voice()
        return page

    def add_mic_test(self, cl):
        """The master switch, the test recording and the live level."""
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

    def add_levels(self, cl):
        """Levels, voice EQ and the cleanup switches."""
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
        levels = vbox(
            label("Levels"),
            hbox(mic_name, self.mic_level, 8, self.mic_level_value, spacing=6),
            self.voice_slider("input_db", "Input gain"),
            self.voice_slider("level_db", "Output level"),
            spacing=6,
        )
        eq = vbox(
            label("Voice EQ"),
            self.voice_group(
                "eq_on",
                "Shape the voice",
                "Three bands: body, presence and air",
                ("eq_low_db", "Low"),
                ("eq_mid_db", "Mid"),
                ("eq_high_db", "High"),
            ),
            spacing=6,
        )
        cl.addWidget(hbox(levels, 36, eq, spacing=0))
        cl.addWidget(hline())
        cl.addWidget(label("Cleanup"))
        cl.addWidget(
            hbox(
                self.voice_switch("noise_suppression", "Noise reduction", "Removes fans, hum and background noise"),
                26,
                self.voice_switch(
                    "transient_suppression", "Keyboard click suppression", "Softens key and mouse clicks"
                ),
                26,
                self.voice_switch(
                    "gain_control", "Automatic level", "Rides your level for you; leave off when the compressor is on"
                ),
                "stretch",
                spacing=0,
            )
        )
        cl.addWidget(hline())

    def add_advanced(self, cl):
        """The stages that stay hidden until asked for."""
        self.advanced_on = QCheckBox("Advanced controls")
        self.advanced_on.toggled.connect(self.show_advanced)
        cl.addWidget(self.advanced_on)
        left = vbox(
            self.voice_group("hpf_on", "High-pass filter", "Cuts rumble below the voice", ("hpf_hz", "Frequency")),
            10,
            self.voice_group(
                "gate_on",
                "Expander / gate",
                "Turns the mic down between words (orange line on the meter)",
                ("gate_db", "Threshold"),
                ("gate_range_db", "Reduction"),
                ("gate_attack_ms", "Attack"),
                ("gate_hold_ms", "Hold"),
                ("gate_release_ms", "Release"),
            ),
            10,
            self.voice_group(
                "limit_on",
                "Limiter",
                "Nothing gets louder than this, so shouting does not clip",
                ("limit_db", "Ceiling"),
            ),
            "stretch",
            spacing=6,
        )
        right = vbox(
            self.voice_group(
                "deess_on",
                "De-esser",
                "Turns sharp “s” sounds down",
                ("deess_db", "Threshold"),
                ("deess_ratio", "Ratio"),
                ("deess_hz", "Frequency"),
            ),
            10,
            self.voice_group(
                "comp_on",
                "Compressor",
                "Evens out quiet and loud speech",
                ("comp_db", "Threshold"),
                ("comp_ratio", "Ratio"),
                ("comp_attack_ms", "Attack"),
                ("comp_release_ms", "Release"),
                ("comp_makeup_db", "Makeup gain"),
            ),
            "stretch",
            spacing=6,
        )
        self.advanced = hbox(left, 36, right, spacing=0)
        cl.addWidget(self.advanced)

    def voice_panel(self):
        """The presets beside the page."""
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
        b.addWidget(
            self.muted(
                f"Apps record from “{H.device_label()} Mic (GTune voice)”. Everything changes live except "
                "the three cleanup switches, which restart the chain for a moment."
            )
        )
        b.addStretch(1)
        return panel

    def voice_slider(self, key, title):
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

    def voice_switch(self, key, title, tip=""):
        sw = QCheckBox(title)
        sw.setToolTip(tip)
        sw.toggled.connect(lambda on, k=key: self.voice_change(**{k: on}))
        self.voice_switches[key] = sw
        return sw

    def voice_group(self, key, title, tip, *keys_titles):
        """A stage: its switch, then its sliders, greyed out while the stage is off."""
        rows = [self.voice_slider(k, t) for k, t in keys_titles]
        self.voice_groups[key] = [k for k, _t in keys_titles]
        return vbox(self.voice_switch(key, title, tip), *rows, spacing=6)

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
        level = V.mic_volume() if self.found is None else self.found.mic_volume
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
            self.voice_status.setText(
                "On · apps that use your default microphone hear the processed voice. "
                "The meter shows the level going into the gate."
            )
        else:
            self.voice_status.setText(
                "Off · apps hear the raw headset mic. Your settings are kept, and the meter "
                "shows the raw mic so you can still set the gate."
            )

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
            os.remove(self.test_file)  # a recording of the user's voice: not kept after playback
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
        if self.found.has("CAP_SIDETONE"):
            b.addWidget(label("Sidetone"))
            b.addWidget(self.muted("Hear your own voice in the headset"))
            b.addWidget(hbox(self.sidetone, 12, self.sidetone_value))
            b.addSpacing(18)
        self.auto_off = Segmented(AUTO_OFF)
        self.auto_off.changed.connect(self.apply_inactive)
        if self.found.has("CAP_INACTIVE_TIME"):
            b.addWidget(label("Turn off when idle"))
            b.addWidget(
                self.muted(
                    "Minutes without sound before it switches itself off. The headset can't report "
                    "its current setting, so pick one."
                )
            )
            b.addWidget(hbox(self.auto_off, "stretch"))
        self.add_extra_controls(b)
        if not self.hc.available:
            b.addSpacing(18)
            note = QLabel(
                "HeadsetControl is not installed, so these settings and the battery are unavailable. See README.md."
            )
            note.setObjectName("warn")
            note.setWordWrap(True)
            b.addWidget(note)
            self.sidetone.setEnabled(False)
            self.auto_off.setEnabled(False)
        b.addStretch(1)
        firmware = self.found.firmware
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
        self.live_fade.timeout.connect(
            lambda: self.live_dot.setStyleSheet(f"background: {T.ACCENT_PRESS}; border-radius: 5px;")
        )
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
            self.bar,
            6,
            hbox(*stat_row[:-1], "stretch", spacing=0),
            2,
            self.battery_note,
            14,
            label("Last 6 hours"),
            self.chart,
            spacing=10,
        )
        card.setFixedWidth(420)
        area = Stage()
        al = QHBoxLayout(area)
        al.setContentsMargins(24, 20, 44, 20)
        al.setSpacing(28)
        al.addWidget(self.view, 1)
        al.addWidget(vbox("stretch", card, "stretch", spacing=0))
        row.addWidget(area, 1)
        return page

    def add_extra_controls(self, body):
        """Switches and choices for whatever else HeadsetControl says this headset has. None of them can
        be read back, so what was last sent is shown."""
        key = f"headset-{self.found.model}"
        saved = F.load_saved().get(key, {})
        for capability, title, flag, choices in EXTRA_CONTROLS:
            if not self.found.status or capability not in self.found.status.get("capabilities", []):
                continue

            def send(value, flag=flag, title=title):
                ok, msg = self.hc.send(flag, value)
                if ok:
                    F.remember(key, flag, value)
                self.status(f"{title} set" if ok else f"{title} failed: {msg}")

            pick = Segmented(choices)
            pick.set_value(saved.get(flag))
            pick.changed.connect(send)
            body.addSpacing(14)
            body.addWidget(label(title))
            body.addWidget(hbox(pick, "stretch"))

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
            info = B.from_status(devices[0]) if devices else None
        except (ValueError, AttributeError):
            info = None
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
            self.eta_text.setText(
                "Switch it on to see the charge" if self.hc.available else "HeadsetControl is not installed"
            )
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
            rate_value.setText("—" if full or info["rate"] is None else f"+{info['rate']:.2f} % / min")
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
            f"Measured from your own use; Logitech rates a new headset at {B.RATED_HOURS} h or more."
            if hours
            else "Measured after about an hour of use on battery with GTune or its tray agent running."
        )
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
        self.status(
            ("Auto-off disabled" if minutes == 0 else f"Turns off after {minutes} min idle")
            if ok
            else f"Auto-off failed: {msg}"
        )
