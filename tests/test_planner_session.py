import json
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from PIL import Image

from phonedive.continuation import PlannerContinuation
from phonedive.duplex import Frame
from phonedive.tracks import Strategy


def answer(rid, hint="compare offers"):
    text = f"DONE checked\nNOW list\nOPEN details\nNEXT {hint}"
    return {
        "id": rid,
        "status": "completed",
        "usage": {"input_tokens": 2500, "output_tokens": 45},
        "output": [
            {"type": "message", "content": [{"type": "output_text", "text": text}]}
        ],
    }


def turn(rid, hint="compare offers"):
    return [
        json.dumps({"type": "response.output_text.delta", "delta": "DONE"}),
        json.dumps({"type": "response.completed", "response": answer(rid, hint)}),
    ]


def frame(seq, color=0):
    return Frame(seq, 0, Image.new("RGB", (24, 48), color), "app/view")


class PlannerSessionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.now = 0
        self.socket = AsyncMock()
        self.http = []

        def handle(req):
            self.http.append(json.loads(req.content))
            return httpx.Response(200, json=answer("http"))

        self.client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
        op = patch(
            "phonedive.continuation.connect", new=AsyncMock(return_value=self.socket)
        )
        op.start()
        self.addCleanup(op.stop)
        self.events = []

        def log(name, **kw):
            self.events.append((name, kw))

        self.s = Strategy(
            self.client,
            "model",
            "goal",
            log,
            lambda: self.now,
            continuation=PlannerContinuation("test", log),
        )

    async def asyncTearDown(self):
        await self.s.close()
        await self.client.aclose()

    async def tick(self, history, cur, app="app"):
        self.s.tick(history, app, cur)
        await self.s.job
        self.now += 8
        return json.loads(self.socket.send.call_args.args[0])

    async def test_incremental_records_frames_and_live_hints(self):
        self.socket.recv.side_effect = [*turn("a"), *turn("b"), *turn("c"), *turn("d")]
        f = frame(1)
        packet = await self.tick([("Display", "moving")], f)
        self.assertNotIn("previous_response_id", packet)
        self.assertIn("goal", str(packet["input"]))
        self.s.remember("app", f, 1)
        history = [("T 4 5", "price")]
        packet = await self.tick(history, frame(2))
        self.assertEqual(packet["previous_response_id"], "a")
        content = packet["input"][0]["content"]
        self.assertEqual(len(content), 1)
        update = json.loads(content[0]["text"])
        self.assertEqual(update["current_unchanged_from_frame"], 1)
        self.assertEqual(update["frame_before_record"], [[1, 1]])
        self.assertEqual(update["new_records"], [["T 4 5", "price"]])
        self.assertNotIn("task", update)
        self.s.remember("app", frame(3, 3), 2)
        packet = await self.tick(history + [("A 1", "")], frame(4), "other")
        content = packet["input"][0]["content"]
        self.assertEqual(
            [x["text"] for x in content[1::2]],
            ["PAST app frame 3", "CURRENT other frame 4"],
        )
        self.assertEqual(json.loads(content[0]["text"])["new_records"], [["A 1", ""]])
        packet = await self.tick([], frame(5))
        self.assertNotIn("previous_response_id", packet)
        self.assertIn("goal", str(packet["input"]))
        self.assertFalse(self.http)

    async def test_partial_never_replays_or_becomes_parent(self):
        self.socket.recv.side_effect = [*turn("a"), turn("b")[0], OSError(), *turn("c")]
        await self.tick([], frame(1))
        await self.tick([], frame(2, 255))
        self.assertIsNone(self.s.cursor)
        self.assertFalse(self.http)
        packet = await self.tick([], frame(3))
        self.assertNotIn("previous_response_id", packet)

    async def test_transport_recovery_uses_full_snapshot(self):
        self.socket.recv.side_effect = [*turn("a"), OSError()]
        await self.tick([], frame(1))
        await self.tick([("B", "available")], frame(2))
        self.assertIsNone(self.s.cursor)
        self.assertEqual(len(self.http), 1)
        body = self.http[0]
        self.assertNotIn("previous_response_id", body)
        self.assertIn("goal", str(body["input"]))
        self.assertIn("available", str(body["input"]))
        self.assertEqual(body["input"][1]["role"], "assistant")
        self.assertIn("compare offers", body["input"][1]["content"])
        self.assertEqual(body["input"][0]["content"][-1]["type"], "input_image")

    async def test_late_objective_only_and_review_freshness(self):
        self.socket.recv.side_effect = [
            *turn("a"),
            *turn("b", "REVIEW：请审阅"),
            *turn("c", "REVIEW：请审阅"),
        ]
        self.s.advance()
        await self.s.plan(0, 0, [], "app", [("app", frame(1))])
        self.assertFalse(self.s.progress)
        self.assertTrue(self.s.phase("app")[0])
        await self.s.plan(0, 0, [], "app", [("app", frame(2))])
        self.assertIsNone(self.s.cursor)
        self.assertFalse(self.s.review)
        await self.tick([], frame(3))
        self.assertTrue(self.s.review)
        self.assertEqual(self.s.peek(), "NEXT REVIEW")
        self.assertFalse(self.s.phase("app")[0])

    async def test_rejected_control_and_stop(self):
        self.socket.recv.side_effect = [
            *turn("a", "REVIEW：T 23 44;"),
            *turn("b", "STOP：风险"),
        ]
        await self.tick([], frame(1))
        self.assertFalse(self.s.review or self.s.cursor)
        await self.tick([], frame(2))
        self.assertTrue(self.s.halted)
        self.assertIsNone(self.s.cursor)

    async def test_long_plan_reaches_snapshot_and_delta(self):
        from phonedive.tracks import Request

        plan = (
            "DONE "
            + "已核对来源和费用。" * 23
            + "\nNOW 正在看第三个候选\nOPEN "
            + "尚缺同条件总价。" * 22
            + "\nRISK 满载容量尚未证实\nWHY 只有一处报价，不能横向比较\nNEXT 补齐另一个平台的总价和费用范围"
        )
        self.assertGreater(len(plan), 440)

        def event(rid, text):
            packet = answer(rid)
            packet["output"][0]["content"][0]["text"] = text
            return json.dumps({"type": "response.completed", "response": packet})

        self.socket.recv.side_effect = [
            event("a", plan),
            event("b", plan),
            event("c", plan.replace("尚未证实", "T 55 49")),
        ]
        sent = await self.tick([], frame(1))
        self.assertEqual(sent["max_output_tokens"], 1500)
        self.assertIn("RISK", sent["instructions"])
        phase, number = self.s.phase("app")
        self.assertEqual(number, 1)
        req = Request(
            frame(2),
            [],
            "app",
            "",
            1,
            self.s.event,
            progress=self.s.progress,
            objective=phase,
        )
        body = {"input": [{"content": [{}]}]}
        req.prepare(body, "task", [])
        parent = Request(frame(1), [], "app", "", 0, self.s.event)
        for prompt in (body["input"], req.increment([], parent)):
            text = prompt[-1]["content"][0]["text"]
            for value in (
                "已核对来源",
                "第三个候选",
                "同条件总价",
                "满载容量",
                "不能横向比较",
                "补齐另一个平台",
            ):
                self.assertIn(value, text)
        self.s.advance()
        repeated = req.increment([], req)[0]["content"][0]["text"]
        self.assertNotIn("满载容量", repeated)
        self.assertIn("same plan", repeated)
        self.s.progress = "newer progress"
        await self.s.plan(0, self.now, [], "app", [("app", frame(3))])
        self.assertEqual(self.s.progress, "newer progress")
        self.assertIn("同条件总价", self.s.phase("app")[0])
        self.assertNotIn("第三个候选", self.s.phase("app")[0])
        await self.s.plan(1, self.now, [], "app", [("app", frame(4))])
        self.assertIsNone(self.s.cursor)
        self.assertEqual(self.events[-1][0], "strategy_invalid")

    async def test_multilingual_labels_do_not_suppress_veto(self):
        def record(outcome):
            packet = answer("id")
            packet["output"][0]["content"][0]["text"] = (
                "DONE：完成\r\nNOW: map\r\nOPEN：路线\r\nNEXT：" + outcome
            )
            return json.dumps({"type": "response.completed", "response": packet})

        self.socket.recv.side_effect = [
            record("核对路线"),
            record("T 102 136;"),
            record("STOP"),
        ]
        await self.tick([], frame(1))
        self.assertIn("核对路线", self.s.phase("app")[0])
        await self.tick([("W", "")], frame(2))
        self.assertEqual(self.events[-1], ("strategy_invalid", {"reason": "delimiter"}))
        await self.tick([("B", "")], frame(3))
        self.assertTrue(self.s.halted)

    async def test_lettered_exit_does_not_become_a_back_command(self):
        self.socket.recv.side_effect = [
            *turn("a", "核对B口和F出口到场馆X厅的时间"),
            *turn("b", "B口 B"),
            *turn("c", "核对B座 T 10 12"),
        ]
        await self.tick([], frame(1))
        self.assertIn("Ｂ口", self.s.phase("app")[0])
        for i in (2, 3):
            await self.tick([("W", "")] * i, frame(i))
            self.assertEqual(
                self.events[-1], ("strategy_invalid", {"reason": "control"})
            )
