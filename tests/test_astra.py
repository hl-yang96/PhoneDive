import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from phonedive.astra import AstraSession
from phonedive.native_session import message


class AstraTransportTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.c = AstraSession("dummy", lambda *a, **k: None)
        self.addAsyncCleanup(self.c.close)
        self.actor = self.c.links["actor"] = AsyncMock()
        self.planner = self.c.links["planner"] = AsyncMock()
        self.initial = [{"role": "system", "content": "rules"}, message("start")]
        self.c.complete_messages = AsyncMock(return_value="fallback")

    async def send(self, history, serial, lane="actor"):
        channel = (
            "planner" if lane == "review" and "planner" not in self.c.busy else lane
        )
        link = self.c.links[channel]
        link.receive.side_effect = [
            {"type": "response.output_text.delta", "delta": "W"},
            {
                "type": "response.completed",
                "response": {"id": str(serial), "status": "completed"},
            },
        ]
        self.assertEqual(await self.c.complete_lane(history, serial, lane, 350), "W")
        return link.send.await_args.args[0]

    async def test_native_model_routing(self):
        for name, model, effort in (
            ("terra", "gpt-6.1-terra", "none"),
            ("sol", "gpt-6.2-sol", "low"),
            ("astra", "gpt-6.3-astra", "low"),
        ):
            client = AstraSession("dummy", lambda *a, **k: None, engine=name)
            self.addAsyncCleanup(client.close)
            body = client.body(self.initial, 350)
            self.assertEqual(
                (body["model"], body["reasoning"]["effort"]), (model, effort)
            )
            self.assertNotIn("service_tier", body)

    async def test_append_then_compaction(self):
        first = await self.send(self.initial, 1)
        self.assertNotIn("previous_response_id", first)
        self.assertFalse(first["store"])
        from phonedive.gpt_live import convert

        with patch("phonedive.gpt_live.convert", wraps=convert) as encode:
            second = await self.send(self.initial + [message("next")], 2)
            encode.assert_called_once_with([self.initial[0], message("next")])
        self.assertEqual(second["previous_response_id"], "1")
        self.assertEqual(len(second["input"]), 1)
        third = await self.send([self.initial[0], message("new history")], 3)
        self.assertNotIn("previous_response_id", third)

    async def test_separate_plan(self):
        await self.send(self.initial, 1)
        plan = await self.send(self.initial + [message("plan")], 2, "planner")
        self.assertNotIn("previous_response_id", plan)
        self.assertIn("plan", plan["instructions"])
        body = await self.send(self.initial + [message("updated")], 3)
        self.assertEqual(body["previous_response_id"], "1")

    async def test_no_replay_after_partial_output(self):
        await self.send(self.initial, 1)
        self.actor.receive.side_effect = [
            {"type": "response.output_text.delta", "delta": "T 123"},
            OSError(),
        ]
        with self.assertRaises(OSError):
            await self.c.complete_lane(
                self.initial + [message("next")], 2, "actor", 350
            )
        self.c.complete_messages.assert_not_called()
        self.assertNotIn("actor", self.c.parents)

    async def test_failure_before_output_recovers_full_input(self):
        await self.send(self.initial, 1)
        self.actor.receive.side_effect = OSError()
        history = self.initial + [message("new")]
        self.assertEqual(
            await self.c.complete_lane(history, 2, "actor", 350), "fallback"
        )
        self.c.complete_messages.assert_awaited_once_with(history, 2, max_tokens=350)
        self.assertNotIn("actor", self.c.parents)

    async def test_review_borrows_idle_planner_only_for_matching_history(self):
        await self.send(self.initial + [message("plan")], 1, "planner")
        history = [
            {"role": "system", "content": "review"},
            *self.initial[1:],
            message("check"),
        ]
        body = await self.send(history, 2, "review")
        self.assertEqual(body["previous_response_id"], "1")
        self.assertIn("review", body["instructions"])
        self.assertEqual(len(body["input"]), 1)
        self.assertNotIn("planner", self.c.parents)
        self.c.busy.add("planner")
        self.c.busy.add("review")
        result = await self.c.complete_lane(history, 3, "review", 100)
        self.assertEqual(result, "fallback")
        self.c.complete_messages.assert_awaited_once()

    async def test_native_review_keeps_planning_prefix_and_switches_in_tail(self):
        from phonedive.native_session import PLAN_STEP, SHARED_PLANNER, Conversation

        c = Conversation(None, lambda *a, **kw: None, None, engine="terra", delta=True)
        c.mem.add("早期要求")
        plan = await self.send(
            c.mem.wire(SHARED_PLANNER, False) + [message(PLAN_STEP)], 1, "planner"
        )
        c.mem.add("当前观察")
        check = await self.send(c.review_messages("F"), 2, "review")
        self.assertEqual(check["instructions"], plan["instructions"])
        self.assertEqual(check["previous_response_id"], "1")
        self.assertEqual(check["input"][0]["content"][0]["text"], "当前观察")
        self.assertIn("最终核对请求", check["input"][-1]["content"][0]["text"])
        self.assertNotIn("planner", self.c.parents)
        await c.close()

    async def test_busy_planner_uses_independent_socket_without_losing_parent(self):
        await self.send(self.initial + [message("plan")], 1, "planner")
        parent = self.c.parents["planner"]
        self.c.busy.add("planner")
        review = self.c.links["review"] = AsyncMock()
        history = self.initial + [message("verify")]
        body = await self.send(history, 2, "review")
        expected = self.c.body(history, 350)
        expected.pop("stream")
        self.assertEqual(body, dict(expected, type="response.create"))
        self.assertEqual(self.c.parents["planner"], parent)
        self.assertNotIn("review", self.c.parents)
        self.assertEqual(self.c.busy, {"planner"})
        review.receive.side_effect = OSError()
        self.assertEqual(
            await self.c.complete_lane(history, 3, "review", 350), "fallback"
        )
        self.c.complete_messages.assert_awaited_once_with(history, 3, max_tokens=350)
        self.assertEqual(self.c.parents["planner"], parent)

    async def test_early_command_drains_usage_and_reuses_only_completed_parent(self):
        from phonedive.native_session import Conversation

        c = Conversation(None, lambda *a, **k: None, None, engine="terra", delta=True)
        self.c.early = True
        c.client = self.c
        self.c.emit = c.provider
        events = asyncio.Queue()
        self.actor.receive.side_effect = events.get
        for delta in ("T 123", " 345 名称", ";"):
            events.put_nowait({"type": "response.output_text.delta", "delta": delta})
        reply = await asyncio.wait_for(c.request(self.initial, "actor"), 1)
        self.assertEqual(reply, "T 123 345 名称;")
        self.assertEqual(c.draining, {1})
        self.assertNotIn("actor", self.c.parents)
        task = asyncio.create_task(c.request(self.initial + [message("new")], "actor"))
        await asyncio.sleep(0)
        self.assertEqual(self.actor.send.await_count, 1)
        events.put_nowait(
            {
                "type": "response.completed",
                "response": {
                    "status": "completed",
                    "id": "p1",
                    "usage": {"input_tokens": 24501},
                },
            }
        )
        events.put_nowait({"type": "response.output_text.delta", "delta": "W"})
        events.put_nowait(
            {
                "type": "response.completed",
                "response": {"status": "completed", "id": "p2"},
            }
        )
        self.assertEqual(await asyncio.wait_for(task, 1), "W")
        self.assertEqual(
            self.actor.send.await_args.args[0]["previous_response_id"], "p1"
        )
        self.assertEqual(c.mem.measured, 24501)
        self.assertFalse(c.draining or c.epochs)

    async def test_lost_or_extra_command_tail_does_not_repeat_or_continue(self):
        self.c.early = True
        for bad in (
            OSError(),
            {"type": "response.output_text.delta", "delta": "T 3 4 second;"},
        ):
            self.actor.receive.side_effect = [
                {"type": "response.output_text.delta", "delta": "B;"},
                bad,
                {
                    "type": "response.completed",
                    "response": {"status": "completed", "id": "bad"},
                },
            ]
            self.assertEqual(
                await self.c.complete_lane(self.initial, 1, "actor", 100), "B;"
            )
            await self.c.tail
            self.assertNotIn("actor", self.c.parents)
        self.assertEqual(self.actor.reset.await_count, 2)
        self.c.complete_messages.assert_not_awaited()

    async def test_unterminated_or_free_text_is_not_an_early_action(self):
        self.c.early = True
        for line in ("T 123 22", "T 12;", "F 核实;", "I hello;", "D 10 20 详情;"):
            self.actor.receive.side_effect = [
                {"type": "response.output_text.delta", "delta": line},
                {"type": "response.failed"},
            ]
            with self.assertRaises(RuntimeError):
                await self.c.complete_lane(self.initial, 1, "actor", 100)
            self.assertIsNone(self.c.tail)
        self.c.complete_messages.assert_not_awaited()

    async def test_multiple_proposals_in_single_delta_are_rejected(self):
        self.c.early = True
        self.actor.receive.side_effect = [
            {"type": "response.output_text.delta", "delta": "T 12 14 选项; B;"},
            {
                "type": "response.completed",
                "response": {"status": "completed", "id": "x"},
            },
        ]
        with self.assertRaisesRegex(RuntimeError, "Multiple proposals"):
            await self.c.complete_lane(self.initial, 1, "actor", 100)
        self.assertIsNone(self.c.tail)
        self.c.complete_messages.assert_not_awaited()

    async def start_visual_plan(self):
        self.events = []
        self.c.emit = lambda name, **kw: self.events.append((name, kw))
        self.frames = self.initial + [
            message("screen", {"type": "image_url", "image_url": {"url": "x" * 524288}})
        ]
        self.check = self.frames + [message("check")]
        self.review = self.c.links["review"] = AsyncMock()
        self.outbox = asyncio.Queue()
        self.planner.receive.side_effect = self.outbox.get
        plan = asyncio.create_task(
            self.c.complete_lane(self.frames + [message("plan")], 1, "planner", 350)
        )
        await asyncio.sleep(0)
        self.assertIn("planner", self.c.busy)
        return plan

    def respond(self, serial):
        self.outbox.put_nowait({"type": "response.output_text.delta", "delta": "ok"})
        self.outbox.put_nowait(
            {
                "type": "response.completed",
                "response": {"id": str(serial), "status": "completed"},
            }
        )

    async def test_review_can_continue_inflight_visual_prefix(self):
        plan = await self.start_visual_plan()
        check = asyncio.create_task(self.c.complete_lane(self.check, 2, "review", 350))
        await asyncio.sleep(0)
        self.review.send.assert_not_awaited()
        self.respond(1)
        self.respond(2)
        self.assertEqual(await plan, "ok")
        self.assertEqual(await asyncio.wait_for(check, 1), "ok")
        body = self.planner.send.await_args.args[0]
        self.assertEqual(body["previous_response_id"], "1")
        self.assertEqual(len(body["input"]), 1)
        self.assertTrue(
            any(n == "review_prefix_wait" and k["ready"] for n, k in self.events)
        )
        self.assertIsNone(self.c.pending_plan)

    async def test_review_timeout_preserves_planner(self):
        plan = await self.start_visual_plan()
        self.c.review_grace = 0.001
        body = await self.send(self.check, 2, "review")
        self.assertNotIn("previous_response_id", body)
        self.assertEqual(len(body["input"]), 3)
        self.assertTrue(
            any(n == "review_prefix_wait" and not k["ready"] for n, k in self.events)
        )
        self.respond(1)
        self.assertEqual(await plan, "ok")
        self.assertEqual(self.c.parents["planner"][0], "1")

    async def test_cancel_wait_does_not_interrupt_plan(self):
        plan = await self.start_visual_plan()
        check = asyncio.create_task(self.c.complete_lane(self.check, 2, "review", 350))
        await asyncio.sleep(0)
        check.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await check
        self.review.send.assert_not_awaited()
        self.respond(1)
        self.assertEqual(await plan, "ok")

    async def test_mismatched_or_small_prefix_never_waits(self):
        plan = await self.start_visual_plan()
        await self.send(
            self.initial + [message("different"), message("verify")], 2, "review"
        )
        self.c.min_saved_bytes = 1000000
        await self.send(self.check, 3, "review")
        self.assertFalse(any(n == "review_prefix_wait" for n, _ in self.events))
        self.assertEqual(self.review.send.await_count, 2)
        self.respond(1)
        self.assertEqual(await plan, "ok")
