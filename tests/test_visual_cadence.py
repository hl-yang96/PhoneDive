import unittest
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

from phonedive.duplex import Frame
from phonedive.native_android import Android
from phonedive.native_session import Conversation


class VisualCadenceTests(unittest.IsolatedAsyncioTestCase):
    def test_only_default_screenshot_actor_uses_short_history(self):
        device = SimpleNamespace(text_audit=False)
        c = Conversation(device, lambda *a, **k: None, None)
        self.assertEqual(c.mem.actor_max_images, 1)
        c = Conversation(device, lambda *a, **k: None, None, actor_max_images=5)
        self.assertEqual(c.mem.actor_max_images, 5)
        c = Conversation(device, lambda *a, **k: None, None, actor_image_window=(5, 2))
        self.assertIsNone(c.mem.actor_max_images)

    def test_navigation_retires_step_without_losing_evidence(self):
        c = Conversation(None, lambda *a, **k: None, None)
        c.advice = "进度：甲乙已核实\n下一步：返回列表"
        self.assertEqual(c.actor_advice(), c.advice)
        c.action_serial = 1
        self.assertNotIn("返回列表", c.actor_advice())
        self.assertIn("甲乙已核实", c.actor_advice())
        self.assertIn("返回列表", c.advice)

    async def test_continuous_stream_does_not_settle_on_duplicate_poll(self):
        clock = 1.0
        old = Image.new("RGB", (144, 320), "white")
        old.info["capture_metrics"] = {"source": "media_projection"}
        first = Image.new("RGB", old.size, "black")
        last = Image.new("RGB", old.size, "gray")

        async def tick(dt):
            nonlocal clock
            clock += dt

        def peek():
            if clock < 1.21:
                return 2, 1.03, first
            if clock < 1.28:
                return 3, 1.21, last
            return 4, 1.28, last

        stream = SimpleNamespace(peek=peek, latest=peek, human=False)
        dev = Android(None, stream, touch=stream, text_audit=False)
        shot = SimpleNamespace(frame=Frame(1, 0.95, old, "app"))
        with patch("phonedive.native_android.time", SimpleNamespace(monotonic=lambda: clock)), \
                patch("phonedive.native_android.asyncio.sleep", tick):
            await dev.refreshed(shot, 1.0)
        self.assertGreaterEqual(clock, 1.28)
        self.assertLess(clock, 1.40)

    def test_wheel_columns_are_in_model_space_and_require_content(self):
        from PIL import ImageDraw
        from phonedive.wheel_geometry import wheel_hint
        im = Image.new("RGB", (576, 1280), "white")
        d = ImageDraw.Draw(im)
        for left in (120, 240, 360):
            for y in (920, 980):
                d.line((left, y, left + 80, y), fill="#2577ee", width=3)
        self.assertFalse(wheel_hint(im, im.size))
        for left in (120, 240, 360):
            for y in (890, 950, 1010):
                d.rectangle((left + 32, y - 8, left + 48, y + 8), fill="gray")
        hint = wheel_hint(im, (288, 640))
        self.assertIn("[80, 140, 200]", hint)
        import re
        positions = [int(y) for y in re.findall(r"y=(\d+)", hint)]
        self.assertEqual(len(positions), 3)
        # Resampling a thin line can move its centre by one model pixel.
        for actual, expected in zip(positions, (475, 505, 445)):
            self.assertAlmostEqual(actual, expected, delta=1)

    async def test_planner_marked_evidence_is_scoped_to_active_session(self):
        from unittest.mock import AsyncMock
        c = Conversation(None, lambda *a, **k: None, None)
        c.update("查报价", True)
        c.request = AsyncMock(return_value="【留证】进度：报价已见")
        for i in range(9):
            await c.guidance([], c.rev, c.generation, evidence={"frame": i})
        self.assertEqual([x["frame"] for x in c.checkpoints], [0, 1, 2, 6, 7, 8])
        self.assertNotIn("【留证】", c.advice)
        c.pause()
        self.assertFalse(c.checkpoints)
        await c.close()

    def test_calendar_columns_require_a_valid_explicit_year(self):
        from phonedive.wheel_geometry import calendar_hint
        self.assertFalse(calendar_hint("3月3日", 700))
        self.assertFalse(calendar_hint("2026年2月29日", 700))
        hint = calendar_hint("2028年2月29日到3月5号", 700)
        self.assertIn("周二约x=250", hint)
        self.assertIn("周日约x=50", hint)
