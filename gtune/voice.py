"""Microphone voice chain in the manner of G HUB's Blue VO!CE, built from PipeWire modules.

Stage 1, libpipewire-module-echo-cancel with the WebRTC engine: noise reduction, keyboard click
(transient) suppression and automatic level.
Stage 2, libpipewire-module-filter-chain, in this order: input gain, high-pass filter, expander/gate,
three-band voice EQ, de-esser, compressor, limiter, output level. Stage 2 is the source apps record
from. Every stage 2 control changes live; a stage that is switched off stays in the chain with
neutral settings, so switching never interrupts the microphone.

The gate, de-esser, compressor and limiter are LADSPA plugins (Steve Harris' Gate, SC2 and SC4 mono,
TAP Scaling Limiter) kept in `~/.local/share/gtune/ladspa`; `install.sh` fetches them from Ubuntu's
archive. Without them the chain still runs, minus those stages. The de-esser is SC2 listening only to
what is above the de-ess frequency (a high-passed copy on its sidechain), so it turns the voice down
for the length of a sharp "s" and leaves everything else alone.
"""

import json
import os
import shutil
import time

from .headset import CONFIG_DIR, _node_id, _pw_nodes, conf_text, device_label, run, unit_arg

VOICE_CONF = os.path.join(CONFIG_DIR, "voice.conf")
VOICE_STATE = os.path.join(CONFIG_DIR, "voice.json")
VOICE_UNIT = "gtune-voice.service"
VOICE_SOURCE = "gtune_voice"
VOICE_INPUT = "gtune_voice_input"
CLEAN_SOURCE = "gtune_voice_clean"
UNIT_PATH = os.path.expanduser(f"~/.config/systemd/user/{VOICE_UNIT}")
LADSPA_DIR = os.path.expanduser("~/.local/share/gtune/ladspa")
LADSPA_DIRS = (LADSPA_DIR, "/usr/lib/ladspa", "/usr/lib64/ladspa")  # ours first, then the distribution's packages
PLUGINS = {"gate": "gate_1410.so", "deess": "sc2_1426.so", "comp": "sc4m_1916.so", "limit": "tap_limiter.so"}

DEFAULTS = {
    "enabled": False,
    "preset": "Natural",
    "custom": {},
    "show_advanced": False,
    # stage 1
    "noise_suppression": True,
    "transient_suppression": True,
    "gain_control": False,
    # stage 2
    "input_db": 0.0,
    "hpf_on": True,
    "hpf_hz": 80.0,
    "gate_on": True,
    "gate_db": -50.0,
    "gate_range_db": -40.0,
    "gate_attack_ms": 5.0,
    "gate_hold_ms": 200.0,
    "gate_release_ms": 150.0,
    "eq_on": True,
    "eq_low_db": 0.0,
    "eq_mid_db": 0.0,
    "eq_high_db": 2.0,
    "deess_on": True,
    "deess_db": -26.0,
    "deess_ratio": 4.0,
    "deess_hz": 6000.0,
    "comp_on": True,
    "comp_db": -18.0,
    "comp_ratio": 2.5,
    "comp_attack_ms": 10.0,
    "comp_release_ms": 150.0,
    "comp_makeup_db": 3.0,
    "limit_on": True,
    "limit_db": -3.0,
    "level_db": 0.0,
}

# What a preset sets: the sound-shaping stages. Input gain, output level and stage 1 stay as they are.
PRESET_KEYS = (
    "hpf_on",
    "hpf_hz",
    "gate_on",
    "gate_db",
    "gate_range_db",
    "gate_attack_ms",
    "gate_hold_ms",
    "gate_release_ms",
    "eq_on",
    "eq_low_db",
    "eq_mid_db",
    "eq_high_db",
    "deess_on",
    "deess_db",
    "deess_ratio",
    "deess_hz",
    "comp_on",
    "comp_db",
    "comp_ratio",
    "comp_attack_ms",
    "comp_release_ms",
    "comp_makeup_db",
    "limit_on",
    "limit_db",
)


def _preset(**changes):
    values = {k: DEFAULTS[k] for k in PRESET_KEYS}
    values.update(changes)
    return values


PRESETS = {
    "Natural": _preset(),
    "Broadcaster 1": _preset(
        hpf_hz=90.0,
        gate_db=-48.0,
        eq_low_db=4.0,
        eq_mid_db=-1.0,
        eq_high_db=3.0,
        deess_db=-28.0,
        comp_db=-22.0,
        comp_ratio=4.0,
        comp_makeup_db=6.0,
        limit_db=-2.0,
    ),
    "Broadcaster 2": _preset(
        hpf_hz=70.0,
        gate_db=-46.0,
        eq_low_db=6.0,
        eq_mid_db=-2.0,
        eq_high_db=4.0,
        deess_db=-30.0,
        comp_db=-26.0,
        comp_ratio=6.0,
        comp_release_ms=220.0,
        comp_makeup_db=8.0,
        limit_db=-2.0,
    ),
    "AM radio": _preset(
        hpf_hz=300.0,
        eq_low_db=-12.0,
        eq_mid_db=8.0,
        eq_high_db=-10.0,
        deess_on=False,
        comp_db=-28.0,
        comp_ratio=8.0,
        comp_attack_ms=3.0,
        comp_makeup_db=9.0,
        limit_db=-4.0,
    ),
    "Crisp and modern": _preset(
        hpf_hz=100.0,
        eq_low_db=-2.0,
        eq_mid_db=1.0,
        eq_high_db=6.0,
        deess_db=-30.0,
        comp_db=-20.0,
        comp_ratio=3.0,
        comp_makeup_db=5.0,
    ),
    "Crisp and warm": _preset(
        eq_low_db=3.0, eq_mid_db=0.0, eq_high_db=5.0, deess_db=-28.0, comp_db=-20.0, comp_ratio=3.0, comp_makeup_db=5.0
    ),
    "Warm and vintage": _preset(
        hpf_hz=60.0,
        eq_low_db=5.0,
        eq_mid_db=1.0,
        eq_high_db=-4.0,
        deess_db=-22.0,
        comp_db=-24.0,
        comp_ratio=4.0,
        comp_attack_ms=20.0,
        comp_release_ms=250.0,
        comp_makeup_db=6.0,
    ),
    "Clear comms": _preset(
        hpf_hz=120.0,
        gate_db=-42.0,
        eq_low_db=-4.0,
        eq_mid_db=3.0,
        eq_high_db=4.0,
        comp_db=-24.0,
        comp_ratio=5.0,
        comp_makeup_db=7.0,
        limit_db=-2.0,
    ),
    "Raw (cleanup only)": _preset(gate_on=False, eq_on=False, deess_on=False, comp_on=False, limit_on=False),
}

# Every slider: key -> (lowest, highest, step, unit).
RANGES = {
    "input_db": (-12, 20, 0.5, "dB"),
    "level_db": (-12, 12, 0.5, "dB"),
    "eq_low_db": (-12, 12, 0.5, "dB"),
    "eq_mid_db": (-12, 12, 0.5, "dB"),
    "eq_high_db": (-12, 12, 0.5, "dB"),
    "hpf_hz": (20, 300, 5, "Hz"),
    "gate_db": (-70, -20, 1, "dB"),
    "gate_range_db": (-90, -6, 1, "dB"),
    "gate_attack_ms": (1, 100, 1, "ms"),
    "gate_hold_ms": (10, 1000, 10, "ms"),
    "gate_release_ms": (10, 1000, 10, "ms"),
    "deess_db": (-30, 0, 0.5, "dB"),
    "deess_ratio": (1, 10, 0.5, ":1"),
    "deess_hz": (3000, 10000, 100, "Hz"),
    "comp_db": (-30, 0, 0.5, "dB"),
    "comp_ratio": (1, 20, 0.5, ":1"),
    "comp_attack_ms": (2, 100, 1, "ms"),
    "comp_release_ms": (10, 800, 10, "ms"),
    "comp_makeup_db": (0, 24, 0.5, "dB"),
    "limit_db": (-20, 0, 0.5, "dB"),
}

# Settings that live in the WebRTC stage need a restart; the rest change live.
RESTART_KEYS = {"noise_suppression", "transient_suppression", "gain_control"}

EQ_BANDS = (
    ("eq_low", "bq_lowshelf", 150.0, 0.7),
    ("eq_mid", "bq_peaking", 1500.0, 0.8),
    ("eq_high", "bq_highshelf", 6000.0, 0.7),
)


def db_to_linear(db):
    return round(10 ** (db / 20), 5)


def plugin_path(stage):
    paths = (os.path.join(folder, PLUGINS[stage]) for folder in LADSPA_DIRS)
    return next((path for path in paths if os.path.exists(path)), None)


def missing_plugins():
    return [name for stage, name in PLUGINS.items() if not plugin_path(stage)]


def headset_mic_name():
    for node in _pw_nodes():
        props = node["props"]
        name = props.get("node.name", "")
        if props.get("media.class") == "Audio/Source" and name.startswith("alsa_input") and "Logitech" in name:
            return name
    return None


def mic_volume():
    """The headset microphone's own capture level, 0..1, or None when it is not there."""
    mic = headset_mic_name()
    node = _node_id(mic) if mic else None
    if node is None:
        return None
    code, out, _ = run(["wpctl", "get-volume", str(node)])
    try:
        return float(out.split()[1]) if code == 0 else None
    except (IndexError, ValueError):
        return None


def set_mic_volume(level):
    mic = headset_mic_name()
    node = _node_id(mic) if mic else None
    if node is None:
        return False
    code, _, _ = run(["wpctl", "set-volume", str(node), f"{max(0.0, min(1.0, level)):.2f}"])
    return code == 0


class Voice:
    def __init__(self):
        self.state = dict(DEFAULTS)
        try:
            with open(VOICE_STATE) as f:
                saved = json.load(f)
        except (OSError, ValueError):
            saved = {}
        # Settings saved by the earlier, simpler chain.
        if "warmth_db" in saved:
            saved.setdefault("eq_low_db", saved.pop("warmth_db"))
        if "presence_db" in saved:
            saved.setdefault("eq_high_db", saved.pop("presence_db"))
        if "high_pass" in saved:
            saved.setdefault("hpf_on", saved.pop("high_pass"))
        if saved.get("deess_db", -26.0) > -10:
            saved.pop("deess_db", None)  # was a fixed cut in dB, is now a threshold
        self.state.update({k: v for k, v in saved.items() if k in DEFAULTS})
        # The file can be old or edited by hand: a level outside its slider's range is never sent on.
        for key, (lo, hi, _step, _unit) in RANGES.items():
            value = self.state.get(key)
            ok = isinstance(value, (int, float)) and not isinstance(value, bool) and value == value
            self.state[key] = float(max(lo, min(hi, value))) if ok else DEFAULTS[key]

    def save_state(self):
        os.makedirs(CONFIG_DIR, mode=0o700, exist_ok=True)
        with open(VOICE_STATE, "w") as f:
            json.dump(self.state, f, indent=1)

    def all_presets(self):
        return {**PRESETS, **self.state.get("custom", {})}

    def _controls(self):
        """Every live control of stage 2 as 'node:Control' -> value. A stage that is off gets values
        that leave the sound alone."""
        s = self.state
        c = {
            "input:Mult": db_to_linear(s["input_db"]),
            "hpf:Freq": float(s["hpf_hz"]) if s["hpf_on"] else 5.0,
            "level:Mult": db_to_linear(s["level_db"]),
        }
        for name, _label, _freq, _q in EQ_BANDS:
            c[f"{name}:Gain"] = float(s[f"{name}_db"]) if s["eq_on"] else 0.0
        if plugin_path("gate"):
            c["gate:Threshold (dB)"] = float(s["gate_db"])
            c["gate:Range (dB)"] = float(s["gate_range_db"])
            c["gate:Attack (ms)"] = float(s["gate_attack_ms"])
            c["gate:Hold (ms)"] = float(s["gate_hold_ms"])
            c["gate:Decay (ms)"] = float(s["gate_release_ms"])
            c["gate:Output select (-1 = key listen, 0 = gate, 1 = bypass)"] = 0.0 if s["gate_on"] else 1.0
        if plugin_path("deess"):
            c["deess_key:Freq"] = float(s["deess_hz"])
            c["deess:Threshold level (dB)"] = float(s["deess_db"])
            c["deess:Ratio (1:n)"] = float(s["deess_ratio"]) if s["deess_on"] else 1.0
        if plugin_path("comp"):
            on = s["comp_on"]
            c["comp:Threshold level (dB)"] = float(s["comp_db"]) if on else 0.0
            c["comp:Ratio (1:n)"] = float(s["comp_ratio"]) if on else 1.0
            c["comp:Attack time (ms)"] = float(s["comp_attack_ms"])
            c["comp:Release time (ms)"] = float(s["comp_release_ms"])
            c["comp:Makeup gain (dB)"] = float(s["comp_makeup_db"]) if on else 0.0
        if plugin_path("limit"):
            c["limit:Limit Level [dB]"] = float(s["limit_db"]) if s["limit_on"] else 20.0
        return c

    def _graph(self):
        """Stage 2 as (node lines, link lines, first input, last output)."""
        c = self._controls()
        order, lines, links = [], [], []

        def node(name, kind, label, fixed=None, plugin=None, chain=True):
            values = {k.split(":", 1)[1]: v for k, v in c.items() if k.startswith(name + ":")}
            values.update(fixed or {})
            body = " ".join(f'"{k}" = {v}' for k, v in values.items())
            where = f' plugin = "{plugin}"' if plugin else ""
            if chain:
                order.append((name, ("Input", "Output") if plugin else ("In", "Out")))
            lines.append(f"{{ type = {kind} name = {name}{where} label = {label} control = {{ {body} }} }}")

        node("input", "builtin", "linear", {"Add": 0.0})
        node("hpf", "builtin", "bq_highpass", {"Q": 0.7})
        if plugin_path("gate"):
            node(
                "gate",
                "ladspa",
                "gate",
                {"LF key filter (Hz)": 60.0, "HF key filter (Hz)": 12000.0},
                plugin_path("gate"),
            )
        for name, label, freq, q in EQ_BANDS:
            node(name, "builtin", label, {"Freq": freq, "Q": q})
        if plugin_path("deess"):
            # The key: only what lies above the de-ess frequency decides when the voice is turned down.
            node("deess_key", "builtin", "bq_highpass", {"Q": 0.7}, chain=False)
            node(
                "deess",
                "ladspa",
                "sc2",
                {"Attack time (ms)": 2.0, "Release time (ms)": 60.0, "Knee radius (dB)": 3.0, "Makeup gain (dB)": 0.0},
                plugin_path("deess"),
            )
            links += [
                '{ output = "eq_high:Out" input = "deess_key:In" }',
                '{ output = "deess_key:Out" input = "deess:Sidechain" }',
            ]
        if plugin_path("comp"):
            node("comp", "ladspa", "sc4m", {"RMS/peak": 0.0, "Knee radius (dB)": 4.0}, plugin_path("comp"))
        if plugin_path("limit"):
            node("limit", "ladspa", "tap_limiter", {"Output Volume [dB]": 0.0}, plugin_path("limit"))
        node("level", "builtin", "linear", {"Add": 0.0})
        links += [f'{{ output = "{a}:{ap[1]}" input = "{b}:{bp[0]}" }}' for (a, ap), (b, bp) in zip(order, order[1:])]
        return lines, links, "input:In", "level:Out"

    def write_config(self, mic, path=None, test_source=None):
        """Write the PipeWire config. `test_source` (a sink whose output to listen to instead of the
        microphone) leaves stage 1 out, for checking stage 2 with test tones."""
        s = self.state
        flag = lambda key: "true" if s[key] else "false"  # noqa: E731
        nodes, links, first, last = self._graph()
        pad = "\n                    "
        stage1 = (
            ""
            if test_source
            else f"""
    {{ name = libpipewire-module-echo-cancel
        args = {{
            library.name = aec/libspa-aec-webrtc
            monitor.mode = true
            audio.channels = 1
            audio.position = [ MONO ]
            aec.args = {{
                webrtc.noise_suppression     = {flag("noise_suppression")}
                webrtc.transient_suppression = {flag("transient_suppression")}
                webrtc.gain_control          = {flag("gain_control")}
                webrtc.high_pass_filter      = false
                webrtc.voice_detection       = false
            }}
            capture.props = {{
                node.name     = "gtune_voice_mic"
                target.object = "{conf_text(mic)}"
                node.passive  = true
            }}
            source.props = {{
                node.name        = "{CLEAN_SOURCE}"
                node.description = "GTune voice (cleanup stage)"
                priority.session = 0
            }}
        }}
    }}"""
        )
        capture = (
            f'target.object = "{conf_text(test_source)}"\n                stream.capture.sink = true'
            if test_source
            else f'target.object = "{CLEAN_SOURCE}"'
        )
        conf = f"""# Generated by GTune. Edits are overwritten.
context.properties = {{ log.level = 0 }}
context.spa-libs = {{
    audio.convert.* = audioconvert/libspa-audioconvert
    support.*       = support/libspa-support
}}
context.modules = [
    {{ name = libpipewire-module-rt args = {{ }} flags = [ ifexists nofail ] }}
    {{ name = libpipewire-module-protocol-native }}
    {{ name = libpipewire-module-client-node }}
    {{ name = libpipewire-module-adapter }}{stage1}
    {{ name = libpipewire-module-filter-chain
        args = {{
            node.description = "{conf_text(device_label())} Mic (GTune voice)"
            media.name       = "GTune voice"
            filter.graph = {{
                nodes = [
                    {pad.join(nodes)}
                ]
                links = [
                    {pad.join(links)}
                ]
                inputs  = [ "{first}" ]
                outputs = [ "{last}" ]
            }}
            audio.channels = 1
            audio.position = [ MONO ]
            capture.props = {{
                node.name     = "{VOICE_INPUT}"
                {capture}
                node.passive  = true
            }}
            playback.props = {{
                node.name   = "{VOICE_SOURCE}"
                media.class = Audio/Source
            }}
        }}
    }}
]
"""
        os.makedirs(CONFIG_DIR, mode=0o700, exist_ok=True)
        with open(path or VOICE_CONF, "w") as f:
            f.write(conf)

    def write_unit(self):
        os.makedirs(os.path.dirname(UNIT_PATH), exist_ok=True)
        pipewire = shutil.which("pipewire") or "/usr/bin/pipewire"
        with open(UNIT_PATH, "w") as f:
            f.write(f"""[Unit]
Description=GTune microphone voice chain (PipeWire)
After=pipewire.service wireplumber.service
Requires=pipewire.service

[Service]
ExecStart={pipewire} -c {unit_arg(VOICE_CONF)}
Restart=on-failure

[Install]
WantedBy=default.target
""")
        run(["systemctl", "--user", "daemon-reload"])

    def running(self):
        return _node_id(VOICE_SOURCE) is not None

    def enable(self, mic=None):
        mic = mic or headset_mic_name()
        if not mic:
            return False, "Headset microphone not found. Is the receiver plugged in?"
        self.write_config(mic)
        self.write_unit()
        run(["systemctl", "--user", "enable", VOICE_UNIT])
        run(["systemctl", "--user", "restart", VOICE_UNIT])
        node = None
        for _ in range(40):
            node = _node_id(VOICE_SOURCE)
            if node:
                break
            time.sleep(0.1)
        if node is None:
            return False, "Voice source did not appear; see: journalctl --user -u " + VOICE_UNIT
        run(["wpctl", "set-default", str(node)])
        self.state["enabled"] = True
        self.save_state()
        return True, ""

    def disable(self):
        run(["systemctl", "--user", "disable", "--now", VOICE_UNIT])
        mic = headset_mic_name()
        node = _node_id(mic) if mic else None
        if node:
            run(["wpctl", "set-default", str(node)])
        self.state["enabled"] = False
        self.save_state()
        return True, ""

    def push(self):
        """Send every stage 2 control to the running chain."""
        node = _node_id(VOICE_INPUT)
        if node is None:
            return False, "voice chain not found"
        params = " ".join(f'"{k}" {v}' for k, v in self._controls().items())
        code, _, err = run(["pw-cli", "set-param", str(node), "Props", "{ params = [ " + params + " ] }"])
        return code == 0, err

    def update(self, **changes):
        """Persist changes; apply live, or restart the chain when a WebRTC switch changed."""
        self.state.update(changes)
        self.save_state()
        if not self.running():
            return True, ""
        if RESTART_KEYS & set(changes):
            return self.enable()
        return self.push()
