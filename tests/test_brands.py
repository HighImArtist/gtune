import unittest

from gtune import brands, headset, ratbag, razer, steelseries
from gtune import battery as B

WOOTING = """I: Bus=0003 Vendor=31e3 Product=1322 Version=0111
N: Name="Wooting Wooting 60HE+"
S: Sysfs=/devices/usb1/1-3/1-3:1.1/input/input29
H: Handlers=sysrq kbd event5 leds
B: KEY=1000000000007 ff9f207ac14057ff febeffdfffefffff fffffffffffffffe

I: Bus=0003 Vendor=31e3 Product=1322 Version=0111
N: Name="Wooting Wooting 60HE+ Mouse"
S: Sysfs=/devices/usb1/1-3/1-3:1.3/input/input32
H: Handlers=mouse0 event10
B: KEY=1f0000 0 0 0 0
B: REL=1943
"""
RIVAL = """I: Bus=0003 Vendor=1038 Product=1824 Version=0111
N: Name="SteelSeries Rival 3"
S: Sysfs=/devices/usb1/1-4/1-4:1.0/input/input8
H: Handlers=mouse1 event3
B: KEY=1f0000 0 0 0 0
B: REL=903

I: Bus=0003 Vendor=046d Product=c08b Version=0111
N: Name="Logitech G502 HERO Gaming Mouse"
H: Handlers=mouse2 event4
B: REL=1943

I: Bus=0003 Vendor=2b7e Product=0001 Version=0111
N: Name="USB Camera"
H: Handlers=kbd event12
B: KEY=100000 0 0 0

I: Bus=0003 Vendor=1234 Product=0001 Version=0111
N: Name="ydotool virtual mouse"
S: Sysfs=/devices/virtual/input/input40
H: Handlers=mouse3 event13
B: REL=3
"""


class Detection(unittest.TestCase):
    def test_keyboard_with_mouse_keys_is_one_keyboard(self):
        boot = {"/devices/usb1/1-3/1-3:1.1/input/input29": (1, 1)}
        self.assertEqual(brands.read_inputs(WOOTING, boot.get), [(0x31E3, 0x1322, "Wooting 60HE+", "keyboard")])

    def test_logitech_webcam_and_virtual_inputs_are_left_out(self):
        self.assertEqual(brands.read_inputs(RIVAL, lambda _p: None), [(0x1038, 0x1824, "SteelSeries Rival 3", "mouse")])


class Ratbag(unittest.TestCase):
    def test_mappings_round_trip(self):
        for value, args in (
            ([ratbag.NONE, 0], [0, "u", 0]),
            ([ratbag.BUTTON, 4], [1, "u", 4]),
            ([ratbag.KEY, 30], [3, "u", 30]),
            ([ratbag.MACRO, [[1, 29], [1, 46], [2, 46], [2, 29]]], [4, "a(uu)", 4, 1, 29, 1, 46, 2, 46, 2, 29]),
        ):
            self.assertEqual(ratbag.mapping_args(ratbag.binding_text(value)), args)


class Razer(unittest.TestCase):
    def test_only_the_controls_the_daemon_has(self):
        device = razer.Device("/org/razer/device/X")
        device._methods = lambda: {("razer.device.dpi", "setDPI"), ("razer.device.lighting.logo", "setLogoStatic")}
        self.assertEqual([s.key for s in device.settings()], ["razer_dpi", "razer_logo"])


class FakeSteelSeries:
    mouse_profile = {
        "settings": {
            "sensitivity": {"label": "DPI", "value_type": "multidpi_range", "input_range": [200, 8500, 100],
                            "max_preset_count": 2, "default": "800, 1600"},
            "buttons_mapping": {"value_type": "buttons", "button_disable": 0, "buttons": {"Button1": {"default": "button1"},
                                                                    "Button6": {"default": "dpi"}}},
        }
    }  # fmt: skip

    def __init__(self):
        self.sent = []

    def set_sensitivity(self, value):
        self.sent.append(value)

    def set_buttons_mapping(self, value):
        self.sent.append(value)

    def save(self):
        pass

    def close(self):
        pass


class SteelSeries(unittest.TestCase):
    def test_values_are_sent_in_rivalcfg_form(self):
        fake = FakeSteelSeries()
        mouse = steelseries.Mouse(0x1038, 0x1824, {}, open_mouse=lambda: fake)
        settings = {s.key: s for s in mouse.settings()}
        settings["ss_sensitivity"].write(None, [400, 800])
        settings["ss_buttons_mapping_Button6"].write(None, "disabled")
        buttons = {"button1": "button1", "button6": "disabled", "layout": "qwerty"}
        self.assertEqual(fake.sent, ["400, 800", {"buttons": buttons}])
        self.assertFalse(settings["ss_sensitivity"].reapply)


class OtherHeadsets(unittest.TestCase):
    def test_other_brands_show_their_own_figure(self):
        entry = {"id_vendor": "0x1038", "battery": {"status": "BATTERY_CHARGING", "level": 40}}
        info = B.from_status(entry)
        self.assertEqual((info["level"], info["rate"], info["estimated"]), (40, None, False))

    def test_headset_is_found_by_name_when_it_is_not_logitech(self):
        def node(name, kind="Audio/Sink"):
            return {"props": {"media.class": kind, "node.name": name}}

        nodes = [node("alsa_output.pci-0000.analog"), node("alsa_output.usb-SteelSeries_Arctis_7-00.stereo")]
        self.assertEqual(headset.headset_node("Audio/Sink", nodes), nodes[1]["props"]["node.name"])
        self.assertIsNone(headset.headset_node("Audio/Source", nodes))


if __name__ == "__main__":
    unittest.main()
