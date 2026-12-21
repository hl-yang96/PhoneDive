import asyncio
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from PIL import Image

from phonedive.duplex import Frame, run
from phonedive.review import checked_synthesis
from phonedive.studio import Findings, StudioDriver
from phonedive.tracks import Tracks


class ControlTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.events = []
        self.frame = Frame(1, time.monotonic(), Image.new("RGB", (210, 400)), "win")
        d = self.dev = object.__new__(StudioDriver)
        d.event = lambda name, **kw: self.events.append(name)
        d.p = SimpleNamespace(package="a.b", adb=Mock(return_value=b"c.d/.main"))
        d.apps = ("a.b", "c.d")
        d.size = self.frame.image.size
        d.latest = lambda: self.frame
        d.observe = AsyncMock(return_value=self.frame)
        d.valid = AsyncMock(return_value=True)
        d.audit = asyncio.Future()
        d.audit.set_result([{"text": "public", "bounds": [20, 20, 90, 66]}])
        self.t = Tracks(
            None, "fast", "task", d, d.event, planner_model="slow", early=False
        )
        self.s = self.t.strategy
        self.s.stamp = time.monotonic()
        self.addAsyncCleanup(self.t.close)

    async def test_switch_cancelled_while_rechecking(self):
        async def check(*args):
            self.s.halted = True
            return True

        self.dev.recheck_switch = check
        self.assertFalse(await self.dev.act(self.frame, "A 1"))
        self.assertEqual(self.dev.p.package, "a.b")
        self.assertEqual(self.dev.p.adb.call_count, 1)
        self.assertIn("dispatch_veto", self.events)

    async def test_tap_revoked_during_validation(self):
        async def check(*args):
            self.s.review = True
            self.s.advice = (0, time.monotonic(), "NEXT REVIEW")
            return True

        self.dev.valid = check
        self.dev.scroll_only = False
        self.assertFalse(await self.dev.act(self.frame, "T 40 50"))
        self.assertIn("dispatch_veto", self.events)

    async def test_terminal_sheet_in_same_window_goes_only_to_review(self):
        from dataclasses import replace

        self.s.tick = Mock()
        new = replace(
            self.frame,
            seq=2,
            stamp=self.frame.stamp + 0.01,
            image=Image.new("RGB", self.frame.image.size, "white"),
        )
        self.dev.observe.side_effect = [self.frame, new]
        self.dev.act = AsyncMock(return_value=True)
        self.dev.confirm_sheet = AsyncMock(return_value=True)
        self.dev.settle = AsyncMock()
        calls = []

        async def plan(*args):
            calls.append(1)
            yield "Z 40 50|earlier;"

        review = AsyncMock(return_value="FINAL checked")
        result = await run(
            self.dev,
            plan,
            "duplex",
            3,
            self.dev.event,
            reviewer=AsyncMock(side_effect=AssertionError("wrong route")),
            handoff_reviewer=review,
            tracks=self.t,
            handoff=True,
        )
        self.assertEqual(result, "F checked")
        self.assertEqual(calls, [1])
        self.dev.act.assert_awaited_once()
        self.dev.confirm_sheet.assert_awaited_once_with(new)
        self.assertEqual(review.await_args.args[2], [self.frame.image, new.image])
        self.assertIn("visual_handoff", self.events)

    async def test_proactive_review_without_an_actor_request(self):
        self.s.review = True
        self.s.advice = (0, time.monotonic(), "NEXT REVIEW")
        plan = Mock(side_effect=AssertionError("actor must not run"))
        verdict = AsyncMock(return_value="FINAL checked")
        answer = await run(
            self.dev,
            plan,
            "duplex",
            3,
            self.dev.event,
            reviewer=verdict,
            tracks=self.t,
            handoff_reviewer=AsyncMock(
                side_effect=AssertionError("not a verified transition")
            ),
        )
        self.assertEqual(answer, "F checked")
        plan.assert_not_called()
        self.assertIn("strategy_final", self.events)

    async def test_one_step_actor_cannot_self_certify(self):
        with patch(
            "phonedive.review.check_answer",
            new=AsyncMock(return_value="MORE second source"),
        ) as check:
            answer = await checked_synthesis(
                None,
                "slow",
                "goal",
                [],
                "actor draft",
                [],
                deliberate=False,
                event=Mock(),
                controller=True,
            )
            self.assertEqual(answer, "MORE second source")
            self.assertTrue(check.await_args.kwargs["audit"])
            self.assertNotIn("actor draft", str(check.await_args))
            check.assert_awaited_once()

    async def test_actor_request_denied_and_reopened(self):
        self.s.tick = Mock()

        async def plan(*args):
            yield "!;"

        review = AsyncMock(side_effect=["MORE gap", "FINAL checked"])
        result = await run(
            self.dev, plan, "duplex", 3, self.dev.event, reviewer=review, tracks=self.t
        )
        self.assertEqual(result, "F checked")
        self.assertEqual(review.await_count, 2)
        self.assertIn("gap", str(review.await_args))
        self.assertEqual(self.events.count("actor_review_request"), 3)
        self.assertEqual(self.events.count("duplicate_review_deferred"), 1)
        self.assertIn("Review unchanged", str(review.await_args))

    async def test_review_after_new_evidence_is_never_suppressed(self):
        from dataclasses import replace

        self.s.tick = Mock()
        changed = self.frame.image.copy()
        changed.putpixel((50, 80), (255, 255, 255))
        self.dev.observe.side_effect = [
            self.frame,
            replace(self.frame, seq=2, image=changed),
        ]

        async def plan(*args):
            yield "!;"

        review = AsyncMock(side_effect=["MORE gap", "FINAL checked"])
        result = await run(
            self.dev, plan, "duplex", 3, self.dev.event, reviewer=review, tracks=self.t
        )
        self.assertEqual(result, "F checked")
        self.assertNotIn("duplicate_review_deferred", self.events)
        self.assertEqual(review.await_count, 2)

    async def test_stop_only_summarizes_prior_notes_never_claims_success(self):
        notes = Findings()
        write = AsyncMock(side_effect=["FINAL complete", "PARTIAL public"])
        self.assertIsNone(await notes.summarize_stopped(write, Mock(), 3))
        notes.add(1, "public")
        self.assertIsNone(await notes.summarize_stopped(write, Mock(), 3))
        self.assertTrue(
            (await notes.summarize_stopped(write, Mock(), 3)).startswith("PARTIAL ")
        )
        write.assert_awaited_with([("Observation 1", "public")], [])
