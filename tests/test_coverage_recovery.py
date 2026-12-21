import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from PIL import Image

from phonedive.agent import protect
from phonedive.duplex import Frame, run
from phonedive.guard import ProtectedTarget
from phonedive.tracks import Tracks, coverage_counts


def reply(next_goal="查第二家", ledger="来源 1/2，候选 1/3"):
    text = f"DONE 已看首家\nNOW 详情\nOPEN 另一家\nRISK 仅见标价\nWHY 候选不够\nMAP {ledger}\nNEXT {next_goal}"
    return (
        {
            "status": "completed",
            "output": [
                {"type": "message", "content": [{"type": "output_text", "text": text}]}
            ],
        },
        None,
    )


class RecoveryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.events = []
        self.frame = Frame(
            1, time.monotonic(), Image.new("RGB", (300, 600), "white"), "catalog"
        )

        def event(kind, **kw):
            self.events.append((kind, kw))

        self.log = event
        self.d = SimpleNamespace(
            p=SimpleNamespace(package="books"),
            observe=AsyncMock(return_value=self.frame),
            latest=lambda: self.frame,
            settle=AsyncMock(),
            valid=AsyncMock(return_value=True),
            act=AsyncMock(),
        )
        self.tr = Tracks(None, "mock", "compare books", self.d, self.log, early=False)
        self.s = self.tr.strategy
        self.s._query = AsyncMock(return_value=reply())
        self.s.stamp = time.monotonic()
        self.addAsyncCleanup(self.tr.close)
        self.review = AsyncMock(return_value="FINAL checked")
        self.calls = []

    async def play(self, *commands):
        async def actor(image, history, live, request):
            self.calls.append((list(history), request.objective))
            yield commands[len(self.calls) - 1]

        return await run(
            self.d, actor, "duplex", 10, self.log, reviewer=self.review, tracks=self.tr
        )

    def test_target_does_not_mask_verification(self):
        row = {"bounds": (10, 20, 150, 130), "text": "支付"}
        with self.assertRaises(ProtectedTarget):
            protect([row], "T 60 80")
        with self.assertRaisesRegex(RuntimeError, "verification required"):
            protect([row, dict(row, text="安全验证")], "T 60 80")

    async def test_protected_target_replans_then_reobserves(self):
        self.d.act.side_effect = [ProtectedTarget(), True]
        answer = await self.play("T 50 100|uncommitted;", "T 90 100;", "B;", "!;")
        self.assertEqual(answer, "F checked")
        self.assertEqual(
            [c.args[1] for c in self.d.act.await_args_list], ["T 50 100", "B"]
        )
        self.assertIn("查第二家", self.calls[1][1])
        self.assertIn("Withheld", str(self.calls[1][0]))
        self.assertNotIn("uncommitted", str(self.review.await_args))
        self.assertIn("protected_route_veto", dict(self.events))
        self.assertEqual(self.s.activity, {"books": 1})

    async def test_replan_stops_without_usable_decision(self):
        self.s._query.side_effect = RuntimeError("offline")
        self.d.act.side_effect = ProtectedTarget()
        self.assertTrue((await self.play("T 80 95;")).startswith("X "))
        self.d.act.assert_awaited_once()
        self.review.assert_not_called()

    async def test_replan_uses_review_without_retry(self):
        self.s._query.return_value = reply("REVIEW")
        self.d.act.side_effect = ProtectedTarget()
        self.assertEqual(await self.play("T 80 95;"), "F checked")
        self.d.act.assert_awaited_once()
        self.assertEqual(len(self.calls), 1)

    async def test_real_stop_never_replans(self):
        self.d.act.side_effect = RuntimeError("verification required")
        with self.assertRaisesRegex(RuntimeError, "verification"):
            await self.play("T 80 95;")
        self.s._query.assert_not_called()

    async def test_two_missed_preconditions_force_new_plan(self):
        self.d.act.side_effect = [False, False, True]
        self.assertEqual(
            await self.play("T 40 60;", "T 45 64;", "A 1;", "!;"), "F checked"
        )
        self.assertIn("查第二家", self.calls[2][1])
        self.assertIn("replan_result", dict(self.events))

    async def test_local_sheet_commit_advances_planner_only(self):
        self.assertIsNone(self.tr.turn)
        self.tr.commit(
            self.frame,
            [("T 10 40", "item"), ("B", "Detail screenshot saved for analyst")],
        )
        self.assertEqual(self.s.frames[-1], ("books", self.frame))
        self.assertEqual(self.s.steps[-1], (self.frame.seq, 2))
        self.assertEqual(self.tr.journal, [])
        self.assertFalse(self.s.ready_for_review())

    async def test_stale_stop_overrides_redirect(self):
        self.s.redirect("blocked")
        self.s._query.return_value = reply("STOP")
        await self.s.plan(0, self.s.clock(), [], "books")
        self.assertTrue(self.s.halted)
        self.assertFalse(await self.s.refresh([], "books", self.frame, ""))
        self.s._query.assert_awaited_once()

    async def test_stall_is_advisory_and_cannot_complete(self):
        self.assertEqual(coverage_counts("稿 2/3 图1/2 0/0 7/2"), ((2, 3), (1, 2)))
        for _ in range(3):
            await self.s.plan(self.s.revision, self.s.clock(), [], "books")
        self.assertEqual(self.s.unchanged_plans, 2)
        self.assertIn("independent gap", self.s.progress)
        self.s._query.return_value = reply(ledger="来源 2/2，候选 3/3")
        await self.s.plan(self.s.revision, self.s.clock(), [], "books")
        self.assertEqual(self.s.unchanged_plans, 0)
        self.assertFalse(self.s.ready_for_review())
        self.assertFalse(self.s.halted)

    async def test_delayed_map_is_only_a_review_hint(self):
        self.s.advance()
        await self.s.plan(0, self.s.clock(), [], "books")
        self.assertIn("Earlier snapshot", self.s.review_checklist("books"))
        self.assertFalse(self.s.ready_for_review())
        self.assertEqual(self.s.progress, "")
        self.assertEqual(self.s.coverage, "")
        self.assertFalse(self.s.review_checklist("other"))
        self.s.redirect("blocked")
        self.assertFalse(self.s.review_checklist("books"))

    async def test_lagged_checklist_expires_and_cannot_replace_current(self):
        self.s.advance()
        await self.s.plan(0, self.s.clock(), [], "books")
        for _ in range(3):
            self.s.advance()
        self.assertFalse(self.s.review_checklist("books"))
        await self.s.plan(self.s.revision, self.s.clock(), [], "books")
        self.s.advance()
        self.s._query.return_value = reply(ledger="everything 3/3")
        await self.s.plan(self.s.revision - 1, self.s.clock(), [], "books")
        self.assertNotIn("everything", self.s.review_checklist("books"))
        self.s.halted = True
        self.assertFalse(self.s.review_checklist("books"))

    async def test_old_plan_cannot_clear_coverage_on_redirection(self):
        await self.s.plan(0, self.s.clock(), [], "books")
        self.s.redirect("Protected target")
        self.s._query.return_value = reply("REVIEW", "全部 2/2")
        await self.s.plan(0, self.s.clock(), [], "books")
        self.assertFalse(self.s.ready_for_review())
        self.assertIn("1/2", self.s.coverage)
        self.assertFalse(self.s.phase("books")[0])

    async def test_repeat_guard_keeps_its_memory_during_replan(self):
        self.d.act.return_value = True
        await self.play("N;", "N;", "N;")
        self.d.act.assert_awaited_once()
        self.assertIn("replan_result", dict(self.events))
        self.assertEqual(sum(k == "repeat_block" for k, v in self.events), 2)

    async def test_different_window_only_after_exit(self):
        from dataclasses import replace

        other = replace(self.frame, seq=22, window="other")
        self.d.act.side_effect = [ProtectedTarget(), True, True]
        self.d.observe.side_effect = [
            self.frame,
            self.frame,
            self.frame,
            other,
            other,
            other,
        ]
        self.d.latest = lambda: other if self.d.act.await_count >= 2 else self.frame
        self.assertEqual(
            await self.play("T 80 95;", "B;", "T 89 75;", "!;"), "F checked"
        )
        self.assertEqual(self.d.act.await_count, 3)

    async def test_pace_estimate_cannot_replace_hard_deadline(self):
        self.tr.started = time.monotonic() - 100
        self.tr.budget = (7, 22, time.monotonic() + 35)
        self.s.activity = {"books": 19, "other": 3}
        msg = self.tr.budget_text()
        self.assertIn("Late phase", msg)
        self.assertIn("at most 7 actions", msg)
        self.assertIn("observed pace", msg)


class ReviewHandoffTests(unittest.IsolatedAsyncioTestCase):
    def client(self, *verdicts):
        from unittest.mock import Mock

        client = AsyncMock()
        responses = []
        for v in verdicts:
            r = Mock()
            r.json.return_value = {
                "status": "completed",
                "output": [
                    {"type": "message", "content": [{"type": "output_text", "text": v}]}
                ],
            }
            responses.append(r)
        client.post.side_effect = responses
        return client

    async def test_ledger_never_becomes_evidence(self):
        import json

        from phonedive.review import checked_synthesis

        client = self.client("OK", "FINAL done")
        seen = []
        await checked_synthesis(
            client,
            "m",
            "compare books",
            [("Withheld", "Protected target. discard"), ("B", "fact")],
            "ready",
            [],
            deliberate=True,
            controller=True,
            checklist="authors 2/3",
            event=lambda name, **kw: seen.append(name),
        )
        self.assertIn("coverage_handoff", seen)
        self.assertEqual(client.post.await_count, 2)
        for call in client.post.await_args_list:
            data = json.loads(call.kwargs["json"]["input"])
            self.assertEqual(data["observations"], ["fact"])
            self.assertEqual(data["unverified_checklist"], "authors 2/3")
            self.assertTrue(data["protected_route_seen"])

    async def test_audit_veto_cannot_leak_details_or_start_synthesis(self):
        from phonedive.review import checked_synthesis

        for verdict, reason in [
            ("STOP RISK", "RISK"),
            ("STOP private text", "UNSPECIFIED"),
            ("STOP", "UNSPECIFIED"),
        ]:
            client = self.client(verdict)
            events = []
            result = await checked_synthesis(
                client,
                "m",
                "compare",
                [],
                "",
                [],
                deliberate=True,
                controller=True,
                checklist="all 3/3",
                event=lambda name, events=events, **kw: events.append((name, kw)),
            )
            self.assertEqual(result, "STOP")
            self.assertEqual(client.post.await_count, 1)
            self.assertIn(("audit_veto", {"category": reason}), events)
            self.assertNotIn("private text", str(events))

    async def test_terminal_notes_only_have_no_planner_context(self):
        from phonedive.review import check_answer

        client = self.client("PARTIAL limited")
        await check_answer(
            client,
            "m",
            "compare",
            [("B", "fact")],
            "",
            synthesize=True,
            closeout=True,
            controller=True,
            checklist="unverified item",
        )
        request = client.post.await_args.kwargs["json"]
        self.assertNotIn("unverified item", request["input"])
        self.assertIn("preference order", request["instructions"])
