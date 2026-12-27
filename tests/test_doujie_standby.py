"""Voice transitions and playback ordering, with no microphone/network/speakers."""
import asyncio
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1] / "android/python"))
import phonedive_android as phone
from phonedive_voice import WakeGate, concise_reply


class RecordedTurns:
    def __init__(self, *words):
        self.words = words

    async def listen(self):
        for value in self.words:
            yield ("partial" if value.startswith("~") else "final"), value.lstrip("~"), 0


class StandbyTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.events, self.spoken, self.sink = [], [], []
        e = self.engine = phone.Engine.__new__(phone.Engine)
        e.closed = False
        e.token = 10
        e.loop = asyncio.get_running_loop()
        e.speech_task = None
        e.speech_epoch = 0
        e.gate = WakeGate(True)
        e.session = SimpleNamespace(pause=lambda: self.events.append("paused"))
        e.host = SimpleNamespace(voiceActive=lambda: True, backgroundExecution=lambda:False,
            endVoiceSession=lambda: self.events.append("end"),
            speechStop=lambda: self.sink.append("stop"),
            speechReserve=lambda token: 1,
            speechAllowed=lambda: True,
            speechKey=lambda: "fixture",
            voiceOptions=lambda: json.dumps({"provider": "doubao"}),
            speechBegin=lambda *args: True,
            speechChunk=lambda *args: self.sink.append("chunk") is None,
            speechFinish=lambda epoch: self.sink.append("finish"))
        e.video = phone.NativeVideo(e.host, e.token)
        e.emit = lambda k, **kw: self.events.append((k, kw))
        e.speak = self.spoken.append
        e.secondary = e.route_blocked = False
        e.dialog = phone.VoiceDialog(e)
        self.calls = []
        self.sent = []
        def submit(text, final):
            self.sent.append(text)
            e.dialog.observe("asr", text)
        e.session.update = submit
        self.decisions = {}
        async def classify(context, text):
            self.calls.append((context, text))
            return self.decisions.get(text, ("C" if context["任务"] else "N", ""))
        e.dialog.classify = classify

    async def turns(self, *words):
        start = len(self.sent)
        dialog = self.engine.dialog
        async for kind, text, _ in self.engine.call_voice(RecordedTurns(*words)).listen():
            dialog.update(text, kind == "final")
            if dialog.worker:
                await dialog.worker
        return self.sent[start:]

    async def test_repeated_wakes_and_goodbyes_never_become_tasks(self):
        for end in ["好啦，拜拜。","豆包关闭", "退出", "再见。", "拜拜！", "结束通话", "豆包，退出吧"]:
            got = await self.turns("背景里的声音", "你好，豆姐！", "打开日历", "退出这个应用", "~拜", end, "打开相册")
            self.assertEqual(got, ["打开日历", "退出这个应用"])
            self.assertFalse(self.engine.gate.awake)
            self.assertTrue(self.engine.video.suspended)
            self.assertEqual(self.events[-1], ("wake", {"standby": True}))
        self.assertNotIn("end", self.events)
        self.assertEqual(self.events.count("paused"), 7)
        self.assertEqual(await self.turns("你好豆姐，查机票"), ["查机票"])
        self.assertFalse(self.engine.video.suspended)

    async def test_manual_call_does_not_leave_background_mic_open(self):
        self.engine.gate = WakeGate(False)
        self.assertEqual(await self.turns("关闭蓝牙", "再见"), ["关闭蓝牙"])
        self.assertIn("end", self.events)

    async def test_speaker_fragments_and_unconfirmed_partials_do_not_stop_playback(self):
        e = self.engine
        e.gate = WakeGate(False)
        e.speech_task = asyncio.create_task(asyncio.sleep(3))
        e.spoken_text = "我在呢，说吧。"
        self.assertEqual(await self.turns("~我", "~我在", "~好", "我在呢。"), [])
        self.assertFalse(self.sink)
        self.assertEqual(await self.turns("停止"), [])
        self.assertIn("end", self.events)
        self.assertIn("stop", self.sink)
        await asyncio.gather(e.speech_task, return_exceptions=True)

    async def test_reply_waits_for_previous_audio_and_failed_stream_drains(self):
        e = self.engine
        del e.speak
        ready, resume = asyncio.Event(), asyncio.Event()
        async def audio(text, *args):
            self.sink.append(text)
            yield bytes(1600)
            if text == "我看看":
                ready.set()
                await resume.wait()
            else:
                raise RuntimeError("interrupted upstream")
        with patch("phonedive_android.doubao_pcm", audio):
            e.speak("我看看")
            await asyncio.wait_for(ready.wait(), 1)
            e.speak("结果出来了")
            await asyncio.sleep(.01)
            self.assertEqual(self.sink, ["我看看", "chunk"])
            resume.set()
            await asyncio.wait_for(e.speech_task, 1)
        self.assertEqual(self.sink, ["我看看", "chunk", "finish", "stop", "结果出来了", "chunk", "finish", "stop"])

    def test_keep_result_and_omit_repeated_ui_details(self):
        self.assertEqual(concise_reply("已回到时钟页面，当前显示 **凌晨3:00（3:00 AM），12月27日星期日**。之前已打开秒表。"), "现在是凌晨3:00，12月27日星期日。")
        self.assertEqual(concise_reply("已打开时钟并切到秒表页，当前显示 00:00，尚未开始计时（按钮为开始图标）。"), "秒表打开啦，现在是 00:00，还没开始计时。")
        self.assertIn("注意",concise_reply("查到三班航班。"+"但不包含行李额。"*5))
        self.assertEqual(concise_reply("没有找到符合要求的车。"),"没有找到符合要求的车。")

    def test_followup_speaks_new_fact_without_repeating_prior_answer(self):
        old="已打开时钟并切到秒表，未开始计时（停在 00:00）。现已回到时钟页面，屏幕显示当前时间为凌晨 3:02（AM），12月27日 星期日。"
        self.assertEqual(concise_reply(old,request="回到时钟，看看现在几点。"),"现在是凌晨 3:02。")
        self.assertNotEqual(concise_reply(old,request="帮我看看航班现在几点出发"),"现在是凌晨 3:02。")
        self.assertIn("不确定",concise_reply("不确定现在是3:02。",request="现在几点？"))

    def test_compact_timer_status_preserves_both_answers(self):
        first = "打开时钟，先切到秒表，再切到计时器页面，别启动计时。"
        follow = "再去看一下秒表有没有在走，然后回到时钟页面，告诉我现在几点。"
        for answer in ("已在时钟应用打开秒表，再切到计时器页面；现在停在计时器页，显示 00h 00m 00s，计时没有启动。",
                       "已打开时钟，依次切到秒表和计时器页面，未启动计时。",
                       "已按要求先切到秒表，再停在计时器页面，未启动计时。"):
            self.assertEqual(concise_reply(answer, request=first), "计时器打开啦，还没开始。")
        self.assertEqual(concise_reply("秒表没在走，显示停在00:00，按钮还是播放键。现在已回到时钟页面，时间是凌晨3:16（星期日，12月27日）。", request=follow),
                         "秒表没在走，现在是凌晨3:16。")
        self.assertEqual(concise_reply("秒表没在走，当前停在00:00.00；时钟显示凌晨3:17。", request=follow),
                         "秒表没在走，现在是凌晨3:17。")
        for answer in ("未能切到计时器页面，未启动计时。", "停在计时器页面，显示 00:00。", "停在计时器页面，显示 03:00，未启动计时。"):
            self.assertNotIn("打开啦", concise_reply(answer, request=first))
        self.assertIn("无法", concise_reply("无法确认秒表状态。现在是凌晨3:16。", request=follow))

    def test_brief_answer_preserves_conditions_and_does_not_claim_success(self):
        self.assertEqual(concise_reply("没能选好日期。"), "没能选好日期。")
        long = "需要确认日期。" + "这是一段详细说明。" * 12 + "你想哪天走？"
        self.assertEqual(concise_reply(long, question=True), "你想哪天走？")
        self.assertEqual(concise_reply(long), "需要确认日期。详情在屏幕上。")

    async def test_stop_conversation_then_ignore_without_rewake(self):
        for command in ("再见。", "停止", "拜拜", "退出通话", "豆姐，结束这次实时语音通话吧。",
                        "好，退出通话。", "好了，停止。", "停止通话", "关闭语音", "停止，停止！"):
            with self.subTest(command=command):
                self.assertEqual(await self.turns("你好豆姐", "打开日历", command, "打开相册", "听得到吗"), ["打开日历"])
                self.assertFalse(self.engine.gate.awake)
                self.assertTrue(self.engine.video.suspended)
                self.assertNotIn("end", self.events)
        self.assertEqual(await self.turns("你好豆包，打开时钟", "你好，豆姐！查天气"), ["查天气"])

    async def test_manual_call_stops_before_next_buffered_sentence(self):
        for command in ("再见", "停止！", "拜拜", "退出通话"):
            self.engine.gate = WakeGate(False)
            self.events.clear()
            self.assertEqual(await self.turns(command, "打开相册"), [])
            self.assertEqual(self.events, ["paused", "end"])
            self.assertFalse(self.engine.gate.awake)

    async def test_end_command_is_not_filtered_as_speaker_echo(self):
        self.engine.gate = WakeGate(False)
        self.engine.spoken_text = "好的，再见。"
        self.engine.speech_ended_at = phone.time.monotonic()
        self.assertEqual(await self.turns("再见。", "接着操作"), [])
        self.assertIn("end", self.events)

    async def test_normal_commands_and_partial_revisions_do_not_hang_up(self):
        self.assertEqual(await self.turns("你好豆姐", "~停止", "停止秒表", "退出这个应用", "不要停止",
                                         "帮我给他回复再见", "打开退出通话设置"),
                         ["停止秒表", "退出这个应用", "不要停止", "帮我给他回复再见", "打开退出通话设置"])
        self.assertTrue(self.engine.gate.awake)

    async def test_standby_button_while_busy_returns_to_wake_only(self):
        self.engine._voice_mode(False)
        self.engine._voice_mode(True)
        self.assertTrue(self.engine.video.suspended)
        self.assertEqual(await self.turns("继续", "打开时钟", "你好豆姐，打开日历"), ["打开日历"])
        self.assertNotIn("end", self.events)

    async def test_unavailable_display_does_not_block_hello_or_next_wake(self):
        self.engine.host.selectDisplay=lambda bg,token: "primary"
        self.engine.device=SimpleNamespace(audit="old",touch=SimpleNamespace(window="old"))
        self.engine.route_blocked=True
        self.decisions["能听到我吗？"] = ("R", "我在，听得见。")
        self.assertEqual(await self.turns("你好豆姐", "能听到我吗？", "再见"), [])
        self.assertIn("我在，听得见。", self.spoken)
        self.assertFalse(self.engine.route_blocked)
        self.assertEqual(await self.turns("你好豆姐，查天气"), ["查天气"])

    async def test_short_filler_after_wake_never_restarts_last_task(self):
        self.decisions.update(dict.fromkeys(["我去。", "我在呢。"], ("I", "")))
        self.assertEqual(await self.turns("你好豆姐", "我去。", "我在呢。", "退出通话"), [])
        self.assertFalse(self.engine.gate.awake)
        self.assertEqual(await self.turns("你好豆姐", "我去上海，帮我查票"), ["我去上海，帮我查票"])

    async def test_status_questions_do_not_create_screen_actions(self):
        self.engine.route_blocked=True
        self.decisions["你是谁？"] = ("R", "我是豆姐。")
        self.decisions["副屏怎么了？"] = ("R", "副屏用来独立操作应用。跟我说话不需要它。")
        self.assertEqual(await self.turns("你好豆姐", "你是谁？", "副屏怎么了？"), [])
        self.assertTrue(self.engine.route_blocked)
        self.assertIn("副屏用来独立操作应用。跟我说话不需要它。", self.spoken)

    async def test_phone_requires_committed_wake_and_an_actionable_request(self):
        self.engine.host.selectDisplay = lambda bg,token:"primary"
        self.decisions.update(dict.fromkeys(["我觉得今天外面挺冷的", "那个东西有点奇怪", "我去。"], ("I", "")))
        self.assertEqual(await self.turns("~你好豆姐", "你号多少", "打开携程"), [])
        self.assertFalse(self.engine.gate.awake)
        self.assertEqual(await self.turns("你好，豆姐。", "我觉得今天外面挺冷的", "那个东西有点奇怪",
                                          "~打开电话", "我去。", "帮我打开携程查机票", "改成1月8日", "停止", "打开相册"),
                         ["帮我打开携程查机票", "改成1月8日"])
        self.assertFalse(self.engine.gate.awake)

    async def test_phone_keeps_short_answers_and_discards_post_goodbye_commands(self):
        self.engine.host.selectDisplay = lambda bg,token:"primary"
        self.assertEqual(await self.turns("你好豆姐，查机票"), ["查机票"])
        self.engine.dialog.observe("question", "目的地呢？")
        self.assertEqual(await self.turns("上海", "退出通话", "打开电话"), ["上海"])

    async def test_after_completion_short_utterances_all_reach_semantic_model(self):
        e = self.engine
        await self.turns("你好豆姐，明天到沈阳的车票")
        e.dialog.observe("answer", "T3501，二等座328元。")
        e.spoken_text = "T3501，二等座328元。"
        e.speech_ended_at = phone.time.monotonic()
        followups = ["二等座", "第三个", "这个太早了", "晚点的呢", "还有其他的吗", "换一班", "明天下午"]
        self.assertEqual(await self.turns(*followups), followups)
        self.assertEqual(self.calls[1][0]["状态"], "已完成")
        self.assertEqual(self.calls[1][0]["上次反馈"], e.spoken_text)
        self.assertEqual([value for _,value in self.calls[1:]], followups)
        self.assertEqual(len(e.dialog.changes), 3)

    async def test_pause_does_not_create_a_task_or_require_another_wake(self):
        await self.turns("你好豆姐，查车票")
        self.assertEqual(await self.turns("停止操作。", "等一下", "停一下", "暂停"), [])
        self.assertEqual(len(self.calls), 1)
        self.assertTrue(self.engine.gate.awake)
        self.assertEqual(await self.turns("继续"), ["继续"])
        self.assertEqual(self.calls[-1][0]["状态"], "操作已暂停")
        self.assertEqual(await self.turns("关闭待命", "打开电话"), [])
        self.assertIn("end", self.events)

    async def test_old_model_reply_cannot_restart_task_after_pause(self):
        e = self.engine
        e.gate = WakeGate(False)
        started = asyncio.Event()
        async def late(*args):
            started.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                return "N", ""
        e.dialog.classify = late
        e.dialog.update("开日历", True)
        worker = e.dialog.worker
        await started.wait()
        await self.turns("停止操作")
        await worker
        self.assertEqual(self.sent, [])
        self.assertTrue(e.gate.awake)

    async def test_blocked_display_only_blocks_continuation(self):
        e = self.engine
        e.host.backgroundExecution = lambda:True
        e.host.selectDisplay = lambda bg,token:"primary"
        e.device = SimpleNamespace(audit="old",touch=SimpleNamespace(window="old"))
        self.decisions.update({"继续": ("C",""), "前台执行": ("C",""), "在吗": ("R","我在。")})
        self.assertEqual(await self.turns("你好豆姐，后台查车票", "在吗", "继续"), [])
        self.assertTrue(e.route_blocked)
        self.assertIn("我在。",self.spoken)
        e.host.backgroundExecution = lambda:False
        self.assertEqual(await self.turns("打开时钟"), ["打开时钟"])
        self.assertFalse(e.route_blocked)
        self.assertFalse(e.dialog.blocked)

    async def test_explicit_primary_after_failure_recovers_original_task(self):
        e = self.engine
        e.host.backgroundExecution = lambda:True
        e.host.selectDisplay = lambda bg,token:"primary"
        e.device = SimpleNamespace(audit="old",touch=SimpleNamespace(window="old"))
        self.decisions["前台执行"] = ("C","")
        self.assertEqual(await self.turns("你好豆姐，后台查车票"), [])
        e.host.backgroundExecution = lambda:False
        restored, = await self.turns("前台执行")
        self.assertIn("查车票",restored)
        self.assertTrue(restored.endswith("前台执行"))

    async def test_partial_is_never_a_command_and_revised_text_drops_preview(self):
        d = self.engine.dialog
        self.engine.gate = WakeGate(False)
        d.update("打开电话",False)
        await d.preview
        self.assertEqual(self.sent, [])
        self.decisions["他说要打开电话"] = ("I","")
        self.assertEqual(await self.turns("他说要打开电话"), [])
        d.update("日历",False)
        await d.preview
        self.assertEqual(await self.turns("日历。"), ["日历。"])
        self.assertEqual(len(self.calls),3)

    async def test_fail_closed_and_recover_in_same_call(self):
        from phonedive_dialog import parse
        for invalid in ("", "N 打开电话", "C, N", "R", "Click"):
            with self.assertRaises(ValueError):
                parse(invalid)
        async def invalid(*args):
            raise TimeoutError()
        with patch.object(self.engine.dialog,"classify",invalid):
            self.assertEqual(await self.turns("你好豆姐，晚点的呢"), [])
            self.assertIn("再说",self.spoken[-1])
        self.assertEqual(await self.turns("今晚的车票"), ["今晚的车票"])

    async def test_credit_failure_is_announced_once_and_never_dispatched(self):
        import httpx
        from phonedive.gpt_live import LiveController
        from phonedive_dialog import VoiceDialog, NOTICES
        e = self.engine
        e.gate = WakeGate(False)
        d = e.dialog = VoiceDialog(e)
        calls = []
        def fail(request):
            calls.append(1)
            return httpx.Response(200, text='data: {"type":"error","code":"credit_balance_exhausted","message":"private"}\n\n')
        client = LiveController("test", e.emit)
        await client.close()
        client.client = httpx.AsyncClient(transport=httpx.MockTransport(fail))
        e.session.client = client
        try:
            d.update("晚点的呢", False)
            await d.preview
            self.assertEqual(self.spoken, [])
            self.assertEqual(await self.turns("晚点的呢", "再看看", "换一趟"), [])
            self.assertEqual(len(calls), 3)
            self.assertEqual(self.spoken, [NOTICES["balance"]])
            self.assertFalse(self.sink)
            self.assertNotIn("private", str(self.events))
            self.assertEqual([data["failure"] for kind,data in self.events if kind=="voice_route"], ["balance"]*3)
            async def success(*args):
                return "N", ""
            with patch.object(d, "classify", success):
                self.assertEqual(await self.turns("打开日历"), ["打开日历"])
            self.assertEqual(await self.turns("换成明天"), [])
            self.assertEqual(self.spoken, [NOTICES["balance"]]*2)
        finally:
            await client.close()

    async def test_voice_failure_categories(self):
        import httpx
        from phonedive_dialog import failure_reason, InvalidDecision
        for status, reason in [(401,"auth"),(402,"balance"),(429,"limited"),(503,"service")]:
            with self.assertRaises(httpx.HTTPStatusError) as caught:
                httpx.Response(status,request=httpx.Request("POST","https://example.org")).raise_for_status()
            self.assertEqual(failure_reason(caught.exception), reason)
        self.assertEqual(failure_reason(TimeoutError()), "timeout")
        self.assertEqual(failure_reason(httpx.ConnectError("test")), "network")
        self.assertEqual(failure_reason(InvalidDecision()), "format")

    async def test_independent_task_rotates_the_real_journal_and_rejects_stale_events(self):
        e = self.engine
        e.device = SimpleNamespace(audit="old",touch=SimpleNamespace(window="old"),trace=None)
        e.key, e.engine_options, e.retiring = "", {}, set()
        e._start_task_session()
        old = e.session
        old.update("查车票",True)
        e.dialog.observe("asr","查车票")
        e.dialog.observe("answer","T3501")
        e.accept_turn("打开时钟", "N")
        self.assertIsNot(old, e.session)
        self.assertEqual(list(e.session.turns), ["打开时钟"])
        old.emit("answer",text="stale")
        self.assertNotIn(("answer",{"text":"stale"}),self.events)
        e.task_job.cancel()
        await asyncio.gather(e.task_job,*e.retiring,return_exceptions=True)
        await e.session.close()

    async def test_no_replay_of_intervening_words_when_display_recovers(self):
        e = self.engine
        e.host.backgroundExecution = lambda:True
        e.host.selectDisplay = lambda bg,token:"primary"
        e.device = SimpleNamespace(audit="old",touch=SimpleNamespace(window="old"))
        self.decisions.update({"继续": ("C",""), "打开日历": ("C",""), "前台执行": ("C","")})
        self.assertEqual(await self.turns("你好豆姐，后台查航班", "继续", "打开日历"), [])
        e.host.backgroundExecution = lambda:False
        request, = await self.turns("前台执行")
        self.assertIn("查航班",request)
        self.assertNotIn("日历",request)
        self.assertNotIn("继续",request)

    async def test_shared_listener_takes_two_live_sentences_and_a_correction(self):
        e = self.engine
        done = asyncio.Event()
        class Source:
            async def listen(self,*args,**kwargs):
                for text in ("你好豆姐", "车票", "不对，明天下午的", "第三个"):
                    yield "final", text, 0
                done.set()
                await asyncio.Event().wait()
        self.decisions["不对，明天下午的"] = ("X", "")
        job = asyncio.create_task(phone.Conversation.listen(e.dialog, lambda:e.call_voice(Source())))
        try:
            await asyncio.wait_for(done.wait(), 1)
            if e.dialog.worker:
                await asyncio.wait_for(e.dialog.worker, 1)
            self.assertEqual(self.sent, ["车票", "不对，明天下午的", "第三个"])
            self.assertEqual(self.events.count("paused"), 1)
            self.assertEqual(self.calls[-1][0]["最近补充"], ["不对，明天下午的"])
            self.assertFalse(job.done())
        finally:
            job.cancel()
            await asyncio.gather(job,return_exceptions=True)


class VoiceBudgetTests(unittest.IsolatedAsyncioTestCase):
    def setup_dialog(self, client):
        self.events, self.spoken, self.actions = [], [], []
        engine = SimpleNamespace(
            emit=lambda k,**f:self.events.append((k,f)), session=SimpleNamespace(client=client),
            closed=False, gate=WakeGate(False), host=SimpleNamespace(voiceActive=lambda:True),
            route_blocked=False,secondary=False,interrupt_speech=lambda:None,speech_busy=lambda:False,
            speak=self.spoken.append,accept_turn=lambda w,m:self.actions.append((w,m)))
        return phone.VoiceDialog(engine)

    async def test_missing_reply_is_speech_only(self):
        from unittest.mock import AsyncMock
        client=SimpleNamespace(complete_messages=AsyncMock(side_effect=["Q","R","R 查到两班。","R","N"]))
        d=self.setup_dialog(client)
        for text in ["看看","有几班","多少"]:
            d.update(text,True)
            await d.worker
        self.assertEqual(client.complete_messages.await_count,5)
        self.assertEqual(self.spoken[:2],["你想让我具体看什么呀？","查到两班。"])
        self.assertEqual(self.actions,[])
        self.assertEqual([f.get("failure") for k,f in self.events if k=="voice_route"],[None,None,"format"])

    async def test_preview_final_and_queue_share_one_deadline(self):
        import time
        d=self.setup_dialog(None)
        async def slow(*args):
            await asyncio.sleep(.08)
            return "N",""
        d.classify=slow
        async def failed():
            await asyncio.sleep(.04)
            return None
        d.preview=asyncio.create_task(failed())
        d.preview_started=True
        d.preview_key=(d.context(),"测试")
        with patch("phonedive_dialog.TURN_BUDGET",.06):
            start=time.monotonic()
            d.update("测试",True)
            d.update("下一句",True)
            await d.worker
            self.assertLess(time.monotonic()-start,.15)
        self.assertEqual(self.actions,[])
        self.assertEqual([f.get("failure") for k,f in self.events if k=="voice_route"],["timeout","timeout"])
        self.assertEqual(len(self.spoken),1)
