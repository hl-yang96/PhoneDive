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
