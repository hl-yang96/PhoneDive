"""Transport routing stays outside the planner, actor, and the gesture vocabulary."""
import asyncio
from pathlib import Path
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parents[1] / "android/python"))
from phonedive_android import Engine, NativeVideo, WakeGate


class RouteTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        e = self.e = Engine.__new__(Engine)
        self.log = []
        e.secondary = e.route_blocked = False
        e.gate = WakeGate(False)
        e.token = 7
        e.session = SimpleNamespace(pause=lambda: self.log.append("pause"))
        self.bg = True
        e.host = SimpleNamespace(backgroundExecution=lambda:self.bg, selectDisplay=lambda bg, t: "display:5" if bg else "primary")
        e.video = NativeVideo(e.host, e.token)
        e.device = SimpleNamespace(audit="old", touch=SimpleNamespace(window="primary"))
        e.emit = lambda ev, **fields: self.log.append(ev)
        e.interrupt_speech = lambda: None

    def test_screen_words_are_never_mode_commands(self):
        for self.bg in (True, False):
            for phrase in ("前台执行", "后台执行", "联系酒店前台", "副屏打开时钟", "看看后台权限"):
                for final in (False, True):
                    self.assertTrue(self.e._route(phrase, final))
                    self.assertEqual(self.e.secondary, self.bg)

    def test_no_fallback_without_user_direction(self):
        self.e.host.selectDisplay = lambda bg, t: "primary"
        self.assertFalse(self.e._route("后台查机票", True))
        self.assertTrue(self.e.video.suspended)
        self.assertFalse(self.e._route("继续", True))
        self.assertFalse(self.e._route("前台执行", False))
        self.bg = False
        self.assertTrue(self.e._route("继续", True))
        self.assertFalse(self.e.video.suspended)
        self.assertEqual(self.log, ["pause", "error", "pause", "error", "pause", "display"])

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
        self.bg = False
        self.assertTrue(self.e._route("继续", True))
        self.assertFalse(self.e.secondary)
