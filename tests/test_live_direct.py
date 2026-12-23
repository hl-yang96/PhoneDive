import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from PIL import Image

from phonedive.live_direct import Direct, command
from phonedive.native_bridge import Bridge


class DirectTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.shot = SimpleNamespace(
            rows=[{"text": "电影", "bounds": (10, 10, 30, 70)}],
            frame=SimpleNamespace(image=Image.new("RGB", (100, 200))),
        )
        self.device = SimpleNamespace(
            names={"a": "应用"}, act=AsyncMock(return_value="未执行")
        )
        self.events = []
        self.c = Direct(self.device, lambda k, **e: self.events.append((k, e)), "test")

    def test_single_label_only(self):
        self.assertEqual(command("点电影", self.shot, []), "T 200 200 电影")
        self.assertEqual(command("打开应用", self.shot, ["应用"]), "A 应用")
        self.assertIsNone(command("打开应用", self.shot, ["应用", "应用"]))
        self.assertIsNone(command("比方说点电影", self.shot, []))
        self.shot.rows *= 2
        self.assertIsNone(command("点击电影", self.shot, []))

    async def test_only_complete_caption_can_issue_an_action(self):
        c = self.c

        async def send(part, who="output"):
            c.inbound.put_nowait(
                (
                    {"type": f"session.{who}_transcript.delta", "delta": part},
                    self.shot,
                    c.generation,
                )
            )
            await asyncio.sleep(0)

        consumer = asyncio.create_task(c.consume())
        try:
            await send("点电影。")
            await send("请打开应用。", "input")
            await send("答点电影。")
            await send("点电")
            self.device.act.assert_not_awaited()
            await send("影。")
            self.device.act.assert_awaited_once()
            self.assertEqual(self.device.act.await_args.args[1], "T 200 200 电影")
            await send("点电影")
            c.takeover("鼠标")
            await send("。")
            await send("返回。")
            self.device.act.assert_awaited_once()
            self.assertIn(("answer", {"text": "点电影"}), self.events)
        finally:
            consumer.cancel()
            await asyncio.gather(consumer, return_exceptions=True)

    async def test_direct_build_has_no_responses_client(self):
        with (
            patch.dict(
                "os.environ", PHONEDIVE_ENGINE="live-video", OPENAI_API_KEY="test"
            ),
            patch("phonedive.native_bridge.emit"),
        ):
            b = Bridge()
            self.assertTrue(b.direct)
            b.device = SimpleNamespace(touch=SimpleNamespace(interrupt=lambda: None))
            b.conversation = self.c
            c = self.c

            async def stream(*, voice):
                self.assertFalse(voice)
                await asyncio.Event().wait()

            c.stream = AsyncMock(side_effect=stream)
            await b.command({"kind": "text", "text": "操作"})
            await asyncio.sleep(0)
            self.assertEqual(c.typed, ["操作"])
            c.stream.assert_awaited_once()
            self.assertFalse(b.mic)
            await b.command({"kind": "end"})
            self.assertTrue(c.stopped)
            self.assertIsNone(b.voice)

    def test_distinct_parenthesized_labels_require_model_disambiguation(self):
        self.shot.rows = [
            {"text": "标题（1999）", "bounds": (10, 10, 30, 70)},
            {"text": "标题(2014)", "bounds": (10, 110, 30, 170)},
        ]
        self.assertIsNone(command("点标题", self.shot, []))
        self.assertEqual(command("点标题(1999)", self.shot, []), "T 200 200 标题(1999)")
        self.assertEqual(
            command("点标题（2014）", self.shot, []), "T 200 700 标题（2014）"
        )
