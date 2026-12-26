"""Focused regression tests for unified pure-vision core optimizations (Rounds 1-3)."""
import asyncio
import time
import unittest
from PIL import Image

from phonedive.duplex import Frame
from phonedive.native_android import Android, parse_focus_window
from phonedive.native_session import Conversation, build_step_prompt, parse_actor_output
from phonedive.readiness import lower_sheet_skeleton, placeholders
from phonedive.runtime import grid
from phonedive.target_match import _fast_fft_len, match_target
from phonedive_voice import WakeGate


class UnifiedEngineTests(unittest.TestCase):
    def test_fast_fft_len_compact_and_valid(self):
        self.assertEqual(_fast_fft_len(129), 135)
        self.assertGreaterEqual(_fast_fft_len(200), 200)
        self.assertLessEqual(_fast_fft_len(200), 256)

    def test_readiness_grid_reuse_matches_standalone(self):
        im = Image.new("RGB", (576, 1280), (248, 248, 248))
        reduced = grid(im)
        self.assertEqual(placeholders(im), placeholders(im, reduced=reduced))
        self.assertEqual(lower_sheet_skeleton(im), lower_sheet_skeleton(im, reduced=reduced))

    def test_match_target_unchanged_and_mask(self):
        im = Image.new("RGB", (300, 600), (255, 255, 255))
        res = match_target(im, im, (150, 300))
        self.assertEqual(res.state, "same")
        masked = match_target(im, im, (150, 300), masks=((130, 280, 170, 320),))
        self.assertEqual(masked.state, "refresh")
        self.assertEqual(masked.reason, "own_overlay_at_target")

    def test_parse_actor_output_shared_edge_cases(self):
        self.assertEqual(parse_actor_output("T 120 340 查询;")[:2], ("T 120 340 查询", "T"))
        line, op, meta = parse_actor_output("S 430 155 160 155;\n\nS 430 155 160 155;")
        self.assertEqual((line, op, meta["kind"]), ("S 430 155 160 155", "S", "multi_cmd"))
        line, op, meta = parse_actor_output("T 537 404 1月9日\nV")
        self.assertEqual((line, op, meta["kind"]), ("T 537 404 1月9日", "T", "multi_cmd"))
        line, op, meta = parse_actor_output("W;携程已改为2027年1月12日北京→上海单程，普通价490元。")
        self.assertEqual((line, op, meta["kind"]), ("F", "F", "w_prose_to_review"))
        line, op, meta = parse_actor_output("O 220 480 日历按钮;")
        self.assertEqual((line, op, meta["kind"]), ("O 220 480 日历按钮", "O", "clean"))
        line, op, meta = parse_actor_output("画面停在日期选择页，当前是1月2日。\n我将点击1月9日。")
        self.assertEqual((line, op, meta["kind"]), ("F", "F", "prose_review"))

    def test_pure_vision_prompt_omits_empty_anchors(self):
        p_pv = build_step_prompt(
            1, "定稿", "打开设置", "已派发 点击 设置 @(100,200)", "桌面", 1, 0, "",
            pure_vision=True,
        )
        self.assertNotIn("控件中心 ()", p_pv)
        self.assertIn("@(100,200)", p_pv)

    def test_point_guide_emits_highlight_without_tapping(self):
        events = []
        im = Image.new("RGB", (576, 1280), (240, 240, 240))
        shot = type("Shot", (), {
            "frame": Frame(1, time.monotonic(), im, "app/win"),
            "rows": [],
            "label": "携程",
            "anchors": (),
            "image": {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,AA=="}},
            "private": False,
            "wide_rows": (),
            "pixels": (576, 1280),
        })()

        class FakeDevice:
            edge = None
            text_audit = False
            apps = "携程"
            trace = None
            async def observe(self): return shot
            async def act(self, *a, **kw): raise AssertionError("O must never call act()")

        class FakeClient:
            async def complete_messages(self, *a, **kw): return "O 520 140 日历图标;"
            async def close(self): pass

        async def run():
            conv = Conversation(FakeDevice(), lambda k, **f: events.append((k, f)), "", engine=None)
            conv.client = FakeClient()
            conv.update("应该点哪个？", True, typed=True)
            await conv.step()

        asyncio.run(run())
        highlights = [f for k, f in events if k == "highlight"]
        self.assertEqual(len(highlights), 1)
        self.assertEqual((highlights[0]["x"], highlights[0]["y"], highlights[0]["text"]), (520, 140, "日历图标"))
        self.assertTrue(any(k == "answer" and "圈出" in f["text"] for k, f in events))

    def test_refreshed_exits_early_on_unchanged_active_stream(self):
        im = Image.new("RGB", (300, 600), (245, 245, 245))

        class ActiveStream:
            def __init__(self):
                self.seq = 1
                self.generation = 0
                self.human = False
            def peek(self):
                self.seq += 1
                return (self.seq, time.monotonic(), im)
            def latest(self):
                return self.peek()
            def interrupt(self): pass

        async def run():
            stream = ActiveStream()
            dev = Android(None, stream, touch=stream, text_audit=False)
            shot = type("Shot", (), {"frame": Frame(1, time.monotonic() - 0.05, im, "app/win")})()
            t0 = time.monotonic()
            await dev.refreshed(shot, t0)
            return time.monotonic() - t0

        elapsed = asyncio.run(run())
        # Restored clean 0.48s post-action settle window (no risky 0.30s early exit).
        self.assertGreaterEqual(elapsed, 0.45)

    def test_wake_gate_custom_phrase(self):
        gate = WakeGate(enabled=True, custom_phrase="小蓝小蓝")
        self.assertEqual(gate.accept("今天天气不错", True), (None, False))
        self.assertEqual(gate.accept("小蓝小蓝帮我查机票", True), ("帮我查机票", True))
        self.assertEqual(gate.accept("你好豆包打开携程", False)[0], "你好豆包打开携程")

    def test_launch_unique_substring_app_name(self):
        im = Image.new("RGB", (300, 600), (245, 245, 245))
        launched = []

        class Stream:
            generation = 0
            human = False
            def latest(self): return (1, time.monotonic(), im)
            def peek(self): return (1, time.monotonic(), im)
            def interrupt(self): pass

        class LaunchAndroid(Android):
            def window(self): return "home/1"
            def resolve(self, pkg): return f"{pkg}/.MainActivity"
            def launch(self, comp): launched.append(comp)

        shot = type("Shot", (), {
            "frame": Frame(1, time.monotonic(), im, "home/1"),
            "rows": [], "label": "桌面", "anchors": (), "image": None,
            "private": False, "wide_rows": (), "pixels": (300, 600),
        })()
        dev = LaunchAndroid(None, Stream(), touch=Stream(), text_audit=False)
        dev.names = {"ctrip.android.view": "携程旅行", "com.android.settings": "设置"}
        res = asyncio.run(dev.act(shot, "A 携程", lambda: True, lambda *a, **k: None))
        self.assertIn("已派发 打开 携程旅行", res)
        self.assertEqual(launched, ["ctrip.android.view/.MainActivity"])

    def test_parse_focus_window_xiaomi_fallback(self):
        std = b"  mCurrentFocus=Window{abc u0 ctrip.android.view/.MainActivity}\n"
        self.assertEqual(parse_focus_window(std), "abc u0 ctrip.android.view/.MainActivity")
        miui = (
            b"  mCurrentFocus=null\n"
            b"  mFocusedApp=ActivityRecord{55fb24e u0 ctrip.android.view/ctrip.android.reactnative.preloadv2.CRNBaseActivityV2 t354}\n"
        )
        self.assertEqual(
            parse_focus_window(miui),
            "55fb24e u0 ctrip.android.view/ctrip.android.reactnative.preloadv2.CRNBaseActivityV2",
        )
        locked = miui + b"  isKeyguardShowing=true\n"
        self.assertEqual(parse_focus_window(locked), "")


if __name__ == "__main__":
    unittest.main()
