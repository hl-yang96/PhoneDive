import asyncio
import unittest
from unittest.mock import Mock, patch

from phonedive.review import checked_synthesis


class ReviewOverlapTests(unittest.IsolatedAsyncioTestCase):
    async def review(self, **kw):
        return await checked_synthesis(
            None,
            "model",
            "goal",
            [],
            kw.get("answer", "ready"),
            [object()] * kw.get("size", 2),
            deliberate=True,
            controller=True,
            event=Mock(),
            stream_final=True,
            overlap=kw.get("handoff", True),
            overlap_long=kw.get("long", False),
            parallel_audit=kw.get("parallel", False),
            checklist=kw.get("checklist", ""),
        )

    async def test_both_lanes_agree_before_publication(self):
        for audit, draft, expected in [
            ("OK", "FINAL checked", "FINAL checked"),
            ("MORE source", "FINAL checked", "MORE source"),
            ("MORE source", "STOP", "STOP"),
            ("OK", "MORE incomplete", "MORE incomplete"),
            ("OK", "STOP", "STOP"),
        ]:
            written = asyncio.Event()
            release = asyncio.Event()

            async def check(
                *args,
                written=written,
                release=release,
                decision=audit,
                draft=draft,
                **kw,
            ):
                if kw.get("audit"):
                    await release.wait()
                    return decision
                written.set()
                return draft

            with patch("phonedive.review.check_answer", new=check):
                task = asyncio.create_task(self.review())
                await asyncio.wait_for(written.wait(), 1)
                self.assertFalse(task.done())
                release.set()
                self.assertEqual(await task, expected)

    async def test_stop_cancel_and_audit_failure_drain_writer(self):
        for mode in ("STOP", "LOGIN", "MORE evidence", "cancel", "error"):
            started, closed = asyncio.Event(), asyncio.Event()

            async def check(*args, started=started, closed=closed, mode=mode, **kw):
                if kw.get("audit"):
                    await started.wait()
                    if mode == "error":
                        raise RuntimeError("audit")
                    if mode == "cancel":
                        await asyncio.Future()
                    return mode
                try:
                    started.set()
                    await asyncio.Future()
                finally:
                    closed.set()

            with patch("phonedive.review.check_answer", new=check):
                task = asyncio.create_task(self.review())
                await asyncio.wait_for(started.wait(), 1)
                if mode == "cancel":
                    task.cancel()
                    with self.assertRaises(asyncio.CancelledError):
                        await task
                elif mode == "error":
                    with self.assertRaises(RuntimeError):
                        await task
                else:
                    self.assertEqual(await asyncio.wait_for(task, 1), mode)
                self.assertTrue(closed.is_set())

    async def test_no_speculation_on_large_sets_or_actor_prose(self):
        for kw in ({"size": 1}, {"size": 7}, {"answer": "draft"}):
            with patch(
                "phonedive.review.check_answer", return_value="MORE gap"
            ) as check:
                self.assertEqual(await self.review(**kw), "MORE gap")
                check.assert_awaited_once()
                self.assertTrue(check.await_args.kwargs["audit"])

    async def test_long_review_requires_checklist_and_audit(self):
        for size, coverage, parallel, expect in [
            (1, "", True, False),
            (3, "", True, True),
            (6, "plan", False, False),
            (16, "options 2/2", False, True),
            (8, "", True, True),
            (17, "", True, False),
            (16, "", False, False),
            (17, "options 2/2", False, False),
        ]:
            started = asyncio.Event()

            async def check(*args, started=started, **kw):
                if kw.get("audit"):
                    await asyncio.sleep(0)
                    return "MORE verify"
                started.set()
                return "FINAL draft"

            with patch("phonedive.review.check_answer", new=check):
                answer = await self.review(
                    size=size,
                    long=True,
                    checklist=coverage,
                    parallel=parallel,
                    handoff=False,
                )
            self.assertEqual(answer, "MORE verify")
            self.assertEqual(started.is_set(), expect)
