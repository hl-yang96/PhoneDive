"""Speech-only revisions must not turn an old screen into an executable action."""

import asyncio
import time
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from PIL import Image

from phonedive.duplex import Frame
from phonedive.speech_run import Request


class SpeechOverlap(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        r = self.r = Request(SimpleNamespace(cart=0), Mock())
        self.addAsyncCleanup(r.memory.close)
        self.addAsyncCleanup(r.retire)
        r.speech_overlap = True
        r.memory.enabled = True
        r.fast = SimpleNamespace(complete_messages=AsyncMock(return_value="W"))
        self.old = Frame(
            1, time.monotonic(), Image.new("RGB", (100, 200), "white"), "main"
        )
        self.f = replace(self.old, seq=2, stamp=time.monotonic())
        self.rows = [
            {"text": "榜单", "bounds": (40, 95, 60, 105)},
            {"text": "9.1分", "bounds": (20, 140, 50, 155)},
        ]
        self.dev = d = Mock(size=self.f.image.size, skip_source=None, stuck_pages=0)
        d.latest.return_value = self.f
        d.observe = AsyncMock(return_value=self.f)
        d.audit = asyncio.Future()
        d.audit.set_result(self.rows)
        d.act = AsyncMock()
        self.before = r.text = "查电影"
        await r.propose(0, "", r.screen_reference.block(self.old, self.rows, 0, r.emit))
        r.last = "W"
        r.text += "打开榜单"
        self.history = r.actor_history.copy()

    def preview(self):
        return self.r.speech_preview(1, self.dev, self.old, 0)

    async def test_model_and_audit_overlap_but_no_early_commit(self):
        r, d = self.r, self.dev
        start = asyncio.Event()

        async def predict(messages, turn):
            self.assertEqual(messages[:-1], self.history)
            blocks = messages[-1]["content"]
            self.assertEqual([b["type"] for b in blocks], ["text"])
            self.assertIn(r.text, blocks[0]["text"])
            start.set()
            return "T 500 500 榜单"

        r.fast.complete_messages.side_effect = predict

        async def observe(base):
            await asyncio.wait_for(start.wait(), 1)
            self.assertEqual(r.actor_history, self.history)
            d.act.assert_not_awaited()
            return self.f

        d.observe.side_effect = observe
        self.assertEqual(await self.preview(), (self.f, ("T 500 500 榜单", r.text)))
        self.assertEqual(len(r.actor_history), len(self.history) + 2)
        d.act.assert_not_awaited()

    async def test_only_fresh_idle_read_only_revisions(self):
        r, d = self.r, self.dev

        def ready(frame=self.old):
            return r.overlap_ready(d, frame, self.before)

        self.assertTrue(ready())
        self.assertFalse(ready(replace(self.old, stamp=time.monotonic() - 5)))
        for name, value in (
            ("text", self.before + "嗯"),
            ("text", self.before + "停止"),
            ("last", "N"),
            ("done", True),
            ("handoff", "继续"),
            ("revoked", True),
        ):
            with patch.object(r, name, value):
                self.assertFalse(ready(), name)
        d.skip_source = self.old
        self.assertFalse(ready())
        with patch.dict("os.environ", PHONEDIVE_SPEECH_OVERLAP="1"):
            self.assertFalse(Request(SimpleNamespace(cart=1), Mock()).speech_overlap)

    async def test_changed_evidence_or_wrong_target_is_discarded(self):
        for op in [
            "T 500 500 其他",
            "T 500 100 榜单",
            "T 500 500",
            "T x y 榜单",
            "G 500 500 榜单",
            "N\nN",
        ]:
            self.r.fast.complete_messages.return_value = op
            self.assertEqual(await self.preview(), (self.f, None))
        self.r.fast.complete_messages.return_value = "F"
        self.rows[1]["text"] = "8.1分"
        self.assertEqual(await self.preview(), (self.f, None))
        self.rows[1]["text"] = "9.1分"
        self.f.image.info["phonedive_hidden"] = True
        self.assertEqual(await self.preview(), (self.f, None))
        self.assertEqual(self.r.actor_history, self.history)

    async def test_late_screen_change_requires_another_read(self):
        self.dev.latest.return_value = replace(self.f, window="other")
        self.assertEqual(await self.preview(), (None, None))
        self.assertEqual(self.r.actor_history, self.history)

    async def test_honor_completed_stop_even_on_another_page(self):
        self.r.fast.complete_messages.return_value = "X"

        async def changed(base):
            await asyncio.sleep(0)
            return replace(self.f, window="other")

        self.dev.observe.side_effect = changed
        self.assertEqual((await self.preview())[1], ("X", self.r.text))

    async def test_fresh_verification_stops_pending_model(self):
        started, stopped = asyncio.Event(), asyncio.Event()

        async def pending(*args):
            started.set()
            try:
                await asyncio.sleep(60)
            finally:
                stopped.set()

        async def observe(base):
            await started.wait()
            self.rows[0]["text"] = "安全验证"
            return self.f

        self.dev.observe.side_effect = observe
        self.r.fast.complete_messages.side_effect = pending
        with self.assertRaisesRegex(RuntimeError, "verification"):
            await asyncio.wait_for(self.preview(), 1)
        self.assertTrue(stopped.is_set())
        self.assertEqual(self.r.actor_history, self.history)

    async def test_loop_dispatch_uses_audited_frame_after_speech(self):
        r, d = self.r, self.dev
        r.plan = AsyncMock()
        d.observe.side_effect = [self.old, self.f]
        d.act.side_effect = RuntimeError("end of trace")

        async def respond(messages, turn):
            if turn == 1:
                r.text += "看看排名"
                r.changed.set()
                return "F"
            return "T 500 500 榜单"

        r.fast.complete_messages.side_effect = respond
        with (
            patch(
                "phonedive.speech_run.refine_label",
                side_effect=lambda line, *args: line,
            ),
            self.assertRaisesRegex(RuntimeError, "end of trace"),
        ):
            await asyncio.wait_for(r.loop(d), 2)
        d.act.assert_awaited_once_with(self.f, "T 50 100")
        self.assertIn("preview_accepted", [c.args[0] for c in r.emit.call_args_list])
