import os
import tempfile
import unittest
from unittest import mock

from gtune import battery as B


class BatteryLogWrites(unittest.TestCase):
    def test_steady_readings_are_stored_rarely_and_history_stays(self):
        with tempfile.TemporaryDirectory() as folder:
            log = os.path.join(folder, "log.jsonl")
            with mock.patch.object(B, "LOG", log), mock.patch.object(B, "MODEL", os.path.join(folder, "model.json")):
                for second in range(0, 3600, 60):  # an hour of polling, the level unchanged
                    B.record(80, False, 3900, now=1_000_000 + second)
                stored = B._read()
                self.assertEqual(len(stored), 15)
                self.assertLessEqual(max(b["t"] - a["t"] for a, b in zip(stored, stored[1:])), B.STRETCH_GAP)
                B.record(79, False, 3890, now=1_000_000 + 3600)  # a change is stored at once
                self.assertEqual(B._read()[-1]["level"], 79)
                with open(log, "a") as f:
                    f.write('{"t": 1')
                self.assertEqual(len(B._read()), 16)


if __name__ == "__main__":
    unittest.main()
