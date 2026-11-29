import datetime
import pathlib
import tempfile
import unittest

import recorder_clock as rc

SETTINGS = "﻿TIME:2026-02-24 09-18-30　時間同期\r\nVOR:0  //音声自動検知設定\r\nBIT:6\r\n".encode("utf-8")
NOW = datetime.datetime(2026, 11, 29, 8, 5, 7)


class RecorderClockTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_only_the_time_value_is_rewritten(self):
        path = self.root / rc.SETTINGS_FILENAME
        path.write_bytes(SETTINGS)
        self.assertEqual(rc.set_recorder_time(self.root, NOW), "2026-02-24 09-18-30")
        self.assertEqual(path.read_bytes(), SETTINGS.replace(b"2026-02-24 09-18-30", b"2026-11-29 08-05-07"))

    def test_missing_settings_file_is_left_alone(self):
        self.assertIsNone(rc.set_recorder_time(self.root, NOW))
        self.assertFalse((self.root / rc.SETTINGS_FILENAME).exists())

    def test_settings_without_time_line_is_left_alone(self):
        path = self.root / rc.SETTINGS_FILENAME
        path.write_bytes(b"VOR:0\r\n")
        self.assertIsNone(rc.set_recorder_time(self.root, NOW))
        self.assertEqual(path.read_bytes(), b"VOR:0\r\n")

    def test_recordings_named_after_now_mean_the_clock_is_ahead(self):
        names = ["/v/RECORD/2026-11-29-07-50-00.WAV", "/v/RECORD/2026-11-29-09-10-00.WAV", "/v/RECORD/memo.WAV"]
        self.assertEqual(rc.recordings_ahead_of(names, NOW), ["2026-11-29-09-10-00"])


if __name__ == "__main__":
    unittest.main()
