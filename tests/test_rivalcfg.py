"""Against the real rivalcfg, when it is installed: every mouse profile it ships, on a pretend USB
device, so nothing is written to hardware."""

import os
import unittest

from gtune import steelseries

try:
    from rivalcfg import devices, mouse, mouse_settings
except ImportError:
    devices = None


class Wire:
    def write(self, data):
        return len(data)

    send_feature_report = write

    def read(self, length, timeout_ms=0):
        return [0] * length

    def close(self):
        pass


def controls(vid, pid, profile):
    def opened():
        settings = mouse_settings.FakeMouseSettings(vid, pid, profile)
        return mouse.Mouse(Wire(), profile, settings, command_delay=0.001)

    return steelseries.Mouse(vid, pid, {}, open_mouse=opened).settings()


def samples(setting):
    """Values the control can send."""
    if setting.kind == "choice":
        return [value for value, _text in setting.choices]
    if setting.kind == "range":
        return [setting.lo, setting.hi, setting.lo + setting.step]
    if setting.kind == "dpis":
        return [[setting.lo], [setting.hi] * setting.count]
    return ["#00ff80", "red", *(["off"] if setting.off else [])]


@unittest.skipIf(devices is None, "rivalcfg is not installed")
class EveryRivalcfgMouse(unittest.TestCase):
    def setUp(self):
        os.environ["RIVALCFG_DEBUG_NO_COMMAND_DELAY"] = "1"

    def test_controls_are_sane_and_every_value_is_accepted(self):
        for (vid, pid), profile in devices.PROFILES.items():
            for setting in controls(vid, pid, profile):
                with self.subTest(mouse=profile["name"], control=setting.key):
                    default = setting.read(None)
                    if setting.kind == "choice" and default is not None:
                        self.assertIn(default, [value for value, _text in setting.choices])
                    elif setting.kind == "range":
                        self.assertGreater(setting.step, 0)
                        self.assertTrue(setting.lo <= default <= setting.hi, (setting.lo, default, setting.hi))
                    elif setting.kind == "dpis":
                        self.assertTrue(default and len(default) <= setting.count, default)
                        self.assertTrue(all(setting.lo <= v <= setting.hi for v in default), default)
                    for value in samples(setting):
                        setting.write(None, value)

    def test_no_setting_is_silently_left_out(self):
        for (vid, pid), profile in devices.PROFILES.items():
            shown = {s.key for s in controls(vid, pid, profile)}
            for name, info in profile["settings"].items():
                with self.subTest(mouse=profile["name"], setting=name):
                    self.assertTrue(any(key == f"ss_{name}" or key.startswith(f"ss_{name}_") for key in shown))


if __name__ == "__main__":
    unittest.main()
