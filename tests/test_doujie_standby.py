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
        e.host = SimpleNamespace(voiceActive=lambda: True,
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

    async def turns(self, *words):
        return [text async for _, text, _ in self.engine.call_voice(RecordedTurns(*words)).listen()]

    async def test_repeated_wakes_and_goodbyes_never_become_tasks(self):
        for end in ["好啦，拜拜。","豆包关闭", "退出", "再见。", "拜拜！", "结束通话", "豆包，退出吧"]:
            got = await self.turns("背景里的声音", "你好，豆包！", "打开日历", "退出这个应用", "~拜", end, "打开相册")
            self.assertEqual(got, ["打开日历", "退出这个应用"])
            self.assertFalse(self.engine.gate.awake)
            self.assertTrue(self.engine.video.suspended)
            self.assertEqual(self.events[-1], ("wake", {"standby": True}))
        self.assertNotIn("end", self.events)
        self.assertEqual(self.events.count("paused"), 7)
        self.assertEqual(await self.turns("你好豆包，查机票"), ["查机票"])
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
        self.assertEqual(await self.turns("停止"), ["停止"])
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
