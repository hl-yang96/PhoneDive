import asyncio
import unittest
from unittest.mock import AsyncMock, Mock, patch

import numpy as np

from phonedive.duplex import action_deadline
from phonedive.live_voice import LiveSession, Segmenter, classify, decode_live
from phonedive.studio import Console
from phonedive.voice import BLOCK

zero = np.zeros(BLOCK, "float32")
loud = np.full(BLOCK, 0.15, "float32")


class SpeechTests(unittest.TestCase):
    def test_short_task_keeps_execution_time(self):
        with patch("phonedive.duplex.time.monotonic", return_value=10):
            self.assertEqual(action_deadline(72, True), 56.5)
            self.assertEqual(action_deadline(1210, True), 1120)
            self.assertEqual(action_deadline(72, None), 72)

    def test_boundaries(self):
        vad = Segmenter()
        seq = (
            [loud] * 2
            + [zero] * 10
            + [loud] * 4
            + [zero] * 10
            + [loud] * 4
            + [zero] * 16
        )
        events = [vad.push(b) for b in seq]
        self.assertEqual(
            [k for k, _ in events if k not in ("idle", "speech")], ["start", "end"]
        )
        self.assertEqual(events[-1][0], "end")
        self.assertEqual(len(events[14][1]), BLOCK * 8)

    def test_immediate_speech_uses_identical_onset_without_delay(self):
        cold, warm = Segmenter(), Segmenter()
        for _ in range(15):
            warm.push(zero)
        for _ in range(3):
            a, b = cold.push(loud), warm.push(loud)
        self.assertEqual(a[0], "start")
        self.assertEqual(a[1].tobytes(), b[1].tobytes())

    def test_constant_noise_does_not_reopen(self):
        vad = Segmenter()
        self.assertEqual([vad.push(loud)[0] for _ in range(150)].count("start"), 1)

    def test_sustained_voiced_syllables_do_not_trigger_fan_gate(self):
        vad = Segmenter()
        states = [vad.push(loud * (1 if i % 2 else 0.75))[0] for i in range(32)]
        self.assertNotIn("end", states)
        self.assertEqual([vad.push(zero)[0] for _ in range(16)][-1], "end")

    def test_no_commit_on_missing_audio(self):
        engine = Mock()
        engine.is_ready.return_value = False
        engine.get_result.return_value = "帮我打开猫眼"
        events = list(decode_live(engine, [loud] * 5))
        self.assertEqual([e[0] for e in events], ["start", "partial"])

    def test_utterances_have_distinct_decoders(self):
        engine = Mock()
        engine.is_ready.return_value = False
        engine.get_result.return_value = "打开猫眼"
        events = list(decode_live(engine, ([loud] * 5 + [zero] * 20) * 2))
        self.assertEqual([e[0] for e in events], ["start", "partial", "final"] * 2)
        self.assertEqual(engine.create_stream.call_count, 2)

    def test_addressing(self):
        for phrase in ("还在那边吗", "帮我打开", "再看看评分", ""):
            self.assertEqual(classify(phrase, False), "ignore")
        self.assertEqual(classify("再看看评分", True), "request")
        self.assertEqual(classify("结束对话", True), "end")
        self.assertEqual(classify("停止", True), "stop")


class TurnTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.c = Console(
            Mock(package="com.douban.frodo"),
            Mock(),
            Mock(),
            "none",
            "com.sankuai.movie",
        )
        self.c.ready = True
        self.c.execute = AsyncMock(return_value=("电影甲", "已完成"))
        self.c.open_app = AsyncMock()
        self.c.propose_launch = AsyncMock(return_value=False)
        self.s = LiveSession(self.c, "api", True, True)
        self.h = self.s.handle

    async def say(self, text):
        await self.h("start", "")
        await self.h("final", text)
        await asyncio.sleep(0)

    async def test_history_and_stop(self):
        await self.say("帮我看第一部电影")
        await self.say("再看它的评分")
        self.assertIn("电影甲", self.c.execute.await_args.args[0])
        await self.say("结束对话")
        self.assertTrue(self.s.closed)
        self.assertEqual(self.c.execute.await_count, 2)

    async def test_followup_keeps_first_complete_result(self):
        self.c.execute.return_value = ("证据" * 400 + "末尾票价", "已完成")
        await self.say("帮我看首屏电影")
        self.c.execute.return_value = ("下一项", "已完成")
        for text in ("再看评分", "再看时间", "再看第一部的价格"):
            await self.say(text)
        self.assertIn("末尾票价", self.c.execute.await_args.args[0])

    async def test_early_only_authorized_once(self):
        await self.h("start", "")
        await self.h("partial", "帮我打开猫眼")
        self.c.open_app.assert_not_called()
        await self.h("partial", "帮我打开猫眼告")
        await asyncio.sleep(0)
        self.c.propose_launch.assert_awaited_once_with("帮我打开猫眼告", "api")
        self.c.execute.assert_not_called()
        await self.h("final", "帮我打开猫眼告诉我第一部电影")
        await self.c.task
        self.c.open_app.assert_not_awaited()
        self.c.execute.assert_awaited_once()
        await self.say("打开淘宝")
        self.c.execute.assert_awaited_once()
        self.c.open_app.assert_not_awaited()

    async def test_descriptive_open_reaches_visual_actor_without_an_early_switch(self):
        text = "帮我打开能查附近电影院的软件"
        await self.say(text)
        await self.c.task
        self.assertEqual(self.c.execute.await_args.args[0], text)
        self.c.propose_launch.assert_not_awaited()
        self.c.open_app.assert_not_awaited()

    async def test_live_can_route_before_an_app_name_exists(self):
        await self.h("start", "")
        await self.h("partial", "帮我打开看电影排片")
        await self.h("partial", "帮我打开看电影排片的软件")
        await asyncio.sleep(0)
        self.c.propose_launch.assert_awaited_once_with(
            "帮我打开看电影排片的软件", "api"
        )
        await self.h("final", "帮我打开看电影排片的软件，查票价")
        await self.c.task
        self.c.execute.assert_awaited_once()

    async def test_query_without_open_can_ask_model_but_wait_is_not_a_launch(self):
        await self.h("start", "")
        for part in ("帮我", "帮我查一", "帮我查一下今天附近"):
            await self.h("partial", part)
        self.c.propose_launch.assert_not_awaited()
        await self.h("partial", "帮我查一下今天附近影院都在")
        await asyncio.sleep(0)
        self.c.propose_launch.assert_awaited_once_with(
            "帮我查一下今天附近影院都在", "api"
        )
        await self.h("final", "帮我查一下今天附近影院都在热映什么电影")
        await self.c.task
        self.c.open_app.assert_not_awaited()
        self.c.execute.assert_awaited_once()

    async def test_second_partial_can_resolve_a_model_wait_once(self):
        self.c.propose_launch.side_effect = [None, True]
        await self.h("start", "")
        for part in (
            "我想知道今天",
            "我想知道今天家附近",
            "我想知道今天家附近的影院",
            "我想知道今天家附近的影院票价是多少",
        ):
            await self.h("partial", part)
            await asyncio.sleep(0)
        self.assertEqual(
            [c.args[0] for c in self.c.propose_launch.await_args_list],
            ["我想知道今天家附近", "我想知道今天家附近的影院"],
        )
        await self.h("final", "我想知道今天家附近的影院票价是多少")
        await self.c.task
        self.c.execute.assert_awaited_once()

    async def test_no_reconsideration_after_failed_or_committed_launch(self):
        for first in (False, True):
            self.c.propose_launch.reset_mock()
            self.c.propose_launch.return_value = first
            await self.h("start", "")
            for part in (
                "帮我查一下周末",
                "帮我查一下周末附近的",
                "帮我查一下周末附近的电影院",
            ):
                await self.h("partial", part)
                await asyncio.sleep(0)
            self.c.propose_launch.assert_awaited_once()
            await self.h("final", part)
            await self.c.task

    async def test_live_background_chat_cannot_trigger_speculation(self):
        await self.h("start", "")
        await self.h("partial", "他说明早八点")
        await self.h("partial", "他说明早八点一起去看电影")
        await self.h("final", "他说明早八点一起去看电影")
        self.c.propose_launch.assert_not_called()
        self.c.execute.assert_not_called()

    async def test_final_speech_does_not_wait_for_a_speculative_model(self):
        pending = asyncio.Event()

        async def delayed(*args):
            await pending.wait()

        self.c.propose_launch.side_effect = delayed
        await self.h("start", "")
        await self.h("partial", "帮我查一下今天附近")
        await self.h("partial", "帮我查一下今天附近影院")
        await asyncio.sleep(0)
        launch = self.c.task
        await self.h("final", "帮我查一下今天附近影院排片")
        await asyncio.wait_for(self.c.task, 1)
        self.assertTrue(launch.cancelled())
        self.c.execute.assert_awaited_once()
        self.c.open_app.assert_not_called()

    async def test_new_app_constraint_cancels_inflight_description_not_the_turn(self):
        pending = asyncio.Event()

        async def delay(*args):
            await pending.wait()

        self.c.propose_launch.side_effect = delay
        await self.h("start", "")
        await self.h("partial", "打开看电影")
        await self.h("partial", "打开看电影的软件")
        await asyncio.sleep(0)
        first = self.c.task
        await self.h("final", "打开看电影的软件，用豆瓣")
        await self.c.task
        self.assertTrue(first.cancelled())
        self.c.execute.assert_awaited_once()
        self.c.open_app.assert_not_called()

    async def test_revised_open_routes_final_to_visual_model(self):
        await self.h("start", "")
        await self.h("partial", "打开猫眼")
        await self.h("partial", "打开猫眼看看")
        await self.h("final", "打开豆瓣")
        await self.c.task
        self.c.execute.assert_awaited_once_with("打开豆瓣", "api", True)
        self.c.open_app.assert_not_called()

    async def test_corrected_utterance_keeps_original_and_new_goal(self):
        await self.h("start", "")
        await self.h("partial", "打开猫眼")
        await self.h("partial", "打开猫眼看")
        text = "打开猫眼，不对，换成豆瓣，看一周口碑榜"
        await self.h("final", text)
        await self.c.task
        self.assertEqual(self.c.execute.await_args.args[0], text)
        self.c.open_app.assert_not_called()

    async def test_unlisted_name_rewrite_waits_for_dispatched_switch(self):
        self.c.apps = ("a.clock", "b.date")
        self.c.app_names = {"a.clock": "时钟", "b.date": "日历"}
        self.c.p.package = "b.date"
        entered = asyncio.Event()
        ready = asyncio.Event()

        async def committed(*args):
            self.c.switching = asyncio.current_task()
            entered.set()
            await ready.wait()
            self.c.p.package = "a.clock"
            return True

        self.c.propose_launch.side_effect = committed
        await self.h("start", "")
        await self.h("partial", "打开时钟")
        await self.h("partial", "打开时钟看看")
        await asyncio.wait_for(entered.wait(), 1)
        final = asyncio.create_task(self.h("final", "打开日历看看"))
        await asyncio.sleep(0)
        self.assertFalse(final.done())
        self.c.execute.assert_not_called()
        ready.set()
        await asyncio.wait_for(final, 1)
        await self.c.task
        self.c.execute.assert_awaited_once_with("打开日历看看", "api", True)
        self.c.open_app.assert_not_called()

    async def test_new_app_does_not_override_explicit_stop(self):
        await self.h("start", "")
        await self.h("partial", "打开猫眼")
        await self.h("partial", "打开猫眼看")
        await self.h("final", "打开猫眼，算了，改成豆瓣")
        self.c.execute.assert_not_called()
        self.c.open_app.assert_not_called()

    async def test_interrupt_before_next_execution(self):
        order = []

        async def work(text, *_):
            if text == "帮我看看电影":
                try:
                    await asyncio.Event().wait()
                finally:
                    await asyncio.sleep(0)
                    order.append("stopped")
            order.append("new")
            return "乙", "已完成"

        self.c.execute.side_effect = work
        await self.say("帮我看看电影")
        await self.say("改成只看明天")
        self.assertEqual(order, ["stopped", "new"])
        self.assertIn("帮我看看电影", self.c.execute.await_args.args[0])

    async def test_vad_blocks_a_late_dispatch_without_cancelling_on_noise(self):
        from phonedive.studio import StudioDriver

        async def wait(*args):
            await asyncio.Event().wait()

        self.c.execute.side_effect = wait
        await self.say("帮我看看电影")
        d = StudioDriver.__new__(StudioDriver)
        d.voice_hold, d.event = self.c.voice_hold, Mock()
        await self.h("start", "")
        self.assertFalse(d.allow_dispatch())
        await self.h("partial", "再")
        self.assertFalse(d.allow_dispatch())
        await self.h("final", "")
        self.assertFalse(self.c.task.done())
        self.assertTrue(d.allow_dispatch())
        await self.h("start", "")
        await self.h("partial", "再看看")
        self.assertTrue(self.c.task.done())
        self.assertFalse(d.allow_dispatch())
        await self.h("final", "再看看其他场次")
        self.assertTrue(d.allow_dispatch())
        await self.s.cancel()

    async def test_only_a_spoken_revision_inherits_all_prior_pages(self):
        for text, expected in [
            ("改成只看评分", tuple(range(8))),
            ("帮我找别的电影", ()),
        ]:
            self.s.last_query = "原任务"
            self.s.pending = self.c.task = asyncio.create_task(asyncio.sleep(99))
            self.s.pages.extend(range(8))
            await self.say(text)
            await self.c.task
            self.assertEqual(
                self.c.execute.await_args.kwargs.get("previous_pages", ()), expected
            )
            self.assertFalse(self.s.pages)

    async def test_stop_during_execution(self):
        async def wait(*args):
            await asyncio.Event().wait()

        self.c.execute.side_effect = wait
        await self.say("帮我看看电影")
        await self.h("start", "")
        await self.h("partial", "停止")
        self.assertTrue(self.c.task.done())
        await self.h("final", "停止然后打开猫眼")
        self.c.open_app.assert_not_called()
        self.assertFalse(self.s.closed)
        self.assertFalse(self.s.history)

    async def test_session_owns_dispatch_and_releases_mic(self):
        active = asyncio.Event()
        closed = asyncio.Event()

        async def stream(*_, **kwargs):
            self.assertTrue(kwargs["live"])
            try:
                yield "ready", "", 0
                active.set()
                await asyncio.Event().wait()
            finally:
                closed.set()

        self.c.voice = Mock(listen=stream)
        await self.c.bridge("live", "api", True, False)
        await asyncio.wait_for(active.wait(), 1)
        await self.c.bridge("run", "ignored", "api", True)
        self.c.execute.assert_not_called()
        await self.c.bridge("stop")
        self.assertTrue(closed.is_set())
        self.assertTrue(self.c.live.done())

    async def test_button_stops_work_without_closing_stream(self):
        started = asyncio.Event()

        async def stream(*args, **kwargs):
            yield "start", "", 0
            yield "final", "帮我看看电影", 1
            await asyncio.Event().wait()

        async def work(*args):
            started.set()
            await asyncio.Event().wait()

        self.c.voice = Mock(listen=stream)
        self.c.execute.side_effect = work
        await self.c.bridge("live", "api", True, False)
        await asyncio.wait_for(started.wait(), 1)
        await self.c.bridge("interrupt")
        await asyncio.wait_for(asyncio.shield(self.c.task), 1)
        self.assertFalse(self.c.live.done())
        await self.c.bridge("stop")
        self.assertTrue(self.c.live.done())

    async def test_monitor_waits_only_for_transient_no_focus(self):
        from phonedive import studio
        from phonedive.device import NoFocus

        self.c.page.evaluate = AsyncMock()
        self.c.task = asyncio.create_task(asyncio.sleep(10))

        def check():
            if phone.check.call_count == 1:
                raise NoFocus()
            self.c.stop.set()

        with patch.object(studio, "Phone") as constructor:
            phone = constructor.return_value
            phone.check.side_effect = check
            phone.window = "test/Activity"
            phone.package = "com.douban.frodo"
            await self.c.monitor()
        self.assertFalse(self.c.task.done())
        self.assertTrue(self.c.ready)
        self.assertFalse(self.c.focus_pending)
        self.c.task.cancel()
        await asyncio.gather(self.c.task, return_exceptions=True)

    async def test_takeover_requires_explicit_ready_handback(self):
        from phonedive.studio import Findings

        f = Findings()
        f.add(1, "第一项")
        self.c.intent = ("原任务", "api", True, f)
        self.c.active_tracks = Mock()
        self.c.task = asyncio.create_task(asyncio.sleep(99))
        await self.c.bridge("takeover")
        self.c.active_tracks.inhibit.assert_called_once()
        self.assertTrue(self.c.task.done())
        self.c.ready = False
        await self.c.bridge("resume")
        self.c.execute.assert_not_called()
        self.c.ready = True
        await self.c.bridge("resume")
        await self.c.task
        self.c.execute.assert_awaited_once_with(
            "原任务", "api", True, carry=("第一项",)
        )
        self.assertIsNone(self.c.paused)

    async def test_spoken_revision_keeps_confirmed_notes_only(self):
        from phonedive.studio import Findings

        f = Findings()
        f.add(1, "观察甲")
        self.c.intent = ("原任务", "api", True, f)
        self.c.active_tracks = Mock()
        self.c.execute.side_effect = lambda *args: ("乙", "已完成")
        self.s.last_query = "原任务"
        self.s.pending = self.c.task = asyncio.create_task(asyncio.sleep(99))
        await self.h("start", "")
        await self.h("partial", "改成只看")
        self.c.active_tracks.inhibit.assert_called_once()
        await self.h("final", "改成只看评分")
        await self.c.task
        self.assertIn("观察甲", self.c.execute.await_args.args[0])
