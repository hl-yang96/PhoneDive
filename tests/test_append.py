"""Regression tests for short spoken tasks. No phone or API credentials required."""

import asyncio
import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from PIL import Image

from phonedive.bailian import DEEPSEEK, Flash
from phonedive.duplex import Frame
from phonedive.review import _image
from phonedive.speech_run import Request, image_block
from phonedive.tracks import Strategy, Tracks


def frame(i):
    return Frame(i, 0, Image.new("RGB", (48, 96), (i * 8 % 256, i, 0)), "list")


def pictures(messages):
    return [
        block
        for m in messages
        if m["role"] == "user"
        for block in m["content"]
        if block["type"] in ("input_image", "image_url")
    ]


def chat():
    return SimpleNamespace(complete_messages=AsyncMock(return_value="W"))


class AppendTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.r = Request(SimpleNamespace(cart=None, terra=False), Mock())
        self.r.fast, self.r.slow = chat(), chat()

    async def test_catalog_stage_has_no_domain_prompt_and_first_app_turn_appends_it(
        self,
    ):
        r = self.r
        await r.propose(-1, "已安装且允许启动", image_block(frame(0), []))
        before = json.dumps(r.actor_history, ensure_ascii=False)
        self.assertNotIn("影院", before)
        for i in range(10):
            await r.propose(i, "浏览", image_block(frame(i + 1), []))
        self.assertEqual(json.dumps(r.actor_history[:3], ensure_ascii=False), before)
        for view in [r.actor_history, r.fast.complete_messages.await_args.args[0]]:
            self.assertEqual(str(view).count("应用内操作规则："), 1)

    async def test_home_wait_finish_revision_and_more_than_15_frames(self):
        r = self.r
        r.text = "帮我打开应用"
        sent = []
        planned = []
        for i in range(22):
            if i == 3:
                r.text = "帮我打开应用，找首屏的电影"
            r.fast.complete_messages.return_value = ["W", "F", "N"][i % 3]
            await r.propose(i - 1, "最新指令", image_block(frame(i), []))
            sent.append(json.dumps(r.fast.complete_messages.await_args.args[0]))
            r.record("未执行" + str(i))
            if i % 4 == 0:
                await r.plan()
                planned.append(json.dumps(r.slow.complete_messages.await_args.args[0]))
        r.done = True
        r.slow.complete_messages.return_value = "+请再查票价"
        self.assertFalse(await r.answer())
        planned.append(json.dumps(r.slow.complete_messages.await_args.args[0]))
        await r.propose(22, r.handoff, image_block(frame(21), []))
        sent.append(json.dumps(r.fast.complete_messages.await_args.args[0]))
        for lane in (sent, planned):
            previous = []
            for snapshot in lane:
                messages = json.loads(snapshot)
                self.assertEqual(messages[: len(previous)], previous)
                previous = messages
            self.assertEqual(len(pictures(previous)), 22)
            self.assertIn("未执行21", str(previous))
        self.assertIn("请再查票价", str(r.actor_history[-2]))
        self.assertIn("沿用上图", str(r.actor_history[-2]))
        self.assertIn("终审。", str(r.planner_history[-2]))

    async def test_inflight_planning_revision_never_overwrites_new_goal(self):
        r = self.r
        started, release = asyncio.Event(), asyncio.Event()

        async def delay(*args):
            started.set()
            await release.wait()
            return "已过期建议"

        r.slow.complete_messages.side_effect = delay
        r.text = "看电影"
        await r.propose(0, "", image_block(frame(0), []))
        job = asyncio.create_task(r.plan())
        await started.wait()
        r.text = "改看航班"
        r.record("未派发旧提议")
        await r.propose(1, "", image_block(frame(1), []))
        release.set()
        self.assertEqual(await job, "")
        self.assertFalse(r.guide)
        r.slow.complete_messages.side_effect = None
        await r.plan()
        before, after = [c.args[0] for c in r.slow.complete_messages.await_args_list]
        self.assertEqual(after[: len(before)], before)
        self.assertIn("已过期建议", str(after[-2]))
        self.assertIn("未派发旧提议", str(after[-1]))
        self.assertEqual(len(pictures(after)), 2)

    async def test_additive_asr_keeps_advice_as_background(self):
        r = self.r
        r.text = "查看附近场次"

        async def delay(*args):
            r.text += "，还有票价"
            return "查到了两场"

        r.slow.complete_messages.side_effect = delay
        await r.plan()
        self.assertIn("查到了两场", r.guide)
        self.assertIn("后续条件优先", r.guide)

    async def test_cancelled_planning_retains_exact_input_once(self):
        r = self.r
        await r.propose(0, "", image_block(frame(0), []))
        r.slow.complete_messages.side_effect = asyncio.CancelledError()
        with self.assertRaises(asyncio.CancelledError):
            await r.plan()
        before = r.slow.complete_messages.await_args.args[0]
        r.slow.complete_messages.side_effect = None
        r.record("新证据")
        await r.plan(True)
        after = r.slow.complete_messages.await_args.args[0]
        self.assertEqual(after[:-1], before)
        self.assertEqual(len(pictures(after)), 1)
        self.assertIn("新证据", str(after[-1]))

    async def test_responses_review_keeps_planner_instructions_and_messages(self):
        r = self.r
        r.args.terra = True
        reply = Mock()
        reply.json.return_value = {
            "output": [{"content": [{"type": "output_text", "text": "查场次"}]}]
        }
        r.terra = SimpleNamespace(post=AsyncMock(return_value=reply))
        for i in range(2):
            await r.propose(i, "", image_block(frame(i), []))
            await r.plan(final=bool(i))
        a, b = [c.kwargs["json"] for c in r.terra.post.await_args_list]
        self.assertEqual(a["instructions"], b["instructions"])
        self.assertEqual(a["input"], b["input"][:-2])
        self.assertEqual(b["input"][-2], {"role": "assistant", "content": "查场次"})
        self.assertEqual(len(pictures(b["input"])), 2)

    async def test_studio_default_commit_review_and_resume(self):
        driver = SimpleNamespace(p=SimpleNamespace(package="one"))
        for use_flash in [False, True]:
            actor = None
            if use_flash:
                actor = Flash("https://api.deepseek.com", "test", DEEPSEEK, Mock())
                actor.complete_messages = AsyncMock()
            tr = Tracks(
                None, "model", "goal", driver, Mock(), slow=False, continuation=actor
            )
            self.addAsyncCleanup(tr.close)
            h, previous = [], []
            for i in range(12):
                f = frame(i)
                req = tr.turn = tr.request(f, h)
                body = {"input": [{"content": [{}, _image(f.image)]}]}
                req.prepare(body, "goal", h)
                if actor:
                    actor.complete_messages.return_value = (
                        "!;" if i == 5 else "T 500 250;"
                    )
                    command = await anext(actor.tokens(body, req, h))
                    messages = actor.complete_messages.await_args.args[0]
                else:
                    messages = body["input"]
                    command = "!;" if i == 5 else "T 24 24;"
                self.assertEqual(messages[: len(previous)], previous)
                self.assertEqual(len(pictures(messages)), i + 1)
                if i == 6:
                    self.assertIn("MORE price", str(messages[-1]))
                    self.assertEqual(messages[-2]["content"], "!;")
                if i == 1 and actor:
                    self.assertEqual(messages[-2]["content"], "T 500 250;")
                previous = json.loads(json.dumps(messages))
                if i == 5:
                    tr.retain_observation(f, h, "!;")
                    h.append(("review", "MORE price"))
                else:
                    h.append((command[:-1], ""))
                    tr.commit(f, h)

    async def test_http_planner_replays_prefix_across_app_switch(self):
        client = Mock()
        result = Mock()
        result.json.return_value = {
            "status": "completed",
            "output": [
                {
                    "type": "message",
                    "content": [
                        {
                            "type": "output_text",
                            "text": "DONE checked\nNOW list\nOPEN price\nNEXT Compare offers",
                        }
                    ],
                }
            ],
        }
        client.post = AsyncMock(return_value=result)
        s = Strategy(client, "model", "goal", Mock(), lambda: 0)
        self.addAsyncCleanup(s.close)
        history = []
        for i in range(6):
            f = frame(i)
            await s.plan(i, 0, history, str(i), [(str(i), f)])
            history.append(("N", str(i)))
            s.advance(boundary=True)
        old = []
        for i, call in enumerate(client.post.await_args_list):
            new = call.kwargs["json"]["input"]
            self.assertEqual(new[: len(old)], old)
            self.assertEqual(len(pictures(new)), i + 1)
            if i:
                self.assertEqual(
                    json.loads(new[-1]["content"][0]["text"])["new_records"],
                    [["N", str(i - 1)]],
                )
            old = new
