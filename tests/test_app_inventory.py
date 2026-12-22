import unittest
from unittest.mock import Mock, patch

from phonedive.app_inventory import (
    device_labels,
    inventory,
    parse_labels,
    session_labels,
)
from phonedive.speech_run import app_catalog
from phonedive.studio import navigation


class InventoryTests(unittest.TestCase):
    def test_apps_command_reads_inside_lease_and_only_prints_local_inventory(self):
        from phonedive.cli import main

        with (
            patch("sys.argv", ["phonedive", "apps", "--serial", "android"]),
            patch("os.umask"),
            patch("phonedive.cli.select", return_value="android") as select,
            patch("phonedive.cli.Phone") as phone,
            patch(
                "phonedive.app_inventory.inventory", return_value={"org.clock": "时钟"}
            ) as query,
            patch("builtins.print") as output,
        ):
            main()
        select.assert_called_once_with("android")
        phone.return_value.lease.return_value.__enter__.assert_called_once()
        query.assert_called_once_with(phone.return_value)
        output.assert_called_once_with("时钟\torg.clock")

    def test_scrcpy_rows_are_data_not_commands(self):
        raw = """[server] INFO: List of apps:
 * 日历            org.test.calendar
 - My App          example.office
 - MyLabel;A 1     example.control
 - 重复            example.dupe
 - 两个名字         example.dupe
 - Incomplete…     example.truncated
 - Read            bad;pkg
 - 空白             example.blank
 - 忽略：A          example.blank
"""
        self.assertEqual(
            parse_labels(raw.encode()),
            {"org.test.calendar": "日历", "example.office": "MyApp"},
        )

    @patch("phonedive.app_inventory.server", return_value="/trusted/jar")
    def test_only_own_jar_removed_even_on_failure(self, server):
        phone = Mock()
        phone.adb.side_effect = [b"", OSError("offline"), b""]
        with self.assertRaises(OSError):
            device_labels(phone)
        push, run, remove = phone.adb.call_args_list
        self.assertRegex(
            push.args[-1], r"^/data/local/tmp/phonedive-query-[a-f0-9]{24}\.jar$"
        )
        self.assertIn("CLASSPATH=" + push.args[-1], run.args)
        self.assertEqual(remove.args, ("shell", "rm", "-f", push.args[-1]))

    @patch("phonedive.app_inventory.device_labels")
    def test_only_granted_app_names_go_to_model(self, device):
        device.return_value = {
            "a.clock": "时钟",
            "b.hidden": "私有",
            "c.other": "未授权",
        }
        phone = Mock()
        phone.adb.return_value = b"a.clock/.Main\nc.other/.Main"
        self.assertEqual(inventory(phone), {"a.clock": "时钟", "c.other": "未授权"})
        grants = ["com.sankuai.movie", "a.clock"]
        labels = session_labels(phone, grants)
        self.assertEqual(
            app_catalog(grants, labels),
            {"com.sankuai.movie": "猫眼", "a.clock": "时钟"},
        )
        prompt = navigation(grants, grants[0], labels)
        self.assertIn("A 1; for a.clock (时钟)", prompt)
        self.assertNotIn("未授权", prompt)
        self.assertNotIn("私有", prompt)

    @patch("phonedive.app_inventory.device_labels")
    def test_no_lookup_for_known_names_and_no_ambiguous_mapping(self, device):
        self.assertEqual(
            session_labels(Mock(), ["com.sankuai.movie"]), {"com.sankuai.movie": "猫眼"}
        )
        device.assert_not_called()
        device.return_value = {"a.app": "时钟", "b.app": "时钟", "other.app": "猫眼"}
        grants = list(device.return_value)
        self.assertEqual(session_labels(Mock(), grants), {})
        with self.assertRaises(ValueError):
            app_catalog(grants, session_labels(Mock(), grants))
        device.side_effect = OSError("offline")
        self.assertEqual(session_labels(Mock(), ["a.app"]), {})
