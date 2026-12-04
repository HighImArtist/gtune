"""Offline tests: profile encoding and the 0x8100 read/write sequence against a fake mouse."""

import os
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from gtune import profiles as P  # noqa: E402
from gtune.hidpp import FEATURE_ONBOARD_PROFILES, HidppError  # noqa: E402

SECTOR = 255


def make_profile_bytes():
    data = bytearray(b"\xff" * SECTOR)
    data[0] = 1  # 1000 Hz
    data[1], data[2] = 1, 0
    for i, dpi in enumerate([1200, 2400, 3200, 6400, 0]):
        struct.pack_into("<H", data, 3 + 2 * i, dpi)
    buttons = [P.Binding.mouse(n) for n in range(1, 6)] + [P.Binding.special(c) for c in (7, 4, 3, 0x0A, 2, 1)]
    for i, b in enumerate(buttons):
        data[0x20 + 4 * i:0x24 + 4 * i] = b.raw
    led = P.Led(bytearray(11))
    led.set(P.LED_CYCLE, period_ms=8000, brightness=100)
    data[0xD0:0xDB] = led.raw
    return P.seal_sector(data)


class FakeMouse:
    """Implements just enough of feature 0x8100 to exercise OnboardProfiles."""

    def __init__(self):
        self.mem = {}
        directory = bytearray(b"\xff" * SECTOR)
        for i in range(5):
            struct.pack_into(">HBB", directory, 4 * i, i + 1, 1, 0)
        self.mem[0] = P.seal_sector(directory)
        for i in range(5):
            self.mem[i + 1] = make_profile_bytes()
            self.mem[0x0101 + i] = make_profile_bytes()
        self.mem[3] = b"\xff" * SECTOR  # blank user sector -> ROM fallback
        self.mode, self.current, self.write = 1, 1, None

    def call(self, feature, fn, params=b""):
        assert feature == FEATURE_ONBOARD_PROFILES
        p = bytes(params)
        if fn == 0:
            return bytes([1, 3, 1, 5, 5, 11, 16]) + struct.pack(">H", SECTOR) + bytes(7)
        if fn == 1:
            self.mode = p[0]
        if fn == 2:
            return bytes([self.mode]) + bytes(15)
        if fn == 3:
            self.current = p[1]
        if fn == 4:
            return bytes([0, self.current]) + bytes(14)
        if fn == 5:
            sector, off = struct.unpack(">HH", p[:4])
            assert off + 16 <= SECTOR
            return self.mem.get(sector, bytes(SECTOR))[off:off + 16]     # never written: reads as zeros
        if fn == 6:
            sector, off, size = struct.unpack(">HHH", p[:6])
            self.write = [sector, size, b""]
        if fn == 7:
            self.write[2] += p[:16]
        if fn == 8:
            sector, size, buf = self.write
            if not P.sector_crc_ok(buf[:size]):
                # Seen on the G502 HERO: a sector without a valid checksum is refused and then reads as zeros.
                self.mem.pop(sector, None)
                raise HidppError("device error 0x04 (hardware error)")
            self.mem[sector] = buf[:size]
        return bytes(16)


class ProfileTests(unittest.TestCase):
    def test_crc_reference_vector(self):
        self.assertEqual(P.crc_ccitt(b"123456789"), 0x29B1)

    def test_decode(self):
        prof = P.Profile(0, 1, True, bytearray(make_profile_bytes()))
        self.assertEqual(prof.report_rate_hz, 1000)
        self.assertEqual(prof.dpis, [1200, 2400, 3200, 6400, 0])
        self.assertEqual(prof.binding(0).describe(), "Left click")
        self.assertEqual(prof.binding(5).describe(), "DPI shift (sniper)")
        self.assertEqual(prof.binding(9).describe(), "Scroll right")
        self.assertEqual(prof.led(0).mode, P.LED_CYCLE)
        self.assertEqual(prof.led(0).period_ms, 8000)

    def test_edit_roundtrip(self):
        prof = P.Profile(0, 1, True, bytearray(make_profile_bytes()))
        prof.dpis = [800, 1600, 0, 0, 0]
        prof.report_rate_hz = 500
        prof.name = "Valorant"
        prof.set_binding(3, P.Binding.key(0x01, P.KEY_USAGES["C"]))
        prof.set_binding(4, P.Binding.consumer(0x00CD), gshift=True)
        led = prof.led(1)
        led.set(P.LED_BREATHING, (0, 220, 255), 4000, 50)
        prof.set_led(1, led)
        again = P.Profile(0, 1, True, bytearray(prof.sealed()))
        self.assertTrue(P.sector_crc_ok(bytes(again.data)))
        self.assertEqual(again.dpis, [800, 1600, 0, 0, 0])
        self.assertEqual(again.report_rate_hz, 500)
        self.assertEqual(again.name, "Valorant")
        self.assertEqual(again.binding(3).describe(), "Ctrl+C")
        self.assertEqual(again.binding(4, gshift=True).describe(), "Play / pause")
        self.assertEqual(again.led(1).color, (0, 220, 255))
        self.assertEqual((again.led(1).period_ms, again.led(1).brightness), (4000, 50))

    def test_load_apply_backup_restore(self):
        fake = FakeMouse()
        ob = P.OnboardProfiles(fake)
        profiles = ob.load()
        self.assertEqual(len(profiles), 5)
        self.assertTrue(profiles[2].from_rom)
        with tempfile.TemporaryDirectory() as tmp:
            backup = ob.backup(tmp)
            profiles[0].dpis = [400, 0, 0, 0, 0]
            profiles[0].default_dpi_slot = 0
            ob.apply(profiles, {"profiles": {0}, "directory": False})
            self.assertEqual(ob.load()[0].dpis, [400, 0, 0, 0, 0])
            self.assertEqual(fake.mode, P.MODE_ONBOARD)
            ob.restore(backup)
            self.assertEqual(ob.load()[0].dpis, [1200, 2400, 3200, 6400, 0])

    def test_rom_write_refused(self):
        ob = P.OnboardProfiles(FakeMouse())
        with self.assertRaises(ValueError):
            ob.write_sector(0x0101, b"\x00" * SECTOR)

    def test_restore_checks_the_whole_backup_before_writing(self):
        import json
        fake = FakeMouse()
        ob = P.OnboardProfiles(fake)
        with tempfile.TemporaryDirectory() as tmp:
            good = ob.backup(tmp)
            with open(good) as f:
                dump = json.load(f)
            before = dict(fake.mem)

            def damaged(change):
                bad = json.loads(json.dumps(dump))
                change(bad)
                path = os.path.join(tmp, "bad.json")
                with open(path, "w") as f:
                    json.dump(bad, f)
                return path

            last = sorted(k for k in dump["sectors"] if not int(k, 16) & P.ROM_FLAG)[-1]
            for change in (lambda d: d["sectors"].update({last: d["sectors"][last][:-2]}),       # a short sector
                           lambda d: d["sectors"].update({"0x00f0": d["sectors"][last]}),        # no such sector
                           lambda d: d["info"].update({"button_count": 3}),                      # another model
                           lambda d: d.pop("sectors")):                                          # not a backup
                with self.assertRaises(HidppError):
                    ob.restore(damaged(change))
                self.assertEqual(fake.mem, before)          # nothing was written
            with open(os.path.join(tmp, "text.json"), "w") as f:
                f.write("not json")
            with self.assertRaises(HidppError):
                ob.restore(os.path.join(tmp, "text.json"))
            kept = os.path.join(tmp, "kept")
            ob.restore(good, kept)                          # a fresh backup is made before restoring
            self.assertEqual(len(os.listdir(kept)), 1)

    def test_write_outside_the_memory_is_refused(self):
        ob = P.OnboardProfiles(FakeMouse())
        with self.assertRaises(ValueError):
            ob.write_sector(ob.info.sector_count, b"\x00" * SECTOR)


def keys(text):
    """Macro steps for typing `text`: each key down then up."""
    steps = []
    for c in text:
        steps += [P.Step("key_down", P.KEY_USAGES[c]), P.Step("key_up", P.KEY_USAGES[c])]
    return steps


class MacroTests(unittest.TestCase):
    def test_bytes_of_a_copy_macro(self):
        # Ctrl down, C down, 40 ms, C up, Ctrl up, end: the layout the mouse plays.
        m = P.Macro([P.Step("key_down", 0, 0x01), P.Step("key_down", 0x06), P.Step("delay", 40),
                     P.Step("key_up", 0x06), P.Step("key_up", 0, 0x01)])
        self.assertEqual(m.encode().hex(), "430100" "430006" "400028" "440006" "440100" "ff")
        self.assertEqual(m.describe(), "Ctrl+C")

    def test_mouse_buttons_and_repeat(self):
        m = P.Macro([P.Step("button_down", 1), P.Step("delay", 300), P.Step("button_up", 1)], "held")
        self.assertEqual(m.encode().hex(), "410001" "40012c" "420001" "02" "ff")
        self.assertEqual(P.Macro([P.Step("button_down", 2)], "toggle").encode().hex(), "410002" "03" "ff")

    def test_decode_roundtrip(self):
        for repeat in ("once", "held", "toggle"):
            m = P.Macro(keys("HI") + [P.Step("delay", 1000), P.Step("button_down", 3), P.Step("button_up", 3)], repeat)
            sector = P.seal_sector(m.encode().ljust(SECTOR, b"\xff"))
            self.assertEqual(P.Macro.decode(sector), m)

    def test_foreign_items_are_kept(self):
        # A wheel step (0x20, one byte of data) and a consumer key are not editable but survive a rewrite.
        raw = bytes.fromhex("2001" "4500cd" "4600cd" "ff")
        m = P.Macro.decode(raw.ljust(SECTOR, b"\xff"))
        self.assertEqual([s.kind for s in m.steps], ["other"] * 3)
        self.assertEqual(m.encode(), raw)

    def test_macro_that_leaves_its_sector_is_refused(self):
        with self.assertRaises(ValueError):
            P.Macro.decode(bytes.fromhex("430004" "6000070000").ljust(SECTOR, b"\xff"))
        with self.assertRaises(ValueError):
            P.Macro.decode(bytes.fromhex("430004") * 85)          # no end before the checksum

    def test_tidied_releases_what_is_held(self):
        m = P.Macro([P.Step("key_down", 0, 0x02), P.Step("key_down", 0x04), P.Step("button_down", 1),
                     P.Step("delay", 50)]).tidied()
        self.assertEqual([(s.kind, s.value, s.mods) for s in m.steps[3:]],
                         [("key_up", 0x04, 0), ("key_up", 0, 0x02), ("button_up", 1, 0)])

    def test_tidied_waits(self):
        m = P.Macro([P.Step("key_down", 4), P.Step("delay", 30), P.Step("delay", 20), P.Step("delay", 70000),
                     P.Step("key_up", 4)]).tidied()
        self.assertEqual([s.value for s in m.steps if s.kind == "delay"], [50, 65535, 4465])
        # A repeating macro never runs without a pause.
        loop = P.Macro(keys("A"), "held").tidied()
        self.assertEqual((loop.steps[-1].kind, loop.steps[-1].value), ("delay", P.MIN_LOOP_MS))
        self.assertEqual(P.Macro(keys("A"), "once").tidied().steps, keys("A"))

    def test_binding(self):
        b = P.Binding.macro(6)
        self.assertEqual((b.raw, b.kind, b.macro_sector), (b"\x00\x06\x00\x00", "macro", 6))

    def test_physical_keys(self):
        self.assertEqual(P.EVDEV_USAGES[30], P.KEY_USAGES["A"])
        self.assertEqual(P.EVDEV_USAGES[46], P.KEY_USAGES["C"])
        self.assertEqual(P.EVDEV_USAGES[11], P.KEY_USAGES["0"])
        self.assertEqual(P.EVDEV_USAGES[88], P.KEY_USAGES["F12"])
        self.assertEqual(P.EVDEV_USAGES[79], P.KEY_USAGES["Num1"])
        self.assertEqual(P.EVDEV_MODIFIERS[42], 0x02)

    def test_slots_save_and_load(self):
        fake = FakeMouse()
        ob = P.OnboardProfiles(fake)
        self.assertEqual(ob.macro_sectors(), list(range(6, 16)))
        self.assertEqual(set(ob.load_macros().values()), {None})          # never written: all empty
        m = P.Macro(keys("GG"), "once")
        ob.save_macro(6, m)
        self.assertTrue(P.sector_crc_ok(fake.mem[6]))
        self.assertEqual(ob.load_macros()[6], m)
        ob.save_macro(6, None)
        self.assertIsNone(ob.load_macros()[6])
        with self.assertRaises(ValueError):
            ob.save_macro(1, m)                                           # a profile sector
        with self.assertRaises(ValueError):
            ob.save_macro(7, P.Macro(keys("A" * 60)))                     # 361 bytes

    def test_backup_covers_macros(self):
        fake = FakeMouse()
        ob = P.OnboardProfiles(fake)
        ob.save_macro(7, P.Macro(keys("OK")))
        with tempfile.TemporaryDirectory() as tmp:
            backup = ob.backup(tmp)
            ob.save_macro(7, None)
            ob.save_macro(8, P.Macro(keys("NEW")))                        # made after the backup
            ob.restore(backup)
        macros = ob.load_macros()
        self.assertEqual(macros[7], P.Macro(keys("OK")))
        self.assertIsNone(macros[8])                                      # the backup had nothing there

    def test_session_writes_macros_with_the_save(self):
        from gtune import mouse as M
        fake = FakeMouse()
        with tempfile.TemporaryDirectory() as tmp:
            M.MACRO_NAMES, M.BACKUP_DIR = os.path.join(tmp, "macros.json"), os.path.join(tmp, "backups")
            s = M.MouseSession.__new__(M.MouseSession)
            s.onboard = P.OnboardProfiles(fake)
            s.reload()
            slot = s.free_macro_slot()
            s.set_macro(slot, P.Macro(keys("GG")), "Good game")
            s.profiles[0].set_binding(6, P.Binding.macro(slot), gshift=True)
            s.mark(0)
            self.assertTrue(s.dirty)
            self.assertEqual(s.macro_users(slot), [(0, 6, True)])
            s.apply()
            again = M.MouseSession.__new__(M.MouseSession)
            again.onboard = P.OnboardProfiles(fake)
            again.reload()
            self.assertEqual((again.macros[slot], again.macro_name(slot)), (P.Macro(keys("GG")), "Good game"))
            self.assertEqual(again.profiles[0].binding(6, True).macro_sector, slot)
            self.assertFalse(again.dirty)


if __name__ == "__main__":
    unittest.main()
