import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from phonedive.native_session import Conversation, Journal


class NativeSessionTests(unittest.IsolatedAsyncioTestCase):
    async def test_final_review_uses_live_frame_after_actor_inference(self):
        old={"type":"image_url","image_url":{"url":"old-before-load"}}
        fresh={"type":"image_url","image_url":{"url":"new-selected-date-and-price"}}
        device=SimpleNamespace(review_observation=AsyncMock(return_value=SimpleNamespace(image=fresh)))
        c=Conversation(device,lambda *a,**k:None,None)
        c.mem.add("查询还在刷新",old)
        c.request=AsyncMock(return_value="= 已核对")
        await c.verify("F")
        device.review_observation.assert_awaited_once()
        messages,lane=c.request.call_args.args
        self.assertEqual(lane,"review")
        images=[part for m in messages if isinstance(m["content"],list) for part in m["content"] if part.get("type")=="image_url"]
        self.assertEqual(images[-1],fresh)
        self.assertIn("最终核对现场画面",messages[-2]["content"][0]["text"])
        c.request.assert_awaited_once()  # Reuses the existing review request.

    async def test_unavailable_review_frame_is_explicit_not_old_frame_success(self):
        c=Conversation(SimpleNamespace(review_observation=AsyncMock(return_value=None)),lambda *a,**k:None,None)
        c.request=AsyncMock(return_value="+ 继续观察")
        await c.verify("F")
        messages,_=c.request.call_args.args
        self.assertIn("未能重新获取当前画面",messages[-2]["content"][0]["text"])

    async def test_same_permission_sheet_asks_once_while_transcript_updates(self):
        from phonedive.native_android import Handoff

        events = []
        shot = SimpleNamespace(label="page", anchors=[], image={"type": "image_url"})
        device = SimpleNamespace(
            apps="",
            observe=AsyncMock(
                side_effect=[Handoff("权限"), Handoff("权限"), shot, Handoff("权限")]
            ),
        )
        c = Conversation(device, lambda name, **kw: events.append((name, kw)), None)
        c.client = AsyncMock()
        c.request = AsyncMock(
            side_effect=lambda m, lane: "F" if lane == "actor" else "已核对"
        )
        job = asyncio.create_task(c.run())
        try:
            for i in range(4):
                c.update(str(i), True)
                for _ in range(100):
                    await asyncio.sleep(0)
                    if c.idle:
                        break
                self.assertTrue(c.idle)
            self.assertEqual(
                [
                    e
                    for e, _ in events
                    if e in {"question", "handoff_cleared", "answer"}
                ],
                ["question", "handoff_cleared", "answer", "question"],
            )
            self.assertEqual(
                [v["handoff"] for e, v in events if e == "asr"],
                [False, True, True, False],
            )
        finally:
            job.cancel()
            await asyncio.gather(job, return_exceptions=True)
            await c.close()

    async def test_manual_handoff_reobserves_without_restarting_completed_work(self):
        from phonedive.native_android import Handoff

        events = []
        shot = SimpleNamespace(label="page", anchors=[], image={"type": "image_url"})
        observe = AsyncMock(side_effect=[Handoff("权限"), Handoff("权限"), None, shot])
        c = Conversation(
            SimpleNamespace(apps="", observe=observe),
            lambda name, **kw: events.append(name),
            None,
        )
        c.client = AsyncMock()
        c.request = AsyncMock(
            side_effect=lambda m, lane: "F" if lane == "actor" else "已核对"
        )
        c.wait = AsyncMock()
        job = asyncio.create_task(c.run())
        try:
            c.update("看一下", True)
            for i in range(3):
                if i:
                    c.takeover("鼠标")
                for _ in range(100):
                    await asyncio.sleep(0)
                    if c.idle:
                        break
                self.assertTrue(c.idle)
                if i < 2:
                    c.request.assert_not_called()
                    self.assertEqual(c.pending_handoff, "权限")
            self.assertEqual(events.count("question"), 1)
            self.assertEqual(events.count("answer"), 1)
            self.assertEqual(events.count("handoff_cleared"), 1)
            c.takeover("鼠标")
            self.assertTrue(c.idle)
            c.pending_handoff = "权限"
            c.pause()
            c.takeover("导航")
            self.assertTrue(c.idle)
            self.assertEqual(observe.await_count, 4)
        finally:
            job.cancel()
            await asyncio.gather(job, return_exceptions=True)
            await c.close()

    async def test_two_goals_no_launcher_or_listener_reset(self):
        events = []
        shot = SimpleNamespace(
            label="当前页面", anchors=[], image={"type": "image_url"}
        )
        device = SimpleNamespace(apps="A、B", observe=AsyncMock(return_value=shot))
        c = Conversation(device, lambda name, **kw: events.append(name), None)
        c.client = AsyncMock()
        replies = iter(["F 第一条", "F 第二条"])

        async def reply(msg, lane):
            if lane == "actor":
                return next(replies)
            return "已核实"

        c.request = reply
        for t in ["读一下这个标题", "再读一遍"]:
            c.update(t, True)
            await c.step()
            self.assertTrue(c.idle)
        self.assertEqual(events.count("answer"), 2)
        self.assertEqual(list(c.turns), ["读一下这个标题", "再读一遍"])
        await c.close()

    async def test_handoff_supersedes_inflight_but_append_does_not(self):
        shot = SimpleNamespace(
            label="当前页面", anchors=[], image={"type": "image_url"}
        )
        d = SimpleNamespace(
            apps="",
            observe=AsyncMock(return_value=shot),
            act=AsyncMock(return_value="已派发"),
        )
        c = Conversation(d, lambda *a, **kw: None, None)
        c.client = AsyncMock()
        for human in [False, True]:

            async def reply(msg, lane, hand=human):
                if lane == "actor":
                    if hand:
                        c.takeover("鼠标")
                    else:
                        c.update("打开目标，看看信息", True)
                return "T 120 250 打开"

            c.request = reply
            c.update("打开目标", False)
            await c.step()
        self.assertEqual(d.act.await_count, 1)
        await c.close()

    async def test_compaction_keeps_inflight_changes_and_early_memory(self):
        log = Journal()
        for n in range(16):
            log.add(str(n), {"type": "image_url", "n": n})
        log.usage(0, 25000)
        orig = log.wire("prompt", False)
        log.maintain(AsyncMock(return_value="开头的价格 38"))
        log.add("改口")
        await log.job
        new = log.wire("prompt", False)
        self.assertEqual(
            new[2]["content"][0]["text"],
            "历史摘要，屏幕可能已变化，仅作资料 开头的价格 38",
        )
        self.assertEqual(new[-1]["content"][0]["text"], "改口")
        self.assertIs(new[1], orig[1])
        self.assertEqual(new[3:-1], orig[11:])
        self.assertEqual(len(orig), 17)

    async def test_voice_runs_across_minute_and_sentence_end(self):
        held = asyncio.Event()

        class Stream:
            async def listen(self, finish, *, live):
                if not live:
                    raise AssertionError()
                yield "ready", "", 0
                yield "final", "第一句", 1
                yield "partial", "第二", 62
                yield "final", "第二句", 64
                held.set()
                await asyncio.Event().wait()

        c = Conversation(None, lambda *a, **kw: None, None)
        job = asyncio.create_task(c.listen(Stream))
        await asyncio.wait_for(held.wait(), 1)
        self.assertEqual(list(c.turns), ["第一句", "第二句"])
        self.assertFalse(job.done())
        job.cancel()
        await asyncio.gather(job, return_exceptions=True)

    async def test_failed_summary_retains_images_and_emits_diagnostic(self):
        events = []
        journal = Journal(emit=lambda kind, **kw: events.append(kind))
        for n in range(16):
            journal.add(str(n), {"type": "image_url", "n": n})
        journal.usage(0, 25000)
        before = journal.wire("rules", False)
        journal.maintain(AsyncMock(side_effect=ValueError("incomplete stream")))
        await journal.job
        self.assertEqual(journal.wire("rules", False), before)
        self.assertEqual(events, ["compressing", "compression_failed"])

    async def test_no_images_lost_before_summary_commit(self):
        journal = Journal()
        for n in range(12):
            journal.add(str(n), {"type": "image_url", "n": n})
        screen_ids = [m["content"][1]["n"] for m in journal.wire("rules", True)[1:]]
        self.assertEqual(screen_ids, list(range(12)))

    async def test_new_speech_does_not_queue_behind_obsolete_review(self):
        events = []
        started = asyncio.Event()
        shot = SimpleNamespace(
            label="当前页面", anchors=[], image={"type": "image_url"}
        )
        device = SimpleNamespace(apps="", observe=AsyncMock(return_value=shot))
        c = Conversation(device, lambda k, **kw: events.append(k), None)
        c.client = AsyncMock()

        async def dispatch(ms, lane):
            if lane == "review":
                started.set()
                await asyncio.Event().wait()
            return "F"

        c.request = dispatch
        c.update("查一下", True)
        job = asyncio.create_task(c.step())
        await asyncio.wait_for(started.wait(), 1)
        c.update("换一个", False)
        await asyncio.wait_for(job, 0.5)
        self.assertIn("review_interrupted", events)
        self.assertNotIn("answer", events)
        self.assertFalse(c.idle)
        await c.close()

    async def test_early_constraints_survive_asr_sentence_splits(self):
        shot = SimpleNamespace(label="页面", anchors=[], image={"type": "image_url"})
        d = SimpleNamespace(apps="", observe=AsyncMock(return_value=shot))
        c = Conversation(d, lambda *a, **kw: None, None)
        c.client = AsyncMock()
        calls = []

        async def reply(msg, lane):
            if lane == "actor":
                calls.append(msg[-1]["content"][0]["text"])
            return "W"

        c.request = reply
        for n in range(9):
            c.update(f"补充条件{n}", True)
        await c.step()
        self.assertIn("补充条件0", calls[0])
        self.assertIn("补充条件8", calls[0])
        await c.close()

    async def test_wait_after_final_transcript_is_reviewed(self):
        shot = SimpleNamespace(label="页面", anchors=[], image={"type": "image_url"})
        d = SimpleNamespace(apps="", observe=AsyncMock(return_value=shot))
        c = Conversation(d, lambda *a, **kw: None, None)
        c.client = AsyncMock()

        async def reply(msg, lane):
            if lane == "review":
                return "已核对第一项。\n\n+核对第二项"
            return "W"

        c.request = reply
        c.update("两项都查一下", True)
        await c.step()
        self.assertFalse(c.idle)
        self.assertEqual(c.advice, "核对第二项")
        await c.close()

    async def test_window_closed_during_shutdown_still_closes_client(self):
        from unittest.mock import patch

        from phonedive.native_bridge import Bridge

        with (
            patch.dict("os.environ", {}, clear=True),
            patch("phonedive.onboarding.existing_key", return_value=""),
            patch("phonedive.onboarding.load_settings", return_value={}),
        ):
            bridge = Bridge()
        c = Conversation(None, bridge.publish, None)
        c.client = AsyncMock()
        with patch(
            "phonedive.native_bridge.emit", side_effect=BrokenPipeError
        ) as output:
            await c.close()
            bridge.publish("disconnected")
            output.assert_called_once()
        self.assertTrue(bridge.stop.is_set())
        c.client.close.assert_awaited_once()

    async def test_late_key_keeps_the_already_connected_conversation(self):
        from unittest.mock import Mock, patch

        from phonedive.native_bridge import Bridge

        with patch.dict("os.environ", {"DEEPSEEK_API_KEY": ""}):
            bridge = Bridge()
        await bridge.command({"kind": "setup"})
        self.assertTrue(bridge.ready)
        c = Conversation(None, Mock(), None)
        bridge.conversation = c
        c.mem.add("before")
        with (
            patch("phonedive.native_session.Flash", return_value=AsyncMock()) as create,
            patch("phonedive.native_bridge.emit"),
        ):
            await bridge.command({"kind": "setup", "key": "unit-test"})
            self.assertIs(bridge.conversation, c)
            self.assertEqual(len(c.mem.log), 1)
            create.assert_called_once()
            await c.close()

    async def test_speech_extension_retains_dated_guidance_until_superseded(self):
        c = Conversation(None, lambda *a, **kw: None, None)
        c.update("查一下", True)
        c.request = AsyncMock(return_value="上次看到的价格")
        c.update("再比较另一种", False)
        await c.guidance([], 1, 0)
        c.update("再比较另一种", True)
        self.assertEqual(c.advice, "上次看到的价格")
        self.assertEqual(c.advice_rev, 1)
        c.takeover("返回")
        await c.guidance([], 2, 0)
        self.assertEqual(c.advice, "")
        await c.close()

    async def test_optional_public_feedback_does_not_expose_private_plan(self):
        events = []
        c = Conversation(None, lambda name, **kw: events.append((name, kw)), None, user_feedback=True)
        c.update("查一下", True)
        c.request = AsyncMock(return_value="内部下一步\n<user_feedback>已找到版本页面。</user_feedback>")
        await c.guidance([], c.rev, c.generation)
        public = [value["text"] for name, value in events if name == "user_feedback"]
        self.assertEqual(public, ["已找到版本页面。"])
        self.assertEqual(c.advice, "内部下一步")
        await c.guidance([], c.rev, c.generation)
        self.assertEqual(sum(name == "user_feedback" for name, _ in events), 1)
        c.update("改查别的", True)
        await c.guidance([], c.rev - 1, c.generation)
        self.assertEqual(sum(name == "user_feedback" for name, _ in events), 1)
        await c.guidance([], c.rev, c.generation)
        self.assertEqual(sum(name == "user_feedback" for name, _ in events), 2)
        c.pause()
        await c.guidance([], c.rev, c.generation)
        self.assertEqual(sum(name == "user_feedback" for name, _ in events), 2)
        await c.close()

    async def test_public_feedback_disabled_keeps_original_planner_prompt(self):
        from phonedive.native_session import PLAN_STEP
        from phonedive.native_memory import message

        c = Conversation(None, lambda *a, **kw: None, None)
        c.update("查一下", True)
        c.request = AsyncMock(return_value="下一步")
        await c.guidance([], c.rev, c.generation)
        self.assertEqual(c.request.call_args.args[0][-1], message(PLAN_STEP))
        await c.close()

    async def test_planner_can_continue_from_unnecessary_question(self):
        shot = SimpleNamespace(label="页面", anchors=[], image={"type": "image_url"})
        d = SimpleNamespace(apps="", observe=AsyncMock(return_value=shot))
        events = []
        c = Conversation(d, lambda kind, **kw: events.append((kind, kw)), None)
        c.client = AsyncMock()
        replies = iter(["+检查日期", "=已核实两项"])

        async def reply(messages, lane):
            if lane == "review":
                return next(replies)
            if lane == "planner":
                await asyncio.Event().wait()
            return "Q 要不要继续？"

        c.request = reply
        c.update("对比两个价格", True)
        await c.step()
        self.assertFalse(c.idle)
        self.assertIn("检查日期", c.advice)
        await asyncio.sleep(0)
        self.assertTrue(c.plan.cancelled())
        await c.step()
        self.assertTrue(c.idle)
        self.assertEqual(
            [e["text"] for k, e in events if k in ("question", "answer")],
            ["已核实两项"],
        )
        await c.close()

    async def test_rapid_mic_restart_and_close(self):
        from unittest.mock import Mock, patch

        from phonedive.native_bridge import Bridge

        starts = []

        async def listen(source):
            starts.append(source)
            await asyncio.Event().wait()

        with patch("phonedive.native_bridge.emit"):
            b = Bridge()
            b.audio_key = "test"
            b.voice_installed = True
            b.device = Mock()
            c = b.conversation = Mock(listen=listen)
            await b.command({"kind": "speak"})
            await asyncio.sleep(0)
            await b.command({"kind": "end"})
            await b.command({"kind": "speak"})
            await asyncio.sleep(0)
            self.assertEqual(len(starts), 2)
            self.assertTrue(b.mic)
            await b.command({"kind": "close"})
            await asyncio.gather(b.voice, return_exceptions=True)
            self.assertTrue(b.stop.is_set())
            self.assertFalse(b.mic)
            self.assertEqual(c.pause.call_count, 2)
            self.assertEqual(b.device.touch.interrupt.call_count, 2)

    async def test_review_sees_all_unanswered_sentences_including_before_question(self):
        shot = SimpleNamespace(label="页面", anchors=[], image={"type": "image_url"})
        d = SimpleNamespace(apps="", observe=AsyncMock(return_value=shot))
        c = Conversation(d, lambda *a, **kw: None, None)
        c.client = AsyncMock()
        reviews = []
        replies = iter(["?哪个版本", "=结果", "=第二次结果"])

        async def request(msg, lane):
            if lane == "review":
                reviews.append(msg[-1]["content"][0]["text"])
                return next(replies)
            return "F"

        c.request = request
        for i in range(15):
            c.update(f"语音片段{i}", True)
        await c.step()
        c.update("第二版", True)
        await c.step()
        self.assertIn("语音片段0", reviews[1])
        self.assertIn("第二版", reviews[1])
        c.update("新要求", True)
        await c.step()
        self.assertNotIn("语音片段0", reviews[2])
        self.assertIn("新要求", reviews[2])
        await c.close()

    async def test_archived_images_only_enter_review_not_actor(self):
        c = Conversation(None, lambda *a, **kw: None, None)
        c.update("回查前面看到的信息", True)

        def shot(i, private=False):
            return SimpleNamespace(
                label="列表", image={"type": "image_url", "n": i}, private=private
            )

        for i in range(6):
            c.remember_screen(shot(i), 1)
        c.remember_screen(shot(6, True), 1)
        c.remember_screen(shot(5), 1)
        c.mem.add("当前", c.evidence[1][-1][1])

        def ids(messages):
            return [x["n"] for m in messages[1:] for x in m["content"][1:]]

        self.assertEqual(ids(c.review_messages("F")), [5, 2, 3, 4])
        self.assertEqual(ids(c.mem.wire("fast", True)), [5])
        c.pause()
        self.assertFalse(c.evidence)
        await c.close()

    async def test_both_tracks_distinguish_old_and_fresh_unchanged_frames(self):
        import math
        import time

        from PIL import Image

        from phonedive.duplex import Frame

        im = Image.new("RGB", (100, 200), "black")
        shot = SimpleNamespace(
            label="应用",
            anchors=[],
            image={"type": "image_url"},
            frame=Frame(1, time.monotonic(), im, "screen"),
        )

        async def act(shot, raw, fresh, sent):
            sent("点击 关闭")
            return "已派发"

        device = SimpleNamespace(
            apps="",
            observe=AsyncMock(return_value=shot),
            act=AsyncMock(side_effect=act),
            refreshed=AsyncMock(),
        )
        c = Conversation(device, lambda *a, **kw: None, None)
        c.client = AsyncMock()
        c.wait = AsyncMock()
        prompts = {"actor": [], "planner": []}

        async def reply(messages, lane):
            prompts[lane].append(str(messages))
            if lane == "planner":
                return "核对"
            return "T 110 250 关闭" if len(prompts["actor"]) == 1 else "V"

        c.request = reply
        c.update("关闭弹窗", False)
        await c.step()
        await c.plan
        c.last_plan = 0
        await c.step()
        await c.plan
        c.update("关闭弹窗，继续查询", True)
        # This synthetic frame must be strictly newer even when Windows'
        # monotonic clock has not advanced to its next coarse tick.
        newer = math.nextafter(c.last_input[0], math.inf)
        shot.frame = Frame(2, newer, im, "screen")
        c.last_plan = 0
        await c.step()
        await c.plan
        for lane in prompts:
            self.assertNotIn("距派发", prompts[lane][0])
            self.assertIn("采集于派发前", prompts[lane][1])
            self.assertIn("点击 关闭", prompts[lane][2])
            self.assertIn("等待加载1次", prompts[lane][2])
            self.assertIn("0.0%", "".join(prompts[lane][2:]))
        shot.frame = Frame(3, newer, im, "new")
        self.assertIn("窗口已变", c.feedback(shot, time.monotonic()))
        c.takeover("鼠标")
        self.assertEqual(c.feedback(shot, time.monotonic()), "")
        self.assertEqual(c.waits, 0)
        device.act.assert_awaited_once()
        await c.close()

    async def test_boundary_is_nonblocking_and_keeps_new_input_both_lanes(self):
        journal = Journal()
        for i in range(12):
            journal.add(str(i), {"type": "image_url", "n": i})
        hold = asyncio.Event()

        async def summarize(messages, lane):
            self.assertEqual(lane, "memory")
            await hold.wait()
            return "已答复第一问，保留价格"

        journal.maintain(summarize)
        self.assertIsNone(journal.job)
        journal.maintain(summarize, boundary=True)
        before = journal.wire("p", True)
        journal.add("改口")
        self.assertEqual(journal.wire("p", True)[:-1], before)
        self.assertEqual(journal.wire("p", False)[:-1], before)
        hold.set()
        await journal.job
        journal.usage(0, 99999)
        self.assertEqual(journal.measured, 0)
        for actor in (True, False):
            now = journal.wire("p", actor)
            self.assertIn("价格", str(now))
            self.assertIn("改口", str(now[-1]))
            self.assertEqual(now[-2]["content"][1]["n"], 11)
            self.assertLess(len(now), len(before))

    async def test_stalled_summary_cannot_overwrite_fallback(self):
        journal = Journal()
        for n in range(18):
            journal.add("画面", {"type": "image_url", "n": n})
        journal.usage(0, 26000)
        journal.maintain(AsyncMock(return_value="过期"))
        for _ in range(120):
            journal.add("用户第3句定稿 香港动作片" + "汉" * 160)
            journal.maintain(AsyncMock())
        await journal.job
        self.assertNotIn("过期", journal.summary)
        self.assertIn("香港动作片", journal.summary)
        self.assertEqual(journal.epoch, 1)
        frames = [
            m["content"][1]["n"]
            for m in journal.wire("p", True)[1:]
            if len(m["content"]) > 1
        ]
        self.assertEqual(frames, [0, 17])

    async def test_review_detail_is_redacted_and_never_enters_live_journal(self):
        import base64
        import io

        from PIL import Image

        from phonedive.duplex import Frame
        from phonedive.native_android import Observation

        image = Image.new("RGB", (576, 1280), "black")
        image.info["phonedive_hidden"] = [(0.7, 0.9)]
        shot = Observation(
            Frame(1, 1, image, "app"),
            [{"text": "123456789", "bounds": (0, 0, 320, 320)}],
            "页面",
            (),
            {"type": "image_url", "n": 1},
            pixels=(324, 720),
        )

        async def act(shot, raw, fresh, sent):
            sent("点击")
            return "已派发 点击"

        d = SimpleNamespace(
            apps="",
            observe=AsyncMock(return_value=shot),
            act=act,
            refreshed=AsyncMock(),
        )
        c = Conversation(d, lambda *a, **kw: None, None, engine="terra", delta=True)
        c.client = AsyncMock()
        c.last_plan = asyncio.get_running_loop().time()
        c.request = AsyncMock(side_effect=["T 90 100 详情", "F", "= 已核实"])
        c.update("查看详情", True)
        await c.step()
        self.assertIs(c.before_action, shot)
        await c.step()
        review, lane = c.request.await_args.args
        self.assertEqual(lane, "review")
        detail = review[-2]["content"]
        self.assertIn("非当前屏幕", detail[0]["text"])
        with Image.open(
            io.BytesIO(base64.b64decode(detail[1]["image_url"]["url"].split(",")[1]))
        ) as decoded:
            self.assertEqual(decoded.size, image.size)
            self.assertGreater(decoded.getpixel((100, 100))[0], 245)
            self.assertGreater(decoded.getpixel((100, 1000))[0], 245)
            self.assertLess(decoded.getpixel((100, 500))[0], 10)
        self.assertIsNone(c.before_action)
        self.assertNotIn("高清历史证据", str(c.mem.log))
        self.assertNotIn("base64", str(c.mem.log))
        c.before_action = shot
        c.takeover("鼠标")
        self.assertIsNone(c.before_action)
        await c.close()

    async def test_loading_token_rechecks_if_submitted_frame_was_replaced(self):
        from unittest.mock import Mock

        shot = SimpleNamespace(label="页面", anchors=[], image={}, frame=object())
        d = SimpleNamespace(
            apps="",
            observe=AsyncMock(return_value=shot),
            advanced=Mock(side_effect=[True, False]),
        )
        c = Conversation(d, lambda *a, **kw: None, None)
        c.client = AsyncMock()
        c.request = AsyncMock(return_value="V")
        c.wait = AsyncMock()
        c.update("查看结果", True)
        await c.step()
        c.wait.assert_not_called()
        await c.step()
        c.wait.assert_awaited_once_with(0.22)
        await c.close()

    async def test_recent_dialogue_survives_successive_lossy_summaries(self):
        journal = Journal()
        journal.add("用户第1句定稿 只在家看")
        journal.add("用户第2句定稿 改选香港动作片")
        journal.add("已答复 影片 A，8.6，平台甲需会员")
        for i in range(4):
            for n in range(14):
                journal.add("画面", {"type": "image_url", "n": i * 14 + n})
            journal.usage(i, 26000)
            before = journal.wire("system", True)
            journal.maintain(AsyncMock(return_value="旧任务已完成"))
            journal.add(f"用户第{i + 3}句定稿 新问题")
            self.assertEqual(journal.wire("system", True)[:-1], before)
            await journal.job
            for actor in (True, False):
                history = str(journal.wire("system", actor))
                for quote in (
                    "只在家看",
                    "改选香港动作片",
                    "8.6，平台甲需会员",
                    f"第{i + 3}句定稿",
                ):
                    self.assertEqual(history.count(quote), 1)
        self.assertEqual(journal.epoch, 4)

    def test_dialogue_is_bounded_and_contains_no_screen_or_proposal(self):
        journal = Journal()
        for i in range(120):
            journal.add(f"用户第{i}句定稿 " + "甲" * 60)
            journal.add("用户第1句定稿 画面内容", {"type": "image_url"})
            journal.add("执行回执 不应保留")
        journal._cut(len(journal.log))
        text = "\n".join(journal.dialogue)
        self.assertLessEqual(len(text.encode()), journal.dialogue_budget)
        self.assertIn("用户第119句定稿", text)
        self.assertNotIn("画面内容", text)
        self.assertNotIn("执行回执", text)
        journal.add("已答复 " + "长" * 6000)
        journal._cut(len(journal.log))
        self.assertLessEqual(
            len("\n".join(journal.dialogue).encode()), journal.dialogue_budget
        )

    async def test_completion_gloss_requests_review_without_dispatch(self):
        shot = SimpleNamespace(label="页面", anchors=[], image={})
        device = SimpleNamespace(
            apps="", observe=AsyncMock(return_value=shot), act=AsyncMock()
        )
        c = Conversation(device, lambda *a, **kw: None, None)
        c.client = AsyncMock()
        c.last_plan = asyncio.get_running_loop().time()
        c.request = AsyncMock(side_effect=["F交规划核对", "+ 还需核实价格"])
        c.update("查一下", True)
        await c.step()
        self.assertEqual(c.request.await_args.args[1], "review")
        device.act.assert_not_called()
        self.assertFalse(c.idle)
        await c.close()

    async def test_stop_and_manual_takeover_release_stalled_actor_but_speech_does_not(
        self,
    ):
        for mode in ("stop", "takeover"):
            started, stopped, answered = (
                asyncio.Event(),
                asyncio.Event(),
                asyncio.Event(),
            )
            d = SimpleNamespace(
                apps="",
                observe=AsyncMock(
                    return_value=SimpleNamespace(label="app", anchors=[], image={})
                ),
                act=AsyncMock(),
            )

            def emit(kind, answered=answered, **kw):
                if kind == "answer":
                    answered.set()

            c = Conversation(d, emit, None)
            c.client = AsyncMock()

            async def request(messages, lane, started=started, stopped=stopped):
                if lane == "actor":
                    if started.is_set():
                        return "F"
                    started.set()
                    try:
                        await asyncio.Event().wait()
                    finally:
                        stopped.set()
                if lane == "review":
                    return "=已核实"
                return "查看当前页"

            c.request = request
            c.update("查看", False)
            job = asyncio.create_task(c.run())
            try:
                await asyncio.wait_for(started.wait(), 1)
                c.update("查看这个页面", True)
                await asyncio.sleep(0)
                self.assertFalse(stopped.is_set())
                if mode == "stop":
                    c.pause()
                    c.update("现在继续", True)
                else:
                    c.takeover("鼠标")
                await asyncio.wait_for(answered.wait(), 1)
                self.assertTrue(stopped.is_set())
                self.assertFalse(job.done())
                d.act.assert_not_awaited()
            finally:
                job.cancel()
                await asyncio.gather(job, return_exceptions=True)
                await c.close()

    async def test_unstructured_draft_is_not_a_receipt_or_a_final_answer(self):
        shot = SimpleNamespace(label="页面", anchors=[], image={})
        device = SimpleNamespace(
            apps="", observe=AsyncMock(return_value=shot), act=AsyncMock()
        )
        c = Conversation(device, lambda *a, **kw: None, None)
        c.client = AsyncMock()
        c.last_plan = asyncio.get_running_loop().time()
        c.request = AsyncMock(
            side_effect=["**未经核实**\n价格是500元", "+ 还需核实价格"]
        )
        c.update("查价格", True)
        await c.step()
        self.assertEqual(c.request.await_args.args[1], "review")
        self.assertNotIn("500元", str(c.request.await_args))
        device.act.assert_not_awaited()
        self.assertFalse(c.idle)
        await c.close()
