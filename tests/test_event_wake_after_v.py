"""Offline tests for the opt-in event_wake_after_v bounded loading wait."""

import asyncio
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from PIL import Image

from phonedive.duplex import Frame
from phonedive.native_android import Android
from phonedive.native_session import Conversation


def _make_shot(frame):
    return SimpleNamespace(label="页面", anchors=[], image={}, frame=frame)


class EventWakeAfterVTest(unittest.IsolatedAsyncioTestCase):
    async def test_default_off_uses_single_022_wait(self):
        events = []
        frame = Frame(1, 1.0, Image.new("RGB", (72, 160), "white"), "app/Main")
        adv = Mock(side_effect=[False, True])
        dev = SimpleNamespace(
            apps="", observe=AsyncMock(return_value=_make_shot(frame)), advanced=adv
        )
        with patch.dict("os.environ", {}, clear=True):
            c = Conversation(dev, lambda k, **kw: events.append((k, kw)), None)
        self.assertFalse(c.event_wake_after_v)
        c.client = AsyncMock()
        c.last_plan = time.monotonic() + 100
        c.request = AsyncMock(return_value="V")
        c.wait = AsyncMock()
        c.update("查一下", True)
        await c.step()
        c.wait.assert_awaited_once_with(0.22)
        self.assertEqual(adv.call_count, 1)
        self.assertFalse(any(k == "loading_changed" for k, _ in events))
        await c.close()

    async def test_env_flag_and_explicit_override(self):
        with patch.dict("os.environ", {"PHONEDIVE_EVENT_WAKE_AFTER_V": "1"}):
            c1 = Conversation(None, lambda *a, **k: None, None)
            c2 = Conversation(
                None, lambda *a, **k: None, None, event_wake_after_v=False
            )
        self.assertTrue(c1.event_wake_after_v)
        self.assertFalse(c2.event_wake_after_v)
        await c1.close()
        await c2.close()

    async def test_already_advanced_returns_immediately_without_waiting(self):
        events = []
        frame = Frame(1, 1.0, Image.new("RGB", (72, 160), "white"), "app/Main")
        dev = SimpleNamespace(
            apps="",
            observe=AsyncMock(return_value=_make_shot(frame)),
            advanced=Mock(return_value=True),
        )
        c = Conversation(
            dev, lambda k, **kw: events.append((k, kw)), None, event_wake_after_v=True
        )
        c.client = AsyncMock()
        c.last_plan = time.monotonic() + 100
        c.request = AsyncMock(return_value="V")
        c.wait = AsyncMock()
        c.update("查一下", True)
        await c.step()
        c.wait.assert_not_awaited()
        self.assertEqual(sum(1 for k, _ in events if k == "loading_changed"), 1)
        await c.close()

    async def test_delayed_real_change_wakes_early_without_extra_threads_or_calls(self):
        events = []
        im_old = Image.new("RGB", (72, 160), "white")
        im_new = Image.new("RGB", (72, 160), "black")
        latest = [1, 1.0, im_old]
        dev = Android(None, SimpleNamespace(latest=lambda: tuple(latest)))
        frame = Frame(1, 1.0, im_old, "app/Main")
        dev.observe = AsyncMock(return_value=_make_shot(frame))
        dev.act = AsyncMock()
        c = Conversation(
            dev, lambda k, **kw: events.append((k, kw)), None, event_wake_after_v=True
        )
        c.client = AsyncMock()
        c.last_plan = time.monotonic() + 100
        c.request = AsyncMock(return_value="V")
        threads_before = threading.active_count()

        async def publish_soon():
            await asyncio.sleep(0.05)
            latest[0], latest[1], latest[2] = 2, 1.1, im_new

        pub = asyncio.create_task(publish_soon())
        c.update("查一下", True)
        t0 = time.monotonic()
        await c.step()
        elapsed = time.monotonic() - t0
        await pub
        self.assertLess(elapsed, 0.18)
        self.assertEqual(threading.active_count(), threads_before)
        c.request.assert_awaited_once()
        dev.act.assert_not_awaited()
        loaded = [kw for k, kw in events if k == "loading_changed"]
        self.assertEqual(len(loaded), 1)
        self.assertIn("elapsed", loaded[0])
        await c.close()

    async def test_clock_noise_and_tiny_diff_do_not_wake_early_and_bound_deadline(self):
        events = []
        im_old = Image.new("RGB", (72, 160), (255, 255, 255))
        # Tiny change below Android.advanced default 0.03 threshold (noise/clock tick).
        im_noise = im_old.copy()
        im_noise.putpixel((1, 1), (0, 0, 0))
        latest = [1, 1.0, im_old]
        dev = Android(None, SimpleNamespace(latest=lambda: tuple(latest)))
        frame = Frame(1, 1.0, im_old, "app/Main")
        dev.observe = AsyncMock(return_value=_make_shot(frame))
        orig_adv = dev.advanced
        adv_calls = 0

        def count_adv(f):
            nonlocal adv_calls
            adv_calls += 1
            return orig_adv(f)

        dev.advanced = count_adv
        c = Conversation(
            dev, lambda k, **kw: events.append((k, kw)), None, event_wake_after_v=True
        )
        c.client = AsyncMock()
        c.last_plan = time.monotonic() + 100
        c.request = AsyncMock(return_value="V")

        async def tick_noise():
            await asyncio.sleep(0.03)
            latest[0], latest[1], latest[2] = 2, 1.05, im_noise

        ticker = asyncio.create_task(tick_noise())
        c.update("查一下", True)
        t0 = time.monotonic()
        await c.step()
        elapsed = time.monotonic() - t0
        await ticker
        # Must wait close to the full 0.22s monotonic bound without busy polling.
        self.assertGreaterEqual(elapsed, 0.20)
        self.assertLess(elapsed, 0.35)
        self.assertLessEqual(adv_calls, 8)
        self.assertFalse(any(k == "loading_changed" for k, _ in events))
        await c.close()

    async def test_wake_takeover_and_cancel_exit_immediately_without_leftovers(self):
        frame = Frame(1, 1.0, Image.new("RGB", (72, 160), "white"), "app/Main")
        dev = SimpleNamespace(
            apps="",
            observe=AsyncMock(return_value=_make_shot(frame)),
            advanced=Mock(return_value=False),
        )
        c = Conversation(dev, lambda *a, **k: None, None, event_wake_after_v=True)
        c.client = AsyncMock()
        c.last_plan = time.monotonic() + 100
        c.request = AsyncMock(return_value="V")

        # 1. Voice update / wake preempts wait immediately.
        c.update("查一下", True)
        t0 = time.monotonic()
        task = asyncio.create_task(c.step())
        await asyncio.sleep(0.01)
        c.update("改口查另一家", True)
        await task
        self.assertLess(time.monotonic() - t0, 0.12)

        # 2. Manual takeover preempts wait immediately.
        t0 = time.monotonic()
        task = asyncio.create_task(c.step())
        await asyncio.sleep(0.01)
        c.takeover("鼠标")
        await task
        self.assertLess(time.monotonic() - t0, 0.12)

        # 3. Direct cancellation leaves no pending tasks.
        c.update("继续", True)
        before_tasks = set(asyncio.all_tasks())
        task = asyncio.create_task(c.step())
        await asyncio.sleep(0.01)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(set(asyncio.all_tasks()), before_tasks)
        await c.close()

    async def test_missing_advanced_falls_back_to_original_wait(self):
        frame = Frame(1, 1.0, Image.new("RGB", (72, 160), "white"), "app/Main")
        dev = SimpleNamespace(
            apps="", observe=AsyncMock(return_value=_make_shot(frame))
        )
        c = Conversation(dev, lambda *a, **k: None, None, event_wake_after_v=True)
        c.client = AsyncMock()
        c.last_plan = time.monotonic() + 100
        c.request = AsyncMock(return_value="V")
        c.wait = AsyncMock()
        c.update("查一下", True)
        await c.step()
        c.wait.assert_awaited_once_with(0.22)
        await c.close()
