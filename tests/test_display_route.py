"""Transport routing stays outside the planner, actor, and the gesture vocabulary."""
import asyncio
from pathlib import Path
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parents[1] / "android/python"))
from phonedive_android import Engine, NativeVideo, WakeGate
from phonedive_display import requested_display


class RouteTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        e = self.e = Engine.__new__(Engine)
        self.log = []
        e.secondary = e.route_blocked = False
        e.gate = WakeGate(False)
        e.token = 7
        e.session = SimpleNamespace(pause=lambda: self.log.append("pause"))
        e.host = SimpleNamespace(selectDisplay=lambda bg, t: "display:5" if bg else "primary")
        e.video = NativeVideo(e.host, e.token)
        e.device = SimpleNamespace(audit="old", touch=SimpleNamespace(window="primary"))
        e.emit = lambda ev, **fields: self.log.append(ev)
        e.interrupt_speech = lambda: None

    def test_explicit_destination_and_ordinary_words(self):
        for phrase in ("帮我在后台查机票", "打开携程，后台执行", "副屏打开时钟", "改成后台执行"):
            self.assertIs(requested_display(phrase), True, phrase)
        for phrase in ("主屏操作", "在前台完成", "后台执行，还是前台执行"):
            self.assertIs(requested_display(phrase), False, phrase)
        for phrase in ("联系酒店前台", "看看后台权限", "不要在后台执行", "进后台设置"):
            self.assertIsNone(requested_display(phrase), phrase)

    def test_no_fallback_without_user_direction(self):
        self.e.host.selectDisplay = lambda bg, t: "primary"
        self.assertFalse(self.e._route("后台查机票", True))
        self.assertTrue(self.e.video.suspended)
        self.assertFalse(self.e._route("继续", True))
        self.assertTrue(self.e._route("前台执行", True))
        self.assertFalse(self.e.video.suspended)
        self.assertEqual(self.log, ["pause", "error", "error", "pause", "display"])

    def test_invalidate_stale_screen_and_keep_route_for_followup(self):
        self.e.video.frame = ("old",)
        self.e.video.pending = "old"
        self.assertTrue(self.e._route("后台打开携程", True))
        self.assertEqual(self.e.device.touch.window, "")
        self.assertIsNone(self.e.device.audit)
        self.assertEqual(self.e.video.pending, "")
        self.assertIsNone(self.e.video.frame)
        self.assertTrue(self.e._route("再查租车", True))
        self.assertTrue(self.e.secondary)
        self.assertEqual(self.log.count("pause"), 1)
        self.assertTrue(self.e._route("在前台继续", True))
        self.assertFalse(self.e.secondary)

    async def test_voice_suffix_selects_screen_before_session_receives_text(self):
        class ASR:
            async def listen(self):
                yield "partial", "打开时钟", 0
                yield "final", "打开时钟，在后台执行", .2
        rows = [r async for r in self.e.call_voice(ASR()).listen()]
        self.assertEqual(rows, [("final", "打开时钟，在后台执行", .2)])
        self.assertTrue(self.e.secondary)
        self.assertEqual(self.log[0], "partial_transcript")
