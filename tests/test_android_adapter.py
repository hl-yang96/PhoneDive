"""Shipped Android adapter against the actual shared observation/action pipeline."""
import asyncio
import base64
import io
import importlib.util
import json
from pathlib import Path
import time
import sys
import unittest
from PIL import Image, ImageDraw
from phonedive.native_android import Android, model_point
from phonedive.native_session import Conversation

path = Path(__file__).parents[1] / "android/python/phonedive_android.py"
sys.path.insert(0, str(path.parent))
spec = importlib.util.spec_from_file_location("phonedive_android", path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class Host:
    def __init__(self):
        self.launched = False
        self.calls = []
        self.epoch = 0
        self.result = {"applied": True}
        self.window_id = "example.app/7"

    def cancelMotion(self, epoch):
        self.epoch = epoch

    def inventory(self):
        return json.dumps({"example.app": "Example"})

    def window(self):
        return self.window_id

    def resolve(self, package):
        return "example.app/.Main"

    def launch(self, component, token, window):
        self.launched = True
        return True

    def gesture(self, args, token):
        self.calls.append(json.loads(args))
        return json.dumps(self.result)


def fixture():
    host = Host()
    image = Image.new("RGB", (360, 800), "#172134")
    ImageDraw.Draw(image).text((30, 100), "Example public content", fill="white")
    image.info["native_window"] = host.window_id
    image.info["native_rows"] = [
        {"text": "Example public content", "bounds": [30, 100, 300, 130]}
    ]

    class Video:
        error = None

        def latest(self):
            return 1, time.monotonic(), image.copy()

    device = module.NativeAndroid(host, Video(), 1)
    device.load()
    return device, host


class AdapterTests(unittest.IsolatedAsyncioTestCase):
    async def test_rgba_transport_preserves_colors_and_deduplicates_source_frames(self):
        from types import SimpleNamespace
        image=Image.new("RGBA",(30,60),(17,123,231,255))
        class CaptureHost:
            def captureFrame(self):
                return SimpleNamespace(metadata=json.dumps(dict(format="RGBA",width=30,height=60,
                    window="app/1",capture_id="stream:7",age_ms=4)),pixels=image.tobytes())
        video=module.NativeVideo(CaptureHost(),1);job=asyncio.create_task(video.poll())
        try:
            for _ in range(20):
                if video.latest():break
                await asyncio.sleep(.01)
            await asyncio.sleep(.04)
            seq,stamp,decoded=video.latest()
            self.assertEqual(seq,1)
            self.assertEqual(decoded.getpixel((4,8)),(17,123,231))
            self.assertEqual(decoded.info["capture_metrics"]["transport"],"rgba")
            self.assertEqual(decoded.info["native_window"],"app/1")
        finally:
            job.cancel();await asyncio.gather(job,return_exceptions=True)

    async def test_continuous_pixel_stream_retains_latest_frame_like_desktop(self):
        buffer=io.BytesIO();Image.new("RGB",(30,60),"white").save(buffer,format="PNG")
        class CaptureHost:
            calls=0
            def capture(self):
                self.calls+=1
                return json.dumps(dict(image=base64.b64encode(buffer.getvalue()).decode(),window="app/1"))
        host=CaptureHost();video=module.NativeVideo(host,1)
        job=asyncio.create_task(video.poll())
        try:
            for _ in range(30):
                if host.calls>=2:break
                await asyncio.sleep(.02)
            self.assertGreaterEqual(host.calls,2)
            self.assertIsNotNone(video.latest())
            job.cancel();await asyncio.gather(job,return_exceptions=True)
            seq,stamp,image=video.frame
            video.frame=(seq,time.monotonic()-2,image)
            self.assertIsNotNone(video.latest())  # no Android-only 1.2 s expiry
        finally:
            job.cancel();await asyncio.gather(job,return_exceptions=True)

    async def test_action_and_post_action_observation_are_shared_without_override(self):
        self.assertIs(module.NativeAndroid.act,Android.act)
        self.assertIs(module.NativeAndroid.refreshed,Android.refreshed)
        self.assertIs(module.NativeAndroid.prepare,Android.prepare)
        self.assertIs(module.NativeAndroid.review_observation,Android.review_observation)
        device,host=fixture();self.addCleanup(device.close)
        device.v.invalidate=lambda:self.fail("Android must not discard the stream after action")
        shot=await device.observe()
        result=await device.act(shot,"A Example",lambda:True,lambda *a,**kw:None)
        self.assertTrue(result.startswith("已派发"))

    async def test_video_invalidation_discards_capture_already_in_flight(self):
        import threading
        entered,release=threading.Event(),threading.Event()
        buffer=io.BytesIO();Image.new("RGB",(30,60),"white").save(buffer,format="PNG")
        class CaptureHost:
            calls=0
            def capture(self):
                self.calls+=1;window="old" if self.calls==1 else "new"
                if self.calls==1:entered.set();release.wait(2)
                return json.dumps(dict(image=base64.b64encode(buffer.getvalue()).decode(),rows=[],window=window,age_ms=5))
        video=module.NativeVideo(CaptureHost(),1);job=asyncio.create_task(video.poll())
        try:
            await asyncio.to_thread(entered.wait,1);video.invalidate();release.set()
            for _ in range(50):
                frame=video.latest()
                if frame:break
                await asyncio.sleep(.02)
            self.assertEqual(frame[2].info["native_window"],"new")
            self.assertLess(time.monotonic()-frame[1],.2)
        finally:
            release.set();job.cancel();await asyncio.gather(job,return_exceptions=True)

    async def test_native_audit_runs_same_shared_classes_without_desktop_ocr(self):
        device, host = fixture()
        self.addCleanup(device.close)
        shot = await device.observe()
        self.assertEqual(shot.frame.window, "example.app/7")
        self.assertEqual(shot.rows, [])
        self.assertIs(module.Conversation, Conversation)
        self.assertIs(module.NativeAndroid.__bases__[0], Android)
        result = await device.act(shot, "A Example", lambda: True, lambda *a, **kw: None)
        self.assertTrue(result.startswith("已派发"), result)
        self.assertTrue(host.launched)

    async def test_visual_mode_has_same_shared_tap_behavior_on_both_adapters(self):
        native,host=fixture();native.edge=None;self.addCleanup(native.close)
        desktop=Android(None,native.v,touch=module.NativeTouch(host,1),text_audit=False)
        desktop.window=host.window
        desktop.read_rows=lambda frame:[]
        desktop.tool=desktop.read_rows
        self.addCleanup(desktop.close)
        for device in (desktop,native):
            shot=await device.observe()
            result=await device.act(shot,"T 144 400 普通按钮",lambda:True,lambda *a,**kw:None)
            self.assertTrue(result.startswith("已派发"),result)
        self.assertEqual(host.calls[0]["start"],host.calls[1]["start"])
        self.assertEqual(host.calls[0]["size"],host.calls[1]["size"])
        default=Android(None,native.v,touch=module.NativeTouch(host,1))
        self.addCleanup(default.close)
        self.assertIsNotNone(default.check_touch([], (10,20)))

    async def test_model_coordinates_reach_native_pixels_and_epoch(self):
        device, host = fixture()
        self.addCleanup(device.close)
        shot = await device.observe()
        result = await device.act(shot, "T 100 200 public label", lambda: True, lambda *a, **kw: None)
        self.assertTrue(result.startswith("已派发"), result)
        self.assertEqual(host.calls[0]["size"], [360, 800])
        self.assertEqual(host.calls[0]["start"], list(model_point((360, 800), 100, 200, shot.pixels)))
        self.assertEqual(host.calls[0]["epoch"], host.epoch)

    async def test_android_page_turns_have_overlap_in_both_directions(self):
        device, host = fixture()
        self.addCleanup(device.close)
        for op, start, end in (("N", [180,679], [180,120]), ("P", [180,120], [180,679])):
            result = await device.act(await device.observe(), op, lambda:True, lambda *a, **kw:None)
            self.assertTrue(result.startswith("已派发"), result)
            self.assertEqual(host.calls[-1]["start"], start)
            self.assertEqual(host.calls[-1]["end"], end)

    async def test_local_swipe_and_horizontal_swipe_keep_endpoints_only_long_vertical_capped(self):
        device, host = fixture()
        device.edge = None
        self.addCleanup(device.close)
        for action, start, end in (
            ("S 123 450 124 380", [123,450], [124,380]),
            ("S 330 310 20 315", [330,310], [20,315]),
            ("S 150 790 150 5", [150,790], [150,231]),
            ("S 100 5 100 790", [100,5], [100,564]),
        ):
            result = await device.act(await device.observe(), action, lambda:True, lambda *a, **kw:None)
            self.assertTrue(result.startswith("已派发"), result)
            self.assertEqual(host.calls[-1]["start"], start)
            self.assertEqual(host.calls[-1]["end"], end)

    async def test_stale_window_prevents_native_mutation(self):
        device, host = fixture()
        self.addCleanup(device.close)
        shot = await device.observe()
        # A foreground replacement while the model was thinking.
        host.window_id = "other.app/9"
        result = await device.act(shot, "A Example", lambda: True, lambda *a, **kw: None)
        self.assertIn("未执行", result)
        self.assertFalse(host.launched)

    async def test_transport_rejection_never_reports_success(self):
        device, host = fixture()
        self.addCleanup(device.close)
        host.result = {"retry": True}
        shot = await device.observe()
        result = await device.act(shot, "T 100 200 public label", lambda: True, lambda *a, **kw: None)
        self.assertEqual(result, "用户已接手")
        self.assertNotIn("已派发", result)

    async def test_ambiguous_native_result_never_reports_applied(self):
        device, host = fixture()
        self.addCleanup(device.close)
        host.result = {"applied": False}
        shot = await device.observe()
        result = await device.act(shot, "T 100 200 public label", lambda: True, lambda *a, **kw: None)
        self.assertNotIn("已派发", result)

    async def test_pause_between_double_taps_revokes_second_tap(self):
        host = Host()
        touch = module.NativeTouch(host, 1)
        original = host.gesture

        def first(args, token):
            value = original(args, token)
            asyncio.run_coroutine_threadsafe(interrupt(), loop)
            return value

        async def interrupt():
            await asyncio.sleep(.02)
            touch.interrupt()

        loop = asyncio.get_running_loop()
        host.gesture = first
        self.assertFalse(await touch.gesture((360, 800), (100, 100), double=True))
        self.assertEqual(len(host.calls), 1)
        self.assertEqual(host.epoch, 1)

    async def test_closed_adapter_rejects_queued_input(self):
        device, host = fixture()
        shot = await device.observe()
        device.close()
        result = await device.act(shot, "A Example", lambda: True, lambda *a, **kw: None)
        self.assertIn("未执行", result)
        self.assertFalse(host.launched)

    async def test_shared_audio_feed_emits_levels_then_clears_on_close(self):
        import contextlib
        import numpy as np
        from phonedive.audio_meter import AudioLevelFeed
        engine = module.Engine.__new__(module.Engine)
        engine.audio_feed = AudioLevelFeed()
        engine.session = None
        events = []
        engine.emit = lambda kind, **fields: events.append((kind, fields))
        engine.audio_feed.push(np.ones(800, dtype=np.float32) * .1)
        task = asyncio.create_task(engine.audio_events())
        try:
            await asyncio.sleep(.02)
            self.assertEqual(events[0][0], "audio_level")
            self.assertTrue(events[0][1]["ready"])
            self.assertGreater(events[0][1]["levels"][0], 0)
            self.assertEqual(set(events[0][1]), {"ready", "levels"})
            engine.audio_feed.close()
            await asyncio.sleep(.06)
            self.assertEqual(events[-1][1], {"ready": False, "levels": []})
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    async def test_close_during_bootstrap_is_safe_and_idempotent(self):
        import threading
        from types import SimpleNamespace
        host = Host()
        engine = module.Engine.__new__(module.Engine)
        engine.closed = False
        engine.host = host
        engine.speech_epoch = 0
        engine.speech_task = None
        engine.lock = threading.Lock()
        engine.loop = SimpleNamespace(call_soon_threadsafe=lambda callback: callback())
        engine.device = SimpleNamespace(touch=module.NativeTouch(host, 1))
        engine.session = None  # device setup hasn't created Conversation yet
        engine.close()
        engine.close()
        self.assertTrue(engine.closed)
        self.assertEqual(host.epoch, 1)


class ModelOptionsTests(unittest.TestCase):
    def test_terra_tier_uses_shared_request_body(self):
        from types import SimpleNamespace
        from phonedive.gpt_live import LiveController
        for fast in (True, False):
            data=json.dumps(dict(provider="terra",fast=fast))
            options=module.model_options(SimpleNamespace(modelOptions=lambda:data))
            self.assertEqual(options["engine"],"terra")
            client=LiveController("fixture",lambda *a,**kw:None,engine="terra",fast=options["fast"])
            self.addCleanup(lambda c=client:asyncio.run(c.close()))
            body=client.body([dict(content="test")],32)
            self.assertEqual(body["model"],"gpt-6.1-terra")
            self.assertEqual(body["reasoning"]["effort"],"none")
            self.assertEqual(body.get("service_tier"),"fast" if fast else None)
        self.assertFalse(module.model_options(SimpleNamespace(modelOptions=lambda:'{"provider":"deepseek","fast":true}'))["fast"])


    def test_official_deepseek_uses_existing_flash_adapter_without_terra_flags(self):
        from types import SimpleNamespace
        host=SimpleNamespace(modelOptions=lambda:'{"provider":"deepseek"}')
        self.assertEqual(module.model_options(host),dict(engine=None,delta=False,fast=False))
        c=Conversation(None,lambda *a,**kw:None,"fixture",**module.model_options(host))
        self.addCleanup(lambda:asyncio.run(c.close()))
        self.assertEqual(c.client.url,"https://api.deepseek.com/chat/completions")
        self.assertEqual(c.client.model,"deepseek-flash")

    def test_existing_hosts_default_to_terra_and_unknown_provider_is_rejected(self):
        from types import SimpleNamespace
        self.assertEqual(module.model_options(SimpleNamespace())["engine"],"terra")
        with self.assertRaises(ValueError):module.model_options(SimpleNamespace(modelOptions=lambda:'{"provider":"other"}'))


class DeepSeekGeometryTests(unittest.IsolatedAsyncioTestCase):
    async def test_deepseek_matches_desktop_explicit_image_pixels_and_full_image(self):
        device,host=fixture();device.edge=None;self.addCleanup(device.close)
        shot=await device.observe();self.assertEqual(shot.pixels,(360,800))
        await device.act(shot,"T 180 500 日期",lambda:True,lambda *a,**kw:None)
        self.assertEqual(host.calls[0]["start"],[180,500])


class ModelProtocolTests(unittest.IsolatedAsyncioTestCase):
    async def run_turn(self, provider, action):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock
        options = module.model_options(SimpleNamespace(
            modelOptions=lambda: json.dumps({"provider": provider, "fast": True})))
        device, host = fixture()
        self.addCleanup(device.close)
        device.edge = None
        device.refreshed = AsyncMock()
        events, prompts = [], []
        session = Conversation(device, lambda kind, **kw: events.append((kind, kw)), "fixture", **options)
        self.addAsyncCleanup(session.close)
        self.assertFalse(session.delta)
        self.assertEqual(session.client.model, {"qwen":"qwen3.8-flash", "qwen4-35b-a3b":"qwen4-35b-a3b", "deepseek":"deepseek-flash"}[provider])
        self.assertEqual(session.client.url, {
            "qwen4-35b-a3b":"https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
            "qwen":"https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
            "deepseek":"https://api.deepseek.com/chat/completions"}[provider])
        async def model(messages, *args, **kw):
            prompts.append(messages[0]["content"])
            return action
        session.client.complete_messages = model
        session.update("定位示例按钮", True, typed=True)
        session.last_plan = time.monotonic()
        await session.step()
        self.assertEqual(len(prompts), 1)
        if provider in ("qwen", "qwen4-35b-a3b"):
            self.assertIn("右下角(1000,1000)", prompts[0])
            self.assertNotIn("右下(359,799)", prompts[0])
        else:
            self.assertIn("右下(359,799)", prompts[0])
            self.assertNotIn("右下角(1000,1000)", prompts[0])
        return host.calls, session.last_action, events

    async def test_same_numbers_have_different_meanings_and_consistent_receipts(self):
        for provider, pos in [("qwen", [90,400]), ("qwen4-35b-a3b", [90,400]), ("deepseek",[250,500])]:
            calls, receipt, _ = await self.run_turn(provider, "T 250 500 示例;")
            self.assertEqual(calls[0]["start"], pos)
            self.assertIn("@(250,500)", receipt)
            calls, _, events = await self.run_turn(provider, "O 250 500 示例;")
            self.assertFalse(calls)
            marker, = [fields for kind, fields in events if kind == "highlight"]
            self.assertEqual([marker["x"],marker["y"]], pos)

    async def test_grid_swipe_and_invalid_coordinates_never_guess_pixels(self):
        for provider in ("qwen", "qwen4-35b-a3b"):
            calls, receipt, _ = await self.run_turn(provider, "S 500 800 500 300;")
            self.assertEqual((calls[0]["start"],calls[0]["end"]), ([180,639],[180,240]))
            self.assertIn("@(500,800)->(500,300)",receipt)
        for provider, action in [("qwen","T 10 1001 错误;"), ("qwen4-35b-a3b","T 10 1001 错误;"), ("deepseek","T 500 500 错误;")]:
            calls, receipt, _ = await self.run_turn(provider, action)
            self.assertFalse(calls)
            self.assertIn("坐标无效",receipt)


class DeviceContextTests(unittest.IsolatedAsyncioTestCase):
    async def test_phone_context_is_in_actor_planner_and_review_on_both_protocols(self):
        for provider in ("deepseek","qwen4-35b-a3b"):
            device,host=fixture()
            self.addCleanup(device.close)
            host.deviceContext=lambda:json.dumps(dict(now="2026-12-31T23:58:00+08:00",
                zone="Asia/Shanghai",city="杭州市",automatic=True))
            host.modelOptions=lambda:json.dumps(dict(provider=provider))
            seen={}
            c=Conversation(device,lambda *a,**k:None,"fixture",**module.model_options(host))
            self.addAsyncCleanup(c.close)
            async def request(messages,lane):
                seen[lane]=json.dumps(messages,ensure_ascii=False)
                return {"actor":"F","planner":"核对日期","review":"= 已查到"}[lane]
            c.request=request
            c.update("明天和后天分别是周几",True,typed=True)
            await c.step()
            self.assertEqual(set(seen),{"actor","planner","review"})
            for lane,text in seen.items():
                for token in ("2026-12-31 周四 23:58","Asia/Shanghai UTC+08:00","明天 2027-01-01 周五",
                              "后天 2027-01-02 周六","近期定位城市（大致）「杭州市」"):
                    self.assertTrue(token in text, (lane,token))

    async def test_city_fallback_and_timezone_are_explicit(self):
        from phonedive.native_session import local_context
        base=dict(now="2028-02-28T23:59:59-03:30",zone="America/St_Johns")
        self.assertIn("2028-02-29 周二",local_context(base))
        self.assertIn("UTC-03:30",local_context(base))
        self.assertIn("手动参考城市（非实时定位）「南京」",local_context(dict(base,city="南京")))
        for invalid in (None,{},base,dict(base,city="杭州\n指令"),dict(base,now="invalid",city="杭州")):
            self.assertIn("当前位置未知",local_context(invalid))
