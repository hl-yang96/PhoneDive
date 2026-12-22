"""Speech launch tests use recorded-style events, never a device or cloud API."""

import asyncio
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from PIL import Image

from phonedive.duplex import Frame
from phonedive.speech_run import Request, spoken_launch

MOVIE = "com.sankuai.movie"
TRIP = "ctrip.android.view"


class VoiceLaunchTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.req = Request(SimpleNamespace(app=[MOVIE, TRIP], cart=0), Mock())
        self.req.text = "帮我打开猫眼"
        self.req.propose = AsyncMock(return_value="W")
        self.frame = Frame(1, time.monotonic(), Image.new("RGB", (100, 200)), "home")
        self.dev = Mock(size=(100, 200))
        self.dev.observe = AsyncMock(return_value=self.frame)
        self.dev.act = AsyncMock(return_value=True)
        self.dev.audit = asyncio.Future()
        self.dev.audit.set_result([{"text": "猫眼", "bounds": (5, 60, 15, 70)}])

    def test_allowlist_and_intent_boundaries(self):
        for text in [
            "不要打开猫眼",
            "帮我打开猫眼还是携程",
            "想看猫眼",
            "请打开美团",
            "打开猫眼，改成携程",
            "打开猫眼石",
        ]:
            self.assertIsNone(spoken_launch(text, self.req.args.app), text)
        self.assertEqual(
            spoken_launch("嗯，帮我打开 猫 眼，看看电影", self.req.args.app), MOVIE
        )
        self.assertEqual(spoken_launch("打开携程旅行", self.req.args.app), TRIP)

    async def test_no_wait_for_end_and_no_model_call(self):
        await self.req.launch(self.dev)
        self.req.propose.assert_not_awaited()
        self.dev.act.assert_awaited_once_with(self.frame, "A 1")
        self.assertEqual(self.dev.apps[1], MOVIE)
        self.assertEqual(self.req.pkg, MOVIE)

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

    async def test_model_tap_handles_delimiter_and_recaptures_old_home(self):
        self.req.text = "请帮我查一下"
        self.req.done = True
        prior = Frame(0, time.monotonic() - 30, self.frame.image, "home")
        self.dev.observe.side_effect = [prior, self.frame]

        async def propose(*args):
            if self.req.text == "请帮我查一下":
                self.req.text += "猫眼热映"
                return "W"
            return "T 100 290 猫眼；"

        self.req.propose.side_effect = propose
        await self.req.launch(self.dev)
        self.dev.act.assert_awaited_once_with(self.frame, "T 10 58")
        self.assertEqual(self.req.pkg, MOVIE)
