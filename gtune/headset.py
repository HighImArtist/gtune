"""Headset control: HeadsetControl for hardware settings, a PipeWire filter-chain for EQ."""

import json
import math
import os
import re
import shutil
import subprocess
import time

CONFIG_DIR = os.path.expanduser("~/.config/gtune")
EQ_CONF = os.path.join(CONFIG_DIR, "eq.conf")
EQ_STATE = os.path.join(CONFIG_DIR, "eq.json")
EQ_UNIT = "gtune-eq.service"
EQ_SINK = "gtune_eq_sink"
UNIT_PATH = os.path.expanduser(f"~/.config/systemd/user/{EQ_UNIT}")
PACKAGED_CONTROL = "/usr/lib/gtune/headsetcontrol"  # the packages bring their own copy

BANDS = [32, 64, 125, 250, 500, 1000, 2000, 4000, 8000, 16000]
GAIN_RANGE = 12.0

PRESETS = {
    "Flat": [0] * 10,
    "Bass boost": [6, 5, 4, 2, 0, 0, 0, 0, 0, 0],
    "FPS footsteps": [-4, -4, -3, -1, 0, 2, 4, 5, 3, 0],
    "Music": [3, 3, 2, 0, -1, 0, 1, 2, 3, 3],
    "Movie": [4, 3, 1, 0, 0, 1, 2, 2, 1, 0],
    "Voice clarity": [-3, -2, -1, 0, 1, 3, 4, 3, 1, 0],
}


def conf_text(value):
    """`value` as it may stand between double quotes in a generated PipeWire config. Device and node
    names come from the hardware; escaping them keeps a name from ending the string and adding keys."""
    return json.dumps(str(value), ensure_ascii=False)[1:-1]


def unit_arg(path):
    """A path as one argument of a systemd ExecStart line (spaces, quotes, % and $ taken literally)."""
    return '"' + path.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%").replace("$", "$$") + '"'


def clean_gains(gains):
    """Saved EQ gains with every value inside the range the sliders allow."""
    if not isinstance(gains, list):
        return [0] * len(BANDS)
    ok = lambda g: isinstance(g, (int, float)) and not isinstance(g, bool) and g == g  # noqa: E731
    return [max(-GAIN_RANGE, min(GAIN_RANGE, g)) if ok(g) else 0 for g in gains]


def run(cmd, timeout=5):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout, p.stderr
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, "", str(e)


class HeadsetControl:
    """Thin wrapper around the headsetcontrol CLI (JSON output)."""

    def __init__(self):
        self.binary = shutil.which(PACKAGED_CONTROL) or shutil.which("headsetcontrol")

    @property
    def available(self):
        return self.binary is not None

    def status(self):
        """Return the first detected device dict or None."""
        if not self.available:
            return None
        code, out, _ = run([self.binary, "-o", "JSON"])
        try:
            data = json.loads(out)
        except ValueError:
            return None
        devices = data.get("devices") or []
        return devices[0] if devices else None

    def _set(self, flag, value):
        if not self.available:
            return False, "headsetcontrol is not installed"
        code, out, err = run([self.binary, flag, str(value)])
        return code == 0, (err or out).strip()

    def send(self, flag, value):
        return self._set(flag, value)

    def set_sidetone(self, level):
        return self._set("-s", int(level))

    def set_inactive_time(self, minutes):
        return self._set("-i", int(minutes))


class HeadsetDevice:
    """Direct HID++ access to the headset through its receiver, for what HeadsetControl does not offer:
    the equalizer built into the headset (feature 0x8310) and the firmware version."""

    FEATURE_EQ = 0x8310

    def __init__(self):
        self.devnode = None
        self.bands = []  # centre frequencies in Hz
        self.range = 12  # +- dB
        self._probe()

    def _open(self):
        from .hidpp import Hidpp20

        return Hidpp20(self.devnode, timeout=0.5)

    def _probe(self):
        from .hidpp import HidppError, find_hidpp_devices

        for devnode, _vid, _pid, name in find_hidpp_devices():
            if "headset" not in name.lower():
                continue
            self.devnode = devnode
            try:
                with self._open() as dev:
                    info = dev.call(self.FEATURE_EQ, 0)
                    count, self.range = info[0], info[1] or 12
                    bands = []
                    while len(bands) < count:
                        page = dev.call(self.FEATURE_EQ, 1, bytes([len(bands)]))
                        got = [int.from_bytes(page[1 + 2 * i : 3 + 2 * i], "big") for i in range(7)]
                        bands += [f for f in got if f][: count - len(bands)]
                        if not any(got):
                            break
                    self.bands = bands
            except (HidppError, OSError):
                self.bands = []
            return

    @property
    def has_eq(self):
        return bool(self.bands)

    def read_eq(self):
        """Gains in dB per band as the headset holds them, or None if it does not answer."""
        from .hidpp import HidppError

        try:
            with self._open() as dev:
                reply = bytes(dev.call(self.FEATURE_EQ, 2, b"\x00"))
            return [b - 256 if b > 127 else b for b in reply[: len(self.bands)]]
        except (HidppError, OSError, TypeError):
            return None

    def write_eq(self, gains):
        """Set every band (whole dB). The headset keeps the curve itself, for every app and device."""
        from .hidpp import HidppError

        values = [max(-self.range, min(self.range, int(round(g)))) for g in gains][: len(self.bands)]
        try:
            with self._open() as dev:
                dev.call(self.FEATURE_EQ, 3, b"\x02" + bytes(v & 0xFF for v in values))
            return True
        except (HidppError, OSError, TypeError, ValueError):
            return False

    def firmware(self):
        """Firmware version as text, or None."""
        return firmware_text(self.devnode)


def firmware_text(devnode):
    """Main firmware version of a HID++ device (feature 0x0003) the way G HUB writes it, e.g. '127.3.10'."""
    from .hidpp import FEATURE_FW_INFO, Hidpp20, HidppError

    if not devnode:
        return None
    try:
        with Hidpp20(devnode, timeout=0.5) as dev:
            e = bytes(dev.call(FEATURE_FW_INFO, 1, b"\x00"))
        prefix = e[1:4].decode("ascii", "replace").strip()
        digits = "".join(ch for ch in prefix if ch.isdigit())
        return f"{digits}{e[4]:x}.{e[5]:x}.{int.from_bytes(e[6:8], 'big'):x}"
    except (HidppError, OSError):
        return None


def device_label(status=None):
    """Short name of the connected headset ("PRO X Wireless"), from the system's device list or from
    what HeadsetControl said, without talking to the device."""
    from .devices import short_name
    from .hidpp import find_hidpp_devices

    for _node, _vid, _pid, name in find_hidpp_devices():
        if "headset" in name.lower():
            return short_name(name)
    return short_name(status["product"]) if status and status.get("product") else "Headset"


HEADSET_WORDS = re.compile(r"headset|headphone|arctis|kraken|blackshark|barracuda|virtuoso|cloud|void|hs\d\d", re.I)


def headset_node(media_class, nodes=None):
    """PipeWire node name of the headset's output ("Audio/Sink") or microphone ("Audio/Source"):
    a Logitech one first, else any USB audio device that calls itself a headset."""
    prefix = "alsa_output" if media_class == "Audio/Sink" else "alsa_input"
    found = [
        (props.get("node.name", ""), props.get("node.description", ""))
        for props in (node["props"] for node in (_pw_nodes() if nodes is None else nodes))
        if props.get("media.class") == media_class and props.get("node.name", "").startswith(prefix)
    ]
    for name, _description in found:
        if "Logitech" in name:
            return name
    for name, description in found:
        if ".usb-" in name and HEADSET_WORDS.search(f"{name} {description}"):
            return name
    return None


def headset_sink_name():
    return headset_node("Audio/Sink")


def _pw_nodes():
    code, out, _ = run(["pw-dump"], timeout=5)
    try:
        objs = json.loads(out)
    except ValueError:
        return []
    nodes = []
    for o in objs:
        if o.get("type") == "PipeWire:Interface:Node":
            nodes.append({"id": o["id"], "props": o.get("info", {}).get("props", {})})
    return nodes


def _node_id(name):
    for node in _pw_nodes():
        if node["props"].get("node.name") == name:
            return node["id"]
    return None


def preamp_linear(gains):
    peak = max([0.0] + [float(g) for g in gains])
    return round(10 ** (-peak / 20), 4)


class Equalizer:
    """10-band EQ as a PipeWire virtual sink that feeds the headset."""

    def __init__(self):
        # mode: "headset" (the curve lives in the headset) or "pc" (PipeWire filter in front of it)
        self.state = {
            "enabled": False,
            "preset": "Flat",
            "gains": [0] * 10,
            "custom": {},
            "mode": None,
            "hw_enabled": False,
        }
        try:
            with open(EQ_STATE) as f:
                saved = json.load(f)
            if isinstance(saved, dict):
                self.state.update(saved)
        except (OSError, ValueError):
            pass
        self.state["gains"] = clean_gains(self.state.get("gains"))

    def save_state(self):
        os.makedirs(CONFIG_DIR, mode=0o700, exist_ok=True)
        with open(EQ_STATE, "w") as f:
            json.dump(self.state, f, indent=1)

    def write_config(self, target):
        gains = self.state["gains"]
        nodes = [f'{{ type = builtin name = preamp label = mixer control = {{ "Gain 1" = {preamp_linear(gains)} }} }}']
        for i, freq in enumerate(BANDS):
            label = "bq_lowshelf" if i == 0 else "bq_highshelf" if i == len(BANDS) - 1 else "bq_peaking"
            q = 0.7 if label != "bq_peaking" else 1.41
            nodes.append(
                f"{{ type = builtin name = eq_band_{i + 1} label = {label} "
                f'control = {{ "Freq" = {float(freq)} "Q" = {q} "Gain" = {float(gains[i])} }} }}'
            )
        links = ['{ output = "preamp:Out" input = "eq_band_1:In" }']
        links += [f'{{ output = "eq_band_{i}:Out" input = "eq_band_{i + 1}:In" }}' for i in range(1, len(BANDS))]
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
    {{ name = libpipewire-module-adapter }}
    {{ name = libpipewire-module-filter-chain
        args = {{
            node.description = "{conf_text(device_label())} (GTune EQ)"
            media.name       = "GTune EQ"
            filter.graph = {{
                nodes = [
                    {chr(10).join("                    " + n for n in nodes).lstrip()}
                ]
                links = [
                    {chr(10).join("                    " + l for l in links).lstrip()}
                ]
                inputs  = [ "preamp:In 1" ]
                outputs = [ "eq_band_{len(BANDS)}:Out" ]
            }}
            audio.channels = 2
            audio.position = [ FL FR ]
            capture.props = {{
                node.name   = "{EQ_SINK}"
                media.class = Audio/Sink
            }}
            playback.props = {{
                node.name    = "gtune_eq_output"
                node.passive = true
                target.object = "{conf_text(target)}"
                stream.dont-remix = true
            }}
        }}
    }}
]
"""
        os.makedirs(CONFIG_DIR, mode=0o700, exist_ok=True)
        with open(EQ_CONF, "w") as f:
            f.write(conf)

    def write_unit(self):
        os.makedirs(os.path.dirname(UNIT_PATH), exist_ok=True)
        pipewire = shutil.which("pipewire") or "/usr/bin/pipewire"
        unit = f"""[Unit]
Description=GTune headset equalizer (PipeWire filter-chain)
After=pipewire.service wireplumber.service
Requires=pipewire.service

[Service]
ExecStart={pipewire} -c {unit_arg(EQ_CONF)}
Restart=on-failure

[Install]
WantedBy=default.target
"""
        with open(UNIT_PATH, "w") as f:
            f.write(unit)
        run(["systemctl", "--user", "daemon-reload"])

    def running(self):
        return _node_id(EQ_SINK) is not None

    def enable(self, target):
        """Start the EQ sink and make it the default output."""
        self.write_config(target)
        self.write_unit()
        run(["systemctl", "--user", "enable", EQ_UNIT])
        run(["systemctl", "--user", "restart", EQ_UNIT])
        node = None
        for _ in range(30):
            node = _node_id(EQ_SINK)
            if node:
                break
            time.sleep(0.1)
        if node is None:
            return False, "EQ sink did not appear; see: journalctl --user -u " + EQ_UNIT
        run(["wpctl", "set-default", str(node)])
        self.state["enabled"] = True
        self.save_state()
        return True, ""

    def disable(self, target):
        run(["systemctl", "--user", "disable", "--now", EQ_UNIT])
        node = _node_id(target) if target else None
        if node:
            run(["wpctl", "set-default", str(node)])
        self.state["enabled"] = False
        self.save_state()
        return True, ""

    def set_gains(self, gains, target=None):
        """Apply gains live when the sink runs; always persist them."""
        self.state["gains"] = [max(-GAIN_RANGE, min(GAIN_RANGE, float(g))) for g in gains]
        self.save_state()
        if target:
            self.write_config(target)
        node = _node_id(EQ_SINK)
        if node is None:
            return False
        params = [f'"preamp:Gain 1" {preamp_linear(self.state["gains"])}']
        params += [f'"eq_band_{i + 1}:Gain" {g}' for i, g in enumerate(self.state["gains"])]
        code, _, _ = run(["pw-cli", "set-param", str(node), "Props", "{ params = [ " + " ".join(params) + " ] }"])
        return code == 0

    def band_response_db(self, freq):
        """Approximate total response in dB at a frequency, for the curve display."""
        total = 0.0
        for i, (f0, g) in enumerate(zip(BANDS, self.state["gains"])):
            x = math.log2(freq / f0)
            if i == 0:
                total += g / (1 + math.exp(6 * x))
            elif i == len(BANDS) - 1:
                total += g / (1 + math.exp(-6 * x))
            else:
                total += g * math.exp(-((x * 1.4) ** 2))
        return total
