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
        self.assertEqual(gate.accept("不要说你好豆包",True),(None,False))
        self.assertFalse(gate.awake)

    def test_partial_wake_revisions_strip_prefix_once_per_sentence(self):
        gate=WakeGate(True)
        self.assertEqual(gate.accept("你好",False),(None,False))
        self.assertEqual(gate.accept("你好，豆包",False),(None,True))
        self.assertEqual(gate.accept("你好，豆包，打开设置",False),("打开设置",False))
        self.assertEqual(gate.accept("你好豆包，打开系统设置。",True),("打开系统设置。",False))
        self.assertEqual(gate.accept("再看看版本",True),("再看看版本",False))

    def test_alias_and_idle_only_rearm(self):
        now=[0.0];gate=WakeGate(True,lambda:now[0])
        self.assertEqual(gate.accept("你好多宝",True),(None,True))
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
                yield "final","你好豆包。",.5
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
                yield "partial","你好豆包，打开",.2
                yield "final","你好豆包，打开设置。",.5
                yield "final","查看版本。",1
        engine=native.Engine.__new__(native.Engine);engine.gate=WakeGate(True)
        spoken=[];engine.emit=lambda *args,**kwargs:None
        engine.speak=spoken.append;engine.interrupt_speech=lambda:None
        output=[row async for row in engine.call_voice(Source()).listen()]
        self.assertEqual([row[1] for row in output],["打开","打开设置。","查看版本。"])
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
        engine.start_voice();await asyncio.sleep(0)
        self.assertTrue(engine.gate.awake)
        self.assertTrue(engine.greeting_pending)
        engine.voice.cancel();await asyncio.gather(engine.voice,return_exceptions=True)
        engine.audio_feed=None
        engine.gate.standby_if_idle=lambda *a:(_ for _ in ()).throw(AssertionError("manual session must not rearm"))
        job=asyncio.create_task(engine.audio_events());await asyncio.sleep(.06);job.cancel();await asyncio.gather(job,return_exceptions=True)
        self.assertEqual(events,[("wake",{"standby":False})])

    async def test_opening_once_and_routine_progress_is_not_spoken(self):
        from types import SimpleNamespace
        engine=native.Engine.__new__(native.Engine);engine.greeting_pending=True
        output=[];spoken=[];engine.host=SimpleNamespace(event=lambda value,token:output.append(json.loads(value)),voiceActive=lambda:True)
        engine.speak=spoken.append;engine.token=1;engine.gate=WakeGate(False);engine.last_feedback_at=0
        engine.emit("listening",text="正在听");engine.emit("listening",text="正在听")
        self.assertEqual(len(spoken),1);self.assertIn(spoken[0],native.OPENING_GREETINGS)
        with patch("phonedive_android.time.monotonic",return_value=100):engine.emit("user_feedback",text="完成一项")
        with patch("phonedive_android.time.monotonic",return_value=101):engine.emit("user_feedback",text="点击下一步")
        self.assertEqual(sum(x["kind"]=="user_feedback" for x in output),1)
        self.assertEqual(len(spoken),1)


class PlaybackEchoTests(unittest.TestCase):
    def test_own_sentence_is_filtered_but_stop_and_new_commands_are_not(self):
        from phonedive_voice import playback_echo
        self.assertTrue(playback_echo("今天想让我帮你做点什么？","你好呀，今天想让我帮你做点什么？"))
        self.assertFalse(playback_echo("停止","你好呀，今天想让我帮你做点什么？"))
        self.assertFalse(playback_echo("打开携程查机票","你好呀，今天想让我帮你做点什么？"))
