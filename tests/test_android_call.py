"""Call facade and provider wire tests. No microphone, audio output or network."""
import asyncio
import base64
import importlib.util
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

folder=Path(__file__).parents[1]/"android/python"
sys.path.insert(0,str(folder))
from phonedive_voice import WakeGate, speech_text, doubao_pcm, bailian_pcm
import phonedive_android as native


class WakeTests(unittest.TestCase):
    def test_unaddressed_speech_is_not_forwarded(self):
        gate=WakeGate(True)
        self.assertEqual(gate.accept("天气很好",True),(None,False))
        self.assertEqual(gate.accept("不要说你好豆姐",True),(None,False))
        self.assertFalse(gate.awake)

    def test_partial_wake_revisions_strip_prefix_once_per_sentence(self):
        gate=WakeGate(True)
        self.assertEqual(gate.accept("你好",False),(None,False))
        self.assertEqual(gate.accept("你好，豆姐",False),(None,True))
        self.assertEqual(gate.accept("你好，豆姐，打开设置",False),("打开设置",False))
        self.assertEqual(gate.accept("你好豆姐，打开系统设置。",True),("打开系统设置。",False))
        self.assertEqual(gate.accept("再看看版本",True),("再看看版本",False))

    def test_wake_revised_homophone_and_merged_background(self):
        gate=WakeGate(True)
        self.assertEqual(gate.accept("他说你好逗姐，打开日历",True),(None,False))
        self.assertEqual(gate.accept("天气很好。你好，豆姐，唱",False),(None,True))
        self.assertEqual(gate.accept("天气很好。你好，逗姐，查天气",False),("查天气",False))
        self.assertEqual(gate.accept("天气很好。你好，逗姐，查天气。",True),("查天气。",False))
        gate.rearm()
        self.assertEqual(gate.accept("你好都解",True),(None,True))
        self.assertEqual(gate.accept("打开时钟",False),("打开时钟",False))

    def test_alias_and_idle_only_rearm(self):
        now=[0.0];gate=WakeGate(True,lambda:now[0])
        self.assertEqual(gate.accept("你好豆洁",True),(None,True))
        now[0]=60
        self.assertFalse(gate.standby_if_idle(False,False))
        self.assertFalse(gate.standby_if_idle(True,True))
        self.assertTrue(gate.standby_if_idle(True,False))
        self.assertEqual(gate.accept("继续",True),(None,False))

    def test_presentation_removes_markup_without_rewriting_answer(self):
        self.assertEqual(speech_text("## 结果\nAndroid **15**，见[详情](https://example.com)。"),"结果\nAndroid 15，见详情。")


class ProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_tts3_cloned_voice_jsonl_and_pcm_protocol(self):
        rows=[{"event":"ready"},{"event":"audio","audio":base64.b64encode(b"\x01\x00").decode()},
              {"event":"final","is_final":True,"reason":"TTS_STREAM_FINAL_REASON_CLOSED"}]
        calls=[]
        class Response:
            status_code=200
            async def __aenter__(self):return self
            async def __aexit__(self,*args):pass
            async def aiter_lines(self):
                for row in rows:yield json.dumps(row)
        class Client:
            def __init__(self,**kwargs):pass
            async def __aenter__(self):return self
            async def __aexit__(self,*args):pass
            def stream(self,*args,**kwargs):calls.append((args,kwargs));return Response()
        with patch("phonedive_voice.httpx.AsyncClient",Client):
            result=[v async for v in doubao_pcm("**已完成**","test-secret","ICL_a/b","doubao-seed-tts-3.0")]
            self.assertEqual(result,[b"\x01\x00"])
            args,request=calls[0]
            self.assertTrue(args[1].endswith("/ICL_a%2Fb/streaming"))
            self.assertEqual(request["json"]["model_id"],"doubao-seed-tts-3.0")
            self.assertEqual(request["json"]["text"],"已完成")
            self.assertEqual(request["json"]["output_format"],{"format":"pcm","sample_rate":24000})
            self.assertTrue(request["json"]["voice_settings"]["similarity_boost"])
            self.assertNotIn("X-Api-Resource-Id",request["headers"])
            rows.pop()
            with self.assertRaisesRegex(RuntimeError,"提前结束"):
                [v async for v in doubao_pcm("结果","test-secret","voice","doubao-seed-tts-3.0")]
            rows[:]=[{"event":"error","error":{"message":"test-secret"}}]
            with self.assertRaises(RuntimeError) as error:
                [v async for v in doubao_pcm("结果","test-secret","voice","doubao-seed-tts-3.0")]
            self.assertNotIn("test-secret",str(error.exception))

    async def test_doubao_sse_and_json_chunks_use_official_headers(self):
        rows=["data: "+json.dumps({"code":0,"data":base64.b64encode(b"\x01\x00").decode()}),json.dumps({"code":20000000})]
        captured={}
        class Response:
            status_code=200
            async def __aenter__(self):return self
            async def __aexit__(self,*args):pass
            async def aiter_lines(self):
                for row in rows:yield row
        class Client:
            def __init__(self,**kwargs):pass
            async def __aenter__(self):return self
            async def __aexit__(self,*args):pass
            def stream(self,*args,**kwargs):captured.update(kwargs);return Response()
        with patch("phonedive_voice.httpx.AsyncClient",Client):
            self.assertEqual([v async for v in doubao_pcm("结果","test")],[b"\x01\x00"])
        self.assertEqual(captured["headers"]["X-Api-Resource-Id"],"seed-tts-2.0")
        self.assertEqual(captured["json"]["req_params"]["audio_params"]["format"],"pcm")

    async def test_bailian_waits_for_ready_and_sends_exact_plain_text(self):
        rows=asyncio.Queue();actions=[]
        class Socket:
            async def __aenter__(self):return self
            async def __aexit__(self,*args):pass
            async def send(self,value):
                data=json.loads(value);actions.append(data);ident=data["header"]["task_id"]
                if data["header"]["action"]=="run-task":await rows.put(json.dumps({"header":{"event":"task-started","task_id":ident}}))
                if data["header"]["action"]=="finish-task":
                    await rows.put(b"\x01\x00");await rows.put(json.dumps({"header":{"event":"task-finished","task_id":ident}}))
            async def recv(self):return await rows.get()
        with patch("phonedive_voice.connect",return_value=Socket()):
            self.assertEqual([v async for v in bailian_pcm("**十五**","test")],[b"\x01\x00"])
        self.assertEqual([a["header"]["action"] for a in actions],["run-task","continue-task","finish-task"])
        self.assertEqual(actions[1]["payload"]["input"]["text"],"十五")

    async def test_quiet_gate_prevents_provider_and_audio_track_start(self):
        class Host:
            def speechAllowed(self):return False
        engine=native.Engine.__new__(native.Engine);engine.host=Host();events=[]
        engine.emit=lambda kind,**value:events.append((kind,value))
        with patch("phonedive_android.doubao_pcm") as provider:
            await engine._speak("结果",1,1)
            provider.assert_not_called()
        self.assertEqual(events[0][0],"speech_status")

    async def test_barge_in_revokes_late_audio_and_clears_visual_state(self):
        class Host:
            epoch=0
            writes=[]
            def speechStop(self):self.epoch+=1;return self.epoch
            def speechReserve(self,token):return self.speechStop()
            def speechAllowed(self):return True
            def voiceOptions(self):return json.dumps({"provider":"doubao"})
            def speechKey(self):return "test"
            def speechBegin(self,epoch,rate,token):return epoch==self.epoch
            def speechChunk(self,epoch,data,token):
                if epoch!=self.epoch:return False
                self.writes.append(data);return True
            def speechFinish(self,epoch):pass
        ready=asyncio.Event();hold=asyncio.Event()
        async def source(*args):
            yield b"\x01\x00"*800
            ready.set();await hold.wait()
            yield b"\x02\x00"*800
        engine=native.Engine.__new__(native.Engine);engine.host=Host();engine.closed=False;engine.loop=asyncio.get_running_loop();engine.speech_epoch=0;engine.speech_task=None;engine.token=1
        events=[];engine.emit=lambda kind,**value:events.append((kind,value))
        with patch("phonedive_android.doubao_pcm",source):
            engine.speak("已完成")
            await asyncio.wait_for(ready.wait(),1)
            old=engine.speech_task;engine.interrupt_speech();hold.set()
            await asyncio.gather(old,return_exceptions=True)
        self.assertEqual(len(engine.host.writes),1)
        self.assertIn(("speaking",{"on":False}),events)
        self.assertIn(("output_level",{"level":0}),events)


class CallRoutingTests(unittest.IsolatedAsyncioTestCase):
    async def test_wake_only_greets_without_starting_a_phone_task(self):
        class Source:
            async def listen(self,*args,**kwargs):
                yield "ready","",0
                yield "start","",.1
                yield "partial","你好",.2
                yield "final","你好豆姐。",.5
        engine=native.Engine.__new__(native.Engine);engine.gate=WakeGate(True)
        events=[];spoken=[];engine.emit=lambda kind,**value:events.append((kind,value))
        engine.speak=spoken.append;engine.interrupt_speech=lambda:None
        output=[row async for row in engine.call_voice(Source()).listen()]
        self.assertEqual([row[0] for row in output],["ready","start"])
        self.assertEqual(len(spoken),1)
        self.assertIn(spoken[0],native.ACKNOWLEDGEMENTS)
        self.assertEqual(events,[("wake",{"standby":False})])

    async def test_wake_with_command_acknowledges_once_and_preserves_command(self):
        class Source:
            async def listen(self,*args,**kwargs):
                yield "partial","你好豆姐，打开",.2
                yield "final","你好豆姐，打开设置。",.5
                yield "final","查看版本。",1
        engine=native.Engine.__new__(native.Engine);engine.gate=WakeGate(True)
        spoken=[];engine.emit=lambda *args,**kwargs:None
        engine.speak=spoken.append;engine.interrupt_speech=lambda:None
        output=[row async for row in engine.call_voice(Source()).listen()]
        self.assertEqual([row[1] for row in output],["打开设置。","查看版本。"])
        self.assertEqual(len(spoken),1)
        self.assertIn(spoken[0],native.ACKNOWLEDGEMENTS)


class ExplicitSessionTests(unittest.IsolatedAsyncioTestCase):
    async def test_button_session_starts_awake_and_does_not_rearm_on_idle(self):
        import threading
        from types import SimpleNamespace
        engine=native.Engine.__new__(native.Engine)
        engine.lock=threading.Lock();engine.closed=False;engine.voice=None
        engine.gate=WakeGate(True);engine.loop=asyncio.get_running_loop()
        engine.host=SimpleNamespace(voiceActive=lambda:True,voiceKey=lambda:"fixture")
        async def listen(source):await asyncio.Event().wait()
        engine.session=SimpleNamespace(listen=listen,idle=True)
        events=[];engine.emit=lambda kind,**fields:events.append((kind,fields))
        engine.dialog=native.VoiceDialog(engine)
        engine.start_voice();await asyncio.sleep(0)
        self.assertTrue(engine.gate.awake)
        self.assertFalse(engine.greeting_pending)
        engine.voice.cancel();await asyncio.gather(engine.voice,return_exceptions=True)
        engine.audio_feed=None
        engine.gate.standby_if_idle=lambda *a:(_ for _ in ()).throw(AssertionError("manual session must not rearm"))
        job=asyncio.create_task(engine.audio_events());await asyncio.sleep(.06);job.cancel();await asyncio.gather(job,return_exceptions=True)
        self.assertEqual(events,[("wake",{"standby":False,"reason":"start"})])

    async def test_no_greeting_and_routine_progress_is_text_only(self):
        from types import SimpleNamespace
        engine=native.Engine.__new__(native.Engine);engine.greeting_pending=True
        output=[];spoken=[];engine.host=SimpleNamespace(event=lambda value,token:output.append(json.loads(value)),voiceActive=lambda:True)
        engine.speak=spoken.append;engine.token=1;engine.gate=WakeGate(False);engine.last_feedback_at=0
        engine.emit("listening",text="正在听");engine.emit("listening",text="正在听")
        self.assertEqual(spoken,[])
        with patch("phonedive_android.time.monotonic",return_value=100):engine.emit("user_feedback",text="完成一项")
        with patch("phonedive_android.time.monotonic",return_value=101):engine.emit("user_feedback",text="点击下一步")
        self.assertEqual(sum(x["kind"]=="user_feedback" for x in output),1)
        self.assertEqual(spoken,[])


class PlaybackEchoTests(unittest.TestCase):
    def test_own_sentence_is_filtered_but_stop_and_new_commands_are_not(self):
        from phonedive_voice import playback_echo
        self.assertTrue(playback_echo("今天想让我帮你做点什么？","你好呀，今天想让我帮你做点什么？"))
        self.assertFalse(playback_echo("停止","你好呀，今天想让我帮你做点什么？"))
        self.assertFalse(playback_echo("打开携程查机票","你好呀，今天想让我帮你做点什么？"))


class DirectTaskInputTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from types import SimpleNamespace
        self.bg = False
        self.rows, self.events, self.spoken = [], [], []
        self.e = e = native.Engine.__new__(native.Engine)
        e.host = SimpleNamespace(voiceActive=lambda:True, backgroundExecution=lambda:self.bg,
            selectDisplay=lambda target, token:"display:7" if target else "primary",
            displayAlive=lambda:True, event=lambda raw,t:self.events.append(json.loads(raw)))
        e.video = native.NativeVideo(e.host,1)
        e.device = SimpleNamespace(trace=None,audit=None,touch=SimpleNamespace(window=""))
        e.closed = e.route_blocked = e.secondary = False
        e.gate = WakeGate(False)
        e.token=1
        e.dialog=native.VoiceDialog(e)
        e.dialog.update=lambda *a:self.fail("voice classifier must not run")
        e.interrupt_speech=lambda:None
        e.speak=self.spoken.append
        e.session=SimpleNamespace(pause=lambda:None,update=lambda w,f,typed=False:self.rows.append((w,f,e.secondary)))

    async def test_immediate_revisions_and_second_task_without_manual_restart(self):
        e=self.e
        d=native.TaskInput(e)
        d.update("打开携程",False)
        self.assertEqual(self.rows,[("打开携程",False,False)])
        d.update("打开携程查机票",False)
        d.update("打开携程查机票，后台执行",True)
        self.assertEqual(len(self.rows),2)
        self.assertFalse(e.secondary)
        self.assertTrue(self.rows[-1][1])
        self.assertEqual([v["standby"] for v in self.events if v["kind"]=="input_complete"],[])
        e.emit("user_feedback",text="在查了")
        self.assertFalse(self.spoken)
        e.emit("answer",text="找到两趟车。")
        self.assertEqual(len(self.spoken),1)
        d.update("再看看明天",True)
        self.assertEqual(self.rows[-1],("再看看明天",True,False))

    async def test_standby_single_wake_covers_followups_and_goodbye(self):
        e=self.e
        self.bg=True
        e.gate=WakeGate(True)
        class ASR:
            async def listen(self):
                for k,v in [("final","背景音"),("partial","你好豆姐，打开携程"),
                            ("final","你好豆姐，打开携程，前台执行"),("final","改成明天"),
                            ("final","打开时钟"),("final","再见"),("final","旁人说话")]:
                    yield k,v,0
        d=native.TaskInput(e)
        async for kind,words,_ in e.task_voice(ASR()).listen():
            d.update(words,kind=="final")
        self.assertEqual(self.rows,[("打开携程",False,True),("打开携程，前台执行",True,True),("改成明天",True,True),("打开时钟",True,True)])
        self.assertFalse(e.gate.awake)
        self.assertEqual(self.spoken,[])
        e.emit("question",text="选哪一趟？")
        e.emit("error",text="连接失败")
        self.assertEqual(self.spoken,[])

    async def test_secondary_missing_never_drives_primary(self):
        self.bg=True
        self.e.host.selectDisplay=lambda target,token:"primary"
        native.TaskInput(self.e).update("打开日历",True)
        self.assertFalse(self.rows)
        self.assertTrue(self.e.video.suspended)
        self.assertTrue(self.e.route_blocked)
        self.assertFalse(self.spoken)

    async def test_typed_input_uses_switch_even_if_text_mentions_another_display(self):
        self.bg=True
        self.e._submit_text("前台执行",True,True)
        self.bg=False
        self.e._submit_text("后台执行",True,True)
        self.assertEqual(self.rows,[("前台执行",True,True),("后台执行",True,False)])

    async def test_shared_actor_starts_before_recognizer_sends_final(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock
        import asyncio
        e=self.e
        e.device.apps="时钟"
        e.device.observe=AsyncMock(return_value=SimpleNamespace(
            label="桌面", anchors=[], image={"type":"image_url","image_url":{"url":"fixture"}}))
        e.device.touch.interrupt=lambda:None
        e.session=c=native.Conversation(e.device,e.emit,None)
        c.client=AsyncMock()
        actor_started=asyncio.Event()
        allow_final=asyncio.Event()
        sent_final=asyncio.Event()
        requests=[]
        async def request(messages,lane,*args,**kwargs):
            if lane=="actor":
                requests.append((c.current,c.finished))
                actor_started.set()
            await asyncio.Event().wait()
        c.request=request
        e.gate=WakeGate(True)
        class Stream:
            async def listen(self,*args,**kwargs):
                yield "ready","",0
                yield "partial","你好豆姐，打开时钟",.1
                await allow_final.wait()
                yield "final","你好豆姐，打开时钟看时间",.3
                sent_final.set()
                await asyncio.Event().wait()
        jobs=[asyncio.create_task(c.run()),asyncio.create_task(
            native.Conversation.listen(native.TaskInput(e),lambda:e.task_voice(Stream())))]
        try:
            await asyncio.wait_for(actor_started.wait(),1)
            self.assertEqual(requests,[("打开时钟",False)])
            allow_final.set()
            await asyncio.wait_for(sent_final.wait(),1)
            self.assertEqual(c.current,"打开时钟看时间")
            self.assertTrue(c.finished)
            self.assertFalse(c.idle)
            self.assertTrue(e.gate.awake)
        finally:
            for job in jobs:job.cancel()
            await asyncio.gather(*jobs,return_exceptions=True)
            await c.close()

    async def test_revised_address_cancels_partial_command_but_keeps_listening(self):
        e=self.e
        e.gate=WakeGate(True)
        paused=[]
        e.session.pause=lambda:paused.append(True)
        class ASR:
            async def listen(self):
                yield "partial","你好豆姐，打开时钟",0
                yield "final","你好的解释是打招呼",0
                yield "final","打开其他应用",0
        d=native.TaskInput(e)
        async for k,v,_ in e.task_voice(ASR(),d).listen():
            d.update(v,k=="final")
        self.assertEqual(paused,[True])
        self.assertFalse(d.started)
        self.assertTrue(e.gate.awake)
        self.assertEqual(self.rows,[("打开时钟",False,False),("打开其他应用",True,False)])
        self.assertEqual([r["kind"] for r in self.events if r["kind"] in ("wake_revision","input_complete")],["wake_revision"])

    async def test_acknowledged_wake_survives_changed_or_missing_final(self):
        e=self.e
        for final in ("你好，豆街。","你好，杜姐！","你好，豆。","你好，豆姐呀。","",None):
            with self.subTest(final=final):
                self.rows.clear()
                self.events.clear()
                e.gate=WakeGate(True)
                class ASR:
                    async def listen(self):
                        yield "partial","你好豆姐",0
                        if final is None:
                            yield "ready","",0
                        else:
                            yield "final",final,0
                        yield "partial","打开时钟",0
                        yield "final","打开时钟",0
                d=native.TaskInput(e)
                async for k,v,_ in e.task_voice(ASR(),d).listen():
                    if k in ("partial","final"):
                        d.update(v,k=="final")
                self.assertEqual(self.rows,[("打开时钟",False,False),("打开时钟",True,False)])
                self.assertTrue(e.gate.awake)
                self.assertEqual([r["standby"] for r in self.events if r["kind"] in ("wake","input_complete")],[False])

    async def test_second_wake_is_not_a_command_and_goodbye_still_rearms(self):
        e=self.e
        e.gate=WakeGate(True)
        class ASR:
            async def listen(self):
                yield "partial","你好豆姐",0
                yield "final","你好，豆街。",0
                yield "partial","你好",0
                yield "final","你好豆姐。",0
                yield "final","北京",0
                yield "final","再见",0
                yield "final","再看看",0
        d=native.TaskInput(e)
        async for k,v,_ in e.task_voice(ASR(),d).listen():
            d.update(v,k=="final")
        self.assertEqual(self.rows,[("北京",True,False)])
        self.assertFalse(e.gate.awake)
        self.assertEqual([r["reason"] for r in self.events if r["kind"]=="input_complete"],["spoken_end"])

    async def test_burst_coalesces_latest_partial_and_final_cancels_timer(self):
        d=native.TaskInput(self.e)
        d.INTERVAL=.04
        d.update("查",False)
        self.assertFalse(self.rows)
        for text in ["查票","查票明","查票明天","查票明天"]:
            d.update(text,False)
        self.assertEqual(self.rows,[("查票",False,False)])
        await asyncio.sleep(.065)
        self.assertEqual(self.rows[-1],("查票明天",False,False))
        d.update("改为后天",False)
        d.update("改为周五",True)
        d.update("好",True)
        await asyncio.sleep(.065)
        self.assertEqual([r[0] for r in self.rows],["查票","查票明天","改为周五","好"])

    async def test_confirmation_and_new_task_in_one_shared_conversation(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock
        import time
        e=self.e
        e.device.apps="携程"
        e.device.observe=AsyncMock(return_value=SimpleNamespace(
            label="车次", anchors=[], image={"type":"image_url","image_url":{"url":"fixture"}}))
        e.device.touch.interrupt=lambda:None
        shot=e.device.observe.return_value
        shot.normalized=lambda:shot
        e.session=c=native.Conversation(e.device,e.emit,None,flash_model="qwen4-35b-a3b")
        self.addAsyncCleanup(c.close)
        c.client=AsyncMock()
        c.request=AsyncMock(return_value="F")
        c.verify=AsyncMock(side_effect=["?从哪出发？","=有两趟。","=下午有一趟。"])
        e.gate=WakeGate(True)
        d=native.TaskInput(e)
        class ASR:
            async def listen(self):
                for text in ["你好豆姐，帮我查票","北京","再看看下午的"]:
                    yield "final",text,0
        async for k,v,_ in e.task_voice(ASR(),d).listen():
            d.update(v,True)
            self.assertFalse(c.idle)
            c.last_plan=time.monotonic()
            await c.step()
            self.assertTrue(c.idle)
            self.assertTrue(e.gate.awake)
        self.assertEqual([x["kind"] for x in self.events if x["kind"] in ("question","answer","input_complete")],["question","answer","answer"])
        self.assertEqual(list(c.turns),["帮我查票","北京","再看看下午的"])

    async def test_pause_and_playback_leave_listener_open(self):
        e=self.e
        e.gate=WakeGate(True)
        e.spoken_text="上午有二等座，下午没有余票。"
        e.speech_busy=lambda:True
        d=native.TaskInput(e)
        class ASR:
            async def listen(self):
                for text in ["你好豆姐","上午有二等座，下午没有余票。","二等座","暂停操作","再看明天"]:
                    yield "final",text,0
        async for k,v,_ in e.task_voice(ASR(),d).listen():
            d.update(v,True)
        self.assertEqual([r[0] for r in self.rows],["二等座","再看明天"])
        self.assertTrue(e.gate.awake)


class SpokenAddressTests(unittest.TestCase):
    def test_address_separator_matrix_retains_original_command(self):
        for stem in ("你好豆姐","你好都解","您好逗姐","你号斗街","泥豪抖洁","倪好痘婕","你好杜杰","妳好豆姐"):
            for sep in ("", " ", "，", ":", "！", "…", "·", "——", "\u200b", "💬", "\n", "!？/［］"):
                with self.subTest(stem=stem,sep=sep):
                    gate=WakeGate(True)
                    address="「"+sep.join(stem)+"」"+sep
                    self.assertEqual(gate.accept(address,False),(None,True))
                    self.assertEqual(gate.accept(address+"查 G123，明天 08:15。",True),("查 G123，明天 08:15。",False))
                    self.assertEqual(gate.accept("北京",True),("北京",False))

    def test_mixed_scripts_custom_phrase_and_non_commands(self):
        for phrase in ("嗯，nǐ hǎo dòu jiě","ＮＩＨＡＯｄｏｕＪｉｅ","哎 你好dou姐", "你好豆姐---", "你好豆姐姐啊！"):
            with self.subTest(phrase=phrase):
                self.assertEqual(WakeGate(True).accept(phrase,True),(None,True))
        for phrase in ("豆姐","你好","好豆姐","你好，豆包","你好，豆浆","请你别说你好豆姐","他在叫你好豆姐","你好吗","帮我回复你好豆姐"):
            self.assertEqual(WakeGate(True).accept(phrase,True),(None,False),phrase)
        gate=WakeGate(True,custom_phrase="小，星星")
        self.assertEqual(gate.accept("你好，豆姐",True),(None,False))
        self.assertEqual(gate.accept("小…星。星！查 B-2",True),("查 B-2",True))

    def test_split_address_expires_and_revisions_do_not_duplicate(self):
        now=[0.]
        gate=WakeGate(True,lambda:now[0])
        self.assertEqual(gate.accept("你好。",True),(None,False))
        now[0]+=3
        self.assertEqual(gate.accept("豆姐",True),(None,False))
        for segment in ("你。","好，","豆..."):
            now[0]+=.45
            self.assertEqual(gate.accept(segment,True),(None,False))
        self.assertEqual(gate.accept("姐，打开",False),("打开",True))
        self.assertEqual(gate.accept("洁，打开时钟。",True),("打开时钟。",False))
        self.assertEqual(gate.accept("给他回复你好豆姐",True),("给他回复你好豆姐",False))
        gate.rearm()
        self.assertEqual(gate.accept("继续",True),(None,False))
