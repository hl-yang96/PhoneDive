import runpy
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

prepare = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "bench/live/prepare_demo.py")
)["prepare"]


class DemoStart(unittest.TestCase):
    def test_preflight_rejects_full_batch_before_stopping_anything(self):
        phone = Mock()
        phone.adb.return_value = b"package:org.sample\n"
        for name in ("not.a.package;ls", "com.android.settings", "org.missing"):
            with self.assertRaises(ValueError):
                prepare(phone, ["org.sample", name])
        self.assertFalse(any("force-stop" in a.args for a in phone.adb.call_args_list))

    def test_only_named_process_including_children(self):
        phone = Mock()
        phone.adb.side_effect = [
            b"package:org.sample\npackage:org.sample2\n",
            b"",
            b"org.sample:remote\n",
            b"org.sample2\n",
        ]
        with patch("time.sleep"), patch("builtins.print"):
            prepare(phone, ["org.sample", "org.sample"])
        self.assertEqual(
            [c.args for c in phone.adb.call_args_list if "am" in c.args],
            [("shell", "am", "force-stop", "org.sample")],
        )
        self.assertEqual(phone.adb.call_count, 4)
