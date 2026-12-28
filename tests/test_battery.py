"""Charge-count tests with synthetic histories."""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from gtune import battery as B  # noqa: E402

T0 = 1_000_000.0


def sample(minute, level, charging, mv=None):
    return {"t": T0 + minute * 60, "level": level, "charging": charging, "mv": mv}


def model(rate=1.0, sessions=0, full_raw=100.0, drain=None):
    return {"rate": rate, "sessions": sessions, "learned_until": 0.0, "full_raw": full_raw, "drain": drain}


class ReadingTests(unittest.TestCase):
    def test_on_battery_is_the_headset_reading(self):
        info = B.reading(42, False, 3800, now=T0, samples=[sample(0, 42, False, 3800)], model=model())
        self.assertEqual((info["level"], info["estimated"], info["source"]), (42, False, "battery"))

    def test_plugging_in_does_not_jump(self):
        # 10% on battery, then the cable goes in and the headset claims 77%.
        s = [sample(0, 10, False, 3695), sample(1, 77, True, 4007)]
        info = B.reading(77, True, 4007, now=T0 + 60, samples=s, model=model())
        self.assertEqual((info["level"], info["raw"], info["source"]), (10, 77, "counted"))
        self.assertTrue(info["estimated"])

    def test_counts_up_with_time(self):
        s = [sample(0, 10, False, 3695), sample(1, 77, True, 4007), sample(21, 90, True, 4090)]
        info = B.reading(90, True, 4090, now=T0 + 21 * 60, samples=s, model=model(rate=1.0))
        self.assertEqual(info["level"], 30)  # 20 minutes at 1 %/min
        self.assertEqual(info["minutes"], round(B._minutes_left(30, 1.0)))

    def test_tapers_above_80(self):
        self.assertAlmostEqual(B._advance(70, 10, 1.0), 80)
        self.assertLess(B._advance(80, 10, 1.0), 88)
        self.assertGreater(B._minutes_left(80, 1.0), 20 * 1.5)

    def test_not_full_before_the_voltage_plateau(self):
        s = [sample(0, 90, False, 4000), sample(1, 99, True, 4150), sample(200, 100, True, 4150)]
        info = B.reading(100, True, 4150, now=T0 + 200 * 60, samples=s, model=model())
        self.assertFalse(info["full"])
        self.assertLessEqual(info["level"], 99)

    def test_full_after_enough_time_on_the_plateau(self):
        s = [sample(0, 60, False, 3850), sample(1, 100, True, 4180), sample(180, 100, True, 4236)]
        info = B.reading(100, True, 4236, now=T0 + 180 * 60, samples=s, model=model())
        self.assertTrue(info["full"])
        self.assertEqual((info["level"], info["minutes"]), (100, 0))
        self.assertEqual(B.describe(info), "Fully charged")

    def test_without_a_starting_level_the_voltage_decides(self):
        low = B.reading(80, True, 4044, now=T0, samples=[], model=model())
        self.assertEqual(low["source"], "voltage")
        self.assertLess(low["level"], 25)
        full = B.reading(100, True, 4236, now=T0, samples=[], model=model())
        self.assertTrue(full["full"])

    def test_old_battery_reading_is_not_a_starting_level(self):
        s = [sample(0, 10, False, 3695), sample(60, 77, True, 4007)]
        info = B.reading(77, True, 4007, now=T0 + 3600, samples=s, model=model())
        self.assertEqual(info["source"], "voltage")

    def test_just_unplugged_carries_the_count_on(self):
        # Counted 30% on the cable; the headset then claims 45% while its voltage settles.
        s = [
            sample(0, 10, False, 3695),
            sample(1, 77, True, 4007),
            sample(21, 90, True, 4090),
            sample(22, 45, False, 3830),
        ]
        info = B.reading(45, False, 3830, now=T0 + 22 * 60, samples=s, model=model(rate=1.0))
        self.assertEqual((info["level"], info["estimated"]), (30, True))
        # Half an hour on, the battery reading is trusted again.
        later = s + [sample(55, 31, False, 3785)]
        info = B.reading(31, False, 3785, now=T0 + 55 * 60, samples=later, model=model(rate=1.0))
        self.assertEqual((info["level"], info["estimated"]), (31, False))

    def test_full_battery_does_not_drop_when_unplugged(self):
        # Full on the cable, then 88% and 84% within two minutes of unplugging: still shown as full.
        s = [
            sample(0, 60, False, 3850),
            sample(1, 100, True, 4180),
            sample(300, 100, True, 4252),
            sample(301, 88, False, 4077),
            sample(303, 84, False, 4051),
        ]
        info = B.reading(84, False, 4051, now=T0 + 303 * 60, samples=s, model=model())
        self.assertEqual(info["level"], 100)

    def test_scale_follows_this_battery(self):
        # Once a full charge is known to settle at 84 on the headset's scale, 84 is shown as 100 and 42 as 50.
        m = model(full_raw=84.0)
        self.assertEqual(B.reading(84, False, 4050, now=T0, samples=[], model=m)["level"], 100)
        self.assertEqual(B.reading(42, False, 3810, now=T0, samples=[], model=m)["level"], 50)

    def test_time_left_uses_the_measured_drain(self):
        info = B.reading(50, False, 3830, now=T0, samples=[], model=model(drain=0.1))
        self.assertEqual((info["minutes"], info["runtime_h"]), (500, 16.7))

    def test_describe_formats_hours(self):
        s = [sample(0, 10, False, 3695), sample(1, 77, True, 4007)]
        info = B.reading(77, True, 4007, now=T0 + 60, samples=s, model=model(rate=0.5))
        text = B.describe(info, now=T0 + 60)
        self.assertTrue(text.startswith("Full in about ") and " h " in text, text)


class LearnTests(unittest.TestCase):
    def test_rate_from_a_finished_charge(self):
        # 40 minutes on the cable took it from 10% to a settled 50%: 1 %/min.
        s = [
            sample(0, 10, False, 3695),
            sample(1, 77, True, 4007),
            sample(41, 95, True, 4150),
            sample(42, 60, False, 3900),
            sample(55, 50, False, 3830),
        ]
        m = model(rate=0.5)
        self.assertTrue(B.learn(s, m))
        self.assertAlmostEqual(m["rate"], 1.0, places=2)
        self.assertEqual(m["sessions"], 1)
        self.assertFalse(B.learn(s, m))  # the same charge is not counted twice

    def test_second_charge_is_averaged_in(self):
        s = [
            sample(0, 10, False),
            sample(1, 77, True, 4007),
            sample(41, 95, True, 4150),
            sample(42, 60, False),
            sample(55, 50, False),
        ]
        m = model(rate=0.5, sessions=1)
        B.learn(s, m)
        self.assertAlmostEqual(m["rate"], 0.75, places=2)

    def test_charge_to_full_sets_the_top_of_the_scale_not_the_rate(self):
        s = [
            sample(0, 10, False),
            sample(1, 77, True, 4007),
            sample(400, 100, True, 4236),
            sample(401, 88, False),
            sample(415, 83, False),
        ]
        m = model(rate=0.5)
        B.learn(s, m)
        self.assertEqual((m["rate"], m["sessions"]), (0.5, 0))
        self.assertAlmostEqual(m["full_raw"], 83 + 14 * B.DEFAULT_DRAIN, places=1)

    def test_drain_from_a_long_stretch_on_battery(self):
        s = [sample(i * 2, 80 - i * 0.2, False) for i in range(61)]  # two hours, 12% used
        self.assertAlmostEqual(B.drain_rate(s, model()), 0.1, places=3)
        self.assertIsNone(B.drain_rate(s[:10], model()))  # twenty minutes says nothing

    def test_waits_for_a_settled_reading(self):
        s = [sample(0, 10, False), sample(1, 77, True, 4007), sample(41, 95, True, 4150), sample(42, 60, False)]
        m = model(rate=0.5)
        self.assertFalse(B.learn(s, m))
        self.assertEqual(m["learned_until"], 0.0)


if __name__ == "__main__":
    unittest.main()
