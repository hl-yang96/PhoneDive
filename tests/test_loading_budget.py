"""Tests for bounded loading budget switch and launch rejection classification."""

import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image

from phonedive.duplex import Frame
from phonedive.native_android import Android, Observation, parse_loading_budget


class LoadingBudgetAndLaunchRejectionTest(unittest.IsolatedAsyncioTestCase):
    def test_parse_loading_budget_strict_ascii_and_bounds(self):
        self.assertEqual(parse_loading_budget(None), 0.90)
        self.assertEqual(parse_loading_budget("2.2"), 2.2)
        self.assertEqual(parse_loading_budget(" 1.85 "), 1.85)
        self.assertEqual(parse_loading_budget("0.2"), 0.90)
        self.assertEqual(parse_loading_budget("9.9"), 0.90)
        self.assertEqual(parse_loading_budget("²"), 0.90)
        self.assertEqual(parse_loading_budget("abc"), 0.90)
        with patch.dict("os.environ", {"PHONEDIVE_LOADING_BUDGET_S": "2.2"}):
            d = Android(None, Mock())
            self.assertEqual(d.loading_budget, 2.2)

    async def test_refreshed_uses_configured_loading_budget(self):
        im = Image.new("RGB", (144, 288), "white")
        shot = Observation(Frame(1, 1.0, im, "app/Main"), [], "App", (), None)
        d = Android(
            None,
            SimpleNamespace(latest=lambda: (2, 1.5, im)),
            loading_budget=2.2,
        )
        with patch.object(asyncio, "sleep", return_value=None):
            await d.refreshed(shot, dispatched=10.0)
        self.assertAlmostEqual(d.loading_until, 12.2, places=6)

    async def test_launch_failure_sets_structured_rejection(self):
        im = Image.new("RGB", (144, 288), "white")
        shot = Observation(
            Frame(1, 1.0, im, "app/Main"), [], "App", (), None, pixels=(144, 288)
        )
        phone = SimpleNamespace(
            _focus_pipe=None,
            adb=lambda *a: b"Error: No activity found",
        )
        d = Android(phone, Mock(), edge=720)
        d.names = {"com.example.app": "示例应用"}
        res1 = await d.act(shot, "A 不存在的应用", lambda: True, Mock())
        self.assertEqual(d.last_rejection, "unknown_app")
        self.assertFalse(res1.startswith("已派发"))

        res2 = await d.act(shot, "A 示例应用", lambda: True, Mock())
        self.assertEqual(d.last_rejection, "resolve_failed")
        self.assertFalse(res2.startswith("已派发"))

    async def test_prepare_tightens_refresh_threshold_when_budget_enabled(self):
        # Verify refresh_threshold=0.05 re-samples a 0.08 late footer change when loading_budget=2.2,
        # while default loading_budget=0.90 does not.
        im = Image.new("RGB", (144, 288), "white")
        f1 = Frame(1, 1.0, im, "app/Detail")
        f2 = Frame(2, 1.2, im, "app/Detail")
        for budget, should_resample in ((0.90, False), (2.2, True)):
            d = Android(None, Mock(), loading_budget=budget)
            d.names = {"app": "App"}
            d.inspect = lambda f: []
            d.advanced = lambda f, threshold=0.03: f.seq == 1 and 0.08 >= threshold
            calls = []

            async def fake_capture(calls=calls, f2=f2):
                calls.append(1)
                return f2

            d.capture = fake_capture
            obs = await d.prepare(f1, refresh=True, deadline=0)
            self.assertEqual(bool(calls), should_resample)
            self.assertEqual(obs.frame.seq, 2 if should_resample else 1)
