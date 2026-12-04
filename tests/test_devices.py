"""Discovery and the feature-built settings, against simulated devices (see fakes.py for what that
does and does not prove)."""

import os
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import fakes  # noqa: E402
from gtune import devices as D  # noqa: E402
from gtune import features as F  # noqa: E402


def settings(device):
    dev = device.open()
    return dev, {s.key: s for s in F.build(device, dev)}


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.scan = fakes.desk()
        self.by_name = {d.title: d for d in self.scan.devices}

    def test_finds_devices_behind_receivers_and_on_their_own(self):
        self.assertEqual(sorted(self.by_name), ["G213 Prodigy", "MX Keys S", "MX Master 3S", "PRO Wireless",
                                                "Wireless Mouse M185"])
        self.assertEqual((self.by_name["MX Master 3S"].index, self.by_name["MX Keys S"].index), (1, 2))
        self.assertEqual(self.by_name["G213 Prodigy"].index, D.DIRECT)
        self.assertTrue(self.by_name["MX Keys S"].via_receiver)

    def test_kind_and_role(self):
        kinds = {name: (d.kind, d.role) for name, d in self.by_name.items()}
        self.assertEqual(kinds["MX Master 3S"], ("mouse", "generic"))
        self.assertEqual(kinds["MX Keys S"], ("keyboard", "generic"))
        self.assertEqual(kinds["PRO Wireless"], ("mouse", "mouse"))         # onboard profiles: the full mouse page

    def test_ident_is_stable_and_tells_slots_apart(self):
        idents = [d.ident for d in self.scan.devices]
        self.assertEqual(len(set(idents)), len(idents))
        self.assertEqual(self.by_name["MX Master 3S"].ident, "c52b-mx-master-3s-1")

    def test_node_that_may_not_be_opened_is_reported(self):
        def opener(devnode, index, timeout=1.0):
            raise PermissionError(devnode)
        scan = D.discover([("/dev/hidrawX", 0x046D, 0xC08B, "Logitech G502 HERO Gaming Mouse")], opener)
        self.assertEqual((scan.devices, scan.denied), ([], ["Logitech G502 HERO Gaming Mouse"]))

    def test_short_names(self):
        self.assertEqual(D.short_name("Logitech G502 HERO Gaming Mouse"), "G502 HERO")
        self.assertEqual(D.short_name("Logitech PRO X Wireless Gaming Headset"), "PRO X Wireless")
        self.assertEqual(D.short_name("MX Master 3S"), "MX Master 3S")


class SettingTests(unittest.TestCase):
    def setUp(self):
        self.devices = {d.title: d for d in fakes.desk().devices}

    def test_mouse_without_profiles_gets_what_it_reports(self):
        dev, s = settings(self.devices["MX Master 3S"])
        self.assertEqual(list(s)[:1], ["dpi"])
        self.assertTrue({"dpi", "wheel_mode", "smartshift", "wheel_invert", "wheel_hires", "thumb_invert"} <= set(s))
        self.assertEqual((s["dpi"].lo, s["dpi"].hi, s["dpi"].step, s["dpi"].read(dev)), (200, 8000, 50, 1000))
        s["dpi"].write(dev, 1600)
        self.assertEqual(dev.log[-1], (0x2201, 3, b"\x00\x06\x40"))
        self.assertEqual(s["dpi"].read(dev), 1600)

    def test_smartshift(self):
        dev, s = settings(self.devices["MX Master 3S"])
        s["wheel_mode"].write(dev, 1)
        self.assertEqual((dev.log[-1], s["wheel_mode"].read(dev)), ((0x2111, 2, b"\x01"), 1))
        s["smartshift"].write(dev, 50)                          # 50 means "never let go"
        self.assertEqual(dev.log[-1], (0x2111, 2, b"\x00\xff"))
        s["smartshift"].write(dev, 12)
        self.assertEqual(s["smartshift"].read(dev), 12)

    def test_wheel_switches_keep_the_other_bits(self):
        dev, s = settings(self.devices["MX Master 3S"])
        self.assertEqual((s["wheel_hires"].read(dev), s["wheel_invert"].read(dev)), (True, False))
        s["wheel_invert"].write(dev, True)
        self.assertEqual(dev.log[-1], (0x2121, 2, b"\x06"))     # resolution bit still set
        s["thumb_invert"].write(dev, True)
        self.assertEqual(dev.log[-1], (0x2150, 2, b"\x00\x01"))

    def test_button_remap_offers_only_allowed_targets(self):
        dev, s = settings(self.devices["MX Master 3S"])
        back = s["control_0053"]
        self.assertEqual(back.label, "Back")
        targets = [v for v, _t in back.choices]
        self.assertEqual(targets, [0x53, 0x52, 0x56, 0xC3, 0xC4])       # itself, then groups 2 and 3
        self.assertNotIn("control_0050", s)                              # left click is not reprogrammable
        back.write(dev, 0x52)
        self.assertEqual(dev.log[-1], (0x1B04, 3, struct.pack(">HBH", 0x53, 0, 0x52)))
        self.assertEqual(back.read(dev), 0x52)
        back.write(dev, 0x53)
        self.assertEqual(back.read(dev), 0x53)

    def test_keyboard_backlight_and_fn(self):
        dev, s = settings(self.devices["MX Keys S"])
        self.assertEqual(set(s), {"fn_swap", "backlight", "backlight_mode", "backlight_level"})
        self.assertEqual((s["fn_swap"].read(dev), s["backlight_level"].hi), (True, 7))
        s["fn_swap"].write(dev, False)
        self.assertEqual(dev.log[-1], (0x40A3, 1, b"\xff\x00"))
        s["backlight_level"].write(dev, 6)                      # switches to manual so the level holds
        self.assertEqual((s["backlight_mode"].read(dev), s["backlight_level"].read(dev)), (3, 6))
        s["backlight"].write(dev, False)
        self.assertFalse(s["backlight"].read(dev))

    def test_lighting_zone(self):
        dev, s = settings(self.devices["G213 Prodigy"])
        zone = s["led0"]
        self.assertEqual((zone.label, zone.kind, [v for v, _t in zone.choices]), ("Main lighting", "light", [0, 1, 3, 10]))
        zone.write(dev, {"effect": 1, "color": "#ff8000"})
        self.assertEqual(dev.log[-1], (0x8070, 3, bytes([0, 1, 0xFF, 0x80, 0x00]) + bytes(7)))
        zone.write(dev, {"effect": 10, "color": "#00b8fc"})    # breathe is the device's fourth effect
        self.assertEqual(dev.log[-1][2][:5], bytes([0, 3, 0x00, 0xB8, 0xFC]))

    def test_device_with_nothing_to_set(self):
        device = self.devices["Wireless Mouse M185"]
        dev, s = settings(device)
        self.assertEqual(s, {})
        self.assertEqual(F.battery(device, dev), {"level": 45, "charging": False, "full": False, "mv": None})

    def test_batteries(self):
        d = self.devices
        self.assertEqual(F.battery(d["MX Master 3S"], d["MX Master 3S"].open())["level"], 62)
        keys = F.battery(d["MX Keys S"], d["MX Keys S"].open())
        self.assertEqual((keys["level"], keys["charging"]), (88, True))
        pro = F.battery(d["PRO Wireless"], d["PRO Wireless"].open())
        self.assertEqual((pro["mv"], pro["level"], pro["charging"]), (3920, 70, False))
        self.assertEqual((F.level_from_mv(4200), F.level_from_mv(3400), F.level_from_mv(3811)), (100, 0, 50))

    def test_a_feature_that_misbehaves_is_left_out(self):
        device = self.devices["MX Master 3S"]
        dev = device.open()
        dev.handlers[0x2121] = lambda fn, p: (_ for _ in ()).throw(F.HidppError("busy"))
        keys = {s.key for s in F.build(device, dev)}
        self.assertNotIn("wheel_invert", keys)
        self.assertIn("dpi", keys)

    def test_choices_are_remembered_and_sent_again(self):
        device = self.devices["MX Master 3S"]
        with tempfile.TemporaryDirectory() as tmp:
            F.STORE = os.path.join(tmp, "devices.json")
            F.remember(device.ident, "dpi", 2400)
            F.remember(device.ident, "wheel_invert", True)
            F.remember("someone-else", "dpi", 400)
            fresh = fakes.desk()                                # the device after a power cycle
            again = next(d for d in fresh.devices if d.ident == device.ident)
            dev = again.open()
            self.assertEqual(F.apply_saved(again, dev), 2)
            s = {x.key: x for x in F.build(again, dev)}
            self.assertEqual((s["dpi"].read(dev), s["wheel_invert"].read(dev)), (2400, True))


if __name__ == "__main__":
    unittest.main()
