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
    def test_bare_studio_from_home_opens_picker_but_foreground_app_stays_scoped(self):
        from phonedive.studio import main

        for pkg, picker in [("com.miui.home", True), ("org.clock", False)]:
            with (
                patch("sys.argv", ["phonedive-studio"]),
                patch("os.umask"),
                patch("phonedive.studio.select", return_value="android"),
                patch("phonedive.device.foreground", return_value=pkg) as foreground,
                patch("phonedive.studio.Phone") as phone,
                patch("phonedive.studio.vision_tool", return_value="local"),
                patch("phonedive.studio.server"),
                patch("phonedive.studio.launch") as launch,
            ):
                main()
                foreground.assert_called_once_with("android", allow_home=True)
                phone.assert_called_once_with("android", pkg)
                launch.assert_awaited_once_with(
                    phone.return_value, "local", None, choose_apps=picker
                )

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


class PickerTests(unittest.IsolatedAsyncioTestCase):
    async def test_picker_shares_only_selected_names_with_agent(self):
        from unittest.mock import AsyncMock

        from phonedive.studio import pick_apps

        page = AsyncMock()
        phone = Mock(package="com.miui.home")
        page.evaluate.return_value = ["a.clock", "b.calendar"]
        with (
            patch(
                "phonedive.studio.inventory",
                return_value={
                    "com.miui.home": "桌面",
                    "a.clock": "时钟",
                    "b.calendar": "日历",
                    "c.private": "其他",
                    "com.android.settings": "设置",
                },
            ),
            patch("phonedive.app_inventory.device_labels") as read,
        ):
            apps, names = await pick_apps(page, phone)
            read.assert_not_called()
            self.assertEqual(
                names,
                {"com.miui.home": "安卓桌面", "a.clock": "时钟", "b.calendar": "日历"},
            )
            self.assertNotIn(
                "com.android.settings", dict(page.evaluate.await_args.args[1]["apps"])
            )
            prompt = navigation((phone.package, *apps), phone.package, names)
            self.assertIn("A 1; for a.clock (时钟)", prompt)
            self.assertNotIn("A 0;", prompt)
            self.assertNotIn("c.private", prompt)
            for bad in (
                [],
                ["bad.app"],
                ["a.clock"] * 2,
                ["com.miui.home"],
                ["com.android.settings"],
            ):
                page.evaluate.return_value = bad
                with self.assertRaises(ValueError):
                    await pick_apps(page, phone)

    async def test_home_is_opt_in_and_never_a_gesture_or_target(self):
        from phonedive.device import foreground
        from phonedive.studio import StudioDriver

        with patch(
            "subprocess.check_output",
            return_value="mCurrentFocus=Window{1 u0 com.miui.home/.Launcher}",
        ):
            with self.assertRaises(RuntimeError):
                foreground("a")
            self.assertEqual(foreground("a", allow_home=True), "com.miui.home")
        with (
            patch(
                "subprocess.check_output",
                return_value="mCurrentFocus=Window{1 u0 com.android.systemui/.Lock}",
            ),
            self.assertRaises(RuntimeError),
        ):
            foreground("a", allow_home=True)
        d = StudioDriver.__new__(StudioDriver)
        d.apps = ("com.miui.home", "example.clock")
        d.p = Mock(package=d.apps[0])
        for cmd in ("T 30 70", "B", "I hello", "N"):
            with self.assertRaisesRegex(RuntimeError, "Home"):
                await d.act(None, cmd)
        d.p.package = d.apps[1]
        with self.assertRaisesRegex(RuntimeError, "Home"):
            await d.act(None, "A 0")
        d.p.adb.assert_not_called()
