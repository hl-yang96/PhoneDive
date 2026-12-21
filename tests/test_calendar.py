import subprocess
import unittest
from unittest.mock import Mock

from phonedive.studio import device_calendar


class CalendarTest(unittest.TestCase):
    def test_device_zone_kept(self):
        phone = Mock()
        phone.adb.return_value = b"2026-12-31_23:58_+0800\r\n"
        text = device_calendar(phone)
        self.assertIn("2026-12-31T23:58+08:00", text)
        self.assertIn("year rollover", text)
        self.assertIn("not evidence", text)
        phone.adb.assert_called_once()

    def test_no_implicit_host_or_raw_shell_fallback(self):
        phone = Mock()
        for raw in (b"2026-02-29_12:00_+0800", b"2026-12-22_20:00_+0000\nextra", b""):
            phone.adb.return_value = raw
            self.assertEqual(device_calendar(phone), "")
        phone.adb.side_effect = subprocess.TimeoutExpired("date", 2)
        self.assertEqual(device_calendar(phone), "")
