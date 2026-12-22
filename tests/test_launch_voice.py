"""Speech launch tests use recorded-style events, never a device or cloud API."""

import asyncio
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from PIL import Image

from phonedive.duplex import Frame
from phonedive.speech_run import Request, app_catalog, launcher_apps

MOVIE = "com.sankuai.movie"
TRIP = "ctrip.android.view"


class VoiceLaunchTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.req = Request(SimpleNamespace(app=[MOVIE, TRIP], cart=0), Mock())
        self.req.text = "帮我打开猫眼"
        self.req.propose = AsyncMock(return_value="A 猫眼")
        self.frame = Frame(1, time.monotonic(), Image.new("RGB", (100, 200)), "home")
        self.dev = Mock(size=(100, 200))
        self.dev.p.adb.return_value = f"3 activities found:\n    {MOVIE}/.Movie\n    {TRIP}/.Trip\n    com.secret/.Private".encode()
        self.dev.observe = AsyncMock(return_value=self.frame)
        self.dev.latest.return_value = self.frame
        self.dev.act = AsyncMock(return_value=True)
        self.dev.audit = asyncio.Future()
        self.dev.audit.set_result([{"text": "猫眼", "bounds": (5, 60, 15, 70)}])

    async def test_local_preparation_does_not_infer_before_speech(self):
        self.req.text = ""
        ready = asyncio.Event()
        self.req.emit = lambda event, **kw: (
            ready.set() if event == "home_prepared" else None
        )
        job = asyncio.create_task(self.req.launch(self.dev))
        await asyncio.wait_for(ready.wait(), 1)
        self.req.propose.assert_not_called()
        self.dev.act.assert_not_called()
        self.req.text = "找附近的电影院"
        self.req.changed.set()
        await asyncio.wait_for(job, 1)
        self.dev.observe.assert_awaited_once()
        self.req.propose.assert_awaited_once()
        self.dev.act.assert_awaited_once_with(self.frame, "A 1")

    async def test_prepared_desktop_replaced_after_page_change(self):
        self.req.text = ""
        updated = Frame(
            2, time.monotonic(), Image.new("RGB", (100, 200), "white"), "home"
        )
        self.dev.latest.return_value = updated
        self.dev.observe.side_effect = [self.frame, updated]

        def speak(event, **kw):
            if event == "home_prepared":
                self.req.text = "找附近的电影院"
                self.req.changed.set()

        self.req.emit = speak
        await asyncio.wait_for(self.req.launch(self.dev), 1)
        self.assertEqual(self.dev.observe.await_count, 2)
        self.dev.act.assert_awaited_once_with(updated, "A 1")

    def test_catalog_rejects_overrides_collisions_and_commands(self):
        for grants in (
            [MOVIE + "=陌生"],
            ["org.example=猫眼"],
            ["org.example"],
            ["x.a=Maps", "x.b=MAPS"],
            ["org.example=bad\nW"],
            ["org.example;foo=Map"],
            ["org.example=..."],
        ):
            with self.subTest(grants=grants), self.assertRaises(ValueError):
                app_catalog(grants)

    async def test_user_supplied_name_must_be_installed_and_selected(self):
        self.req.args.app = [MOVIE, "org.example=日历", "org.absent=读书"]
        self.dev.p.adb.return_value += b"\n  org.example/.Main"
        self.req.text = "看看今天几号"
        self.req.propose.return_value = "A 日历"
        await self.req.launch(self.dev)
        prompt = self.req.propose.await_args.args[1]
        self.assertIn("猫眼、日历", prompt)
        self.assertNotIn("读书", prompt)
        self.assertEqual(self.req.pkg, "org.example")
        self.assertEqual(self.dev.apps[1], "org.example")
        self.assertIn("日历", self.req.actions[-1])

    def test_new_mixed_case_target_revokes_pending_launch(self):
        self.req.launch_labels = ("Maps+Go",)
        self.req.launching = "打开猫眼"
        self.req.text = "打开猫眼，Maps Go"
        self.assertTrue(self.req.dispatch_veto())

    def test_allowlist_intersection(self):
        self.assertEqual(
            launcher_apps(self.dev.p, [TRIP, "com.sankuai.meituan", TRIP]), (TRIP,)
        )

    async def test_explicit_and_implicit_requests_always_use_a_model(self):
        for spoken, choice in (
            ("帮我打开猫眼", "猫眼"),
            ("帮我查下明天的航班", "携程"),
        ):
            self.req.text = spoken
            self.req.propose.return_value = "A " + choice
            await self.req.launch(self.dev)
            self.req.propose.assert_awaited_once()
            step, prompt, image = self.req.propose.await_args.args
            self.assertEqual(step, -1)
            self.assertIn("猫眼、携程", prompt)
            self.assertNotIn("com.secret", prompt)
            self.assertEqual(image["type"], "image_url")
            self.dev.act.assert_awaited_once_with(self.frame, "A 1")
            self.assertEqual(self.req.pkg, MOVIE if choice == "猫眼" else TRIP)
            self.req.propose.reset_mock()
            self.dev.act.reset_mock()

    async def test_wait_or_unknown_target_never_launches_even_for_literal_name(self):
        self.req.done = True
        for raw in (
            "W",
            "A 美团",
            "A 猫眼\nA 携程",
            "T 100 290 猫眼",
            "A com.secret/.Main",
        ):
            self.req.propose.return_value = raw
            with self.assertRaisesRegex(RuntimeError, "unconfirmed app"):
                await self.req.launch(self.dev)
        self.dev.act.assert_not_called()

    async def test_wait_on_partial_gets_one_final_decision_even_if_text_is_identical(
        self,
    ):
        async def decide(*args):
            if not self.req.done:
                self.req.done = True
                self.req.changed.set()
                return "W"
            return "A 猫眼"

        self.req.propose.side_effect = decide
        await asyncio.wait_for(self.req.launch(self.dev), 1)
        self.assertEqual(self.req.propose.await_count, 2)
        self.dev.act.assert_awaited_once()

    async def test_duplicate_partial_does_not_trigger_another_launch_request(self):
        waiting = asyncio.Event()

        async def decide(*args):
            self.req.changed.set()
            waiting.set()
            return "W"

        self.req.propose.side_effect = decide
        pending = asyncio.create_task(self.req.launch(self.dev))
        await asyncio.wait_for(waiting.wait(), 1)
        self.req.changed.set()
        await asyncio.sleep(0)
        self.req.propose.assert_awaited_once()
        self.req.done = True
        self.req.changed.set()
        with self.assertRaisesRegex(RuntimeError, "unconfirmed app"):
            await asyncio.wait_for(pending, 1)
        self.assertEqual(self.req.propose.await_count, 2)
        self.dev.act.assert_not_called()

    async def test_model_cannot_substitute_another_app_for_an_explicit_open(self):
        self.req.done = True
        for text in ("帮我打开携程", "打开豆瓣，看看电影"):
            self.req.text = text
            with self.assertRaisesRegex(RuntimeError, "unconfirmed app"):
                await self.req.launch(self.dev)
        self.dev.act.assert_not_called()
        self.req.text = "打开携程，不对，换成猫眼"
        await self.req.launch(self.dev)
        self.dev.act.assert_awaited_once()
        self.assertEqual(self.req.pkg, MOVIE)

    async def test_asr_correcting_a_homophone_to_the_chosen_label_does_not_repeat(self):
        self.req.text = "打开猫易，帮我看看"

        async def choose(*args):
            self.req.text = "打开猫眼，帮我看看"
            return "A 猫眼"

        async def act(*args):
            self.assertFalse(self.req.dispatch_veto())
            self.req.text = "打开猫眼，不要打开了"
            self.assertTrue(self.req.dispatch_veto())
            self.req.text = "打开猫眼，携程"
            self.assertTrue(self.req.dispatch_veto())
            return True

        self.req.propose.side_effect = choose
        self.dev.act.side_effect = act
        await self.req.launch(self.dev)
        self.req.propose.assert_awaited_once()
        self.assertIsNone(self.req.chosen_label)

    async def test_dispatch_rechecks_latest_asr(self):
        async def change(frame, cmd):
            if self.dev.apps[1] == TRIP:
                self.assertFalse(self.req.dispatch_veto())
                return True
            self.req.text += "，看看热映"
            self.assertFalse(self.req.dispatch_veto())
            self.req.text = "打开携程"
            self.assertTrue(self.req.dispatch_veto())
            return False

        self.req.propose.side_effect = ["A 猫眼", "A 携程"]
        self.dev.act.side_effect = change
        await self.req.launch(self.dev)
        self.assertEqual(self.dev.act.await_count, 2)
        self.assertEqual(self.req.pkg, TRIP)

    async def test_recheck_only_before_dispatch(self):
        self.req.done = True
        self.dev.act.return_value = False
        with self.assertRaisesRegex(RuntimeError, "unconfirmed app"):
            await self.req.launch(self.dev)
        self.assertEqual(self.dev.act.await_count, 2)
        self.assertEqual(self.dev.observe.await_count, 2)
        self.dev.act.reset_mock()
        self.dev.act.side_effect = RuntimeError("verification required")
        with self.assertRaisesRegex(RuntimeError, "verification required"):
            await self.req.launch(self.dev)
        self.dev.act.assert_awaited_once()

    async def test_model_launch_handles_delimiter_and_recaptures_old_home(self):
        self.req.text = "请帮我查一下"
        self.req.done = True
        prior = Frame(0, time.monotonic() - 30, self.frame.image, "home")
        self.dev.observe.side_effect = [prior, self.frame]

        async def propose(*args):
            if self.req.text == "请帮我查一下":
                self.req.text += "猫眼热映"
                return "W"
            return "A 猫眼；"

        self.req.propose.side_effect = propose
        await self.req.launch(self.dev)
        self.dev.act.assert_awaited_once_with(self.frame, "A 1")
        self.assertEqual(self.req.pkg, MOVIE)
