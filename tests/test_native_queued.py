"""Mutating transports must recheck revocation after executor queueing."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock

from PIL import Image

from phonedive.duplex import Frame
from phonedive.native_android import Android, Observation
from phonedive.native_session import Conversation


class QueuedActionTests(unittest.IsolatedAsyncioTestCase):
    async def scenario(self, op, interruption):
        loop = asyncio.get_running_loop()
        loop.set_default_executor(ThreadPoolExecutor(max_workers=1))
        release = threading.Event()
        blocked = asyncio.Event()
        events = []

        def occupy_worker():
            loop.call_soon_threadsafe(blocked.set)
            if not release.wait(3):
                raise TimeoutError("offline barrier")

        def adb(*args):
            if "resolve-activity" in args:
                return b"com.example/.Main"
            if "input_method" in args:
                return b"mInputShown=true"
            self.assertIn("start", args)
            events.append("launch")
            return b"Starting activity"

        image = Image.new("RGB", (576, 1280), "white")
        frame = Frame(1, 1, image, "app/page")
        video = SimpleNamespace(
            _control=Mock(), latest=lambda: (1, 1, image),
            clipboard=lambda text: events.append("clipboard"),
            edit_shortcut=lambda key: events.append("paste"),
        )
        device = Android(SimpleNamespace(adb=adb), video)
        device.names = {"com.example": "目标"}
        shot = Observation(frame, [], "app", (), {})
        blocker = None
        captures = 0

        async def capture():
            nonlocal captures, blocker
            captures += 1
            if captures == 1:
                # Resolve/IME checks are complete. Queue a real blocking job
                # before the mutation, without patching asyncio.to_thread.
                blocker = loop.run_in_executor(None, occupy_worker)
            return frame

        device.capture = AsyncMock(side_effect=capture)
        conversation = Conversation(device, lambda *a, **k: None, None)
        conversation.idle = False
        generation = conversation.generation
        action = asyncio.create_task(device.act(
            shot, "A 目标" if op == "A" else "I 搜索词",
            lambda: generation == conversation.generation and not conversation.idle,
            lambda *a, **k: events.append("dispatch"),
        ))
        try:
            await asyncio.wait_for(blocked.wait(), 1)
            self.assertEqual(events, [])
            if interruption == "manual":
                conversation.takeover("鼠标")
                device.mouse(dict(kind="mouse", phase="down", size=[576, 1280], x=500, y=500))
            elif interruption == "released_touch":
                # Also guard the device's own generation, after mouse-up and
                # its short quiet period, even if the caller remains fresh.
                device.touch.mouse("down", (576, 1280), (100, 100))
                device.touch.mouse("up", (576, 1280), (100, 100))
            elif interruption == "stop":
                conversation.pause()
                conversation.update("现在改查另一个", True)
            elif interruption == "closed":
                device.close()
            elif interruption == "conversation_closed":
                await conversation.close()
            elif interruption == "cancelled":
                action.cancel()
            elif interruption == "speech":
                conversation.update("补充：看看价格", True)
            release.set()
            if interruption == "cancelled":
                with self.assertRaises(asyncio.CancelledError):
                    await action
            else:
                await asyncio.wait_for(action, 1)
            await blocker
            if interruption in ("none", "speech"):
                self.assertEqual(events.count("dispatch"), 1)
                self.assertEqual(events.count("launch"), int(op == "A"))
                self.assertEqual(events.count("clipboard"), int(op == "I"))
                self.assertEqual(events.count("paste"), int(op == "I"))
            else:
                self.assertEqual(events, [], "Revoked queue entries cannot mutate or claim dispatch")
        finally:
            release.set()
            if not action.done():
                action.cancel()
                await asyncio.gather(action, return_exceptions=True)
            if blocker:
                await asyncio.gather(blocker, return_exceptions=True)

    async def test_queued_launch_and_clipboard_respect_revocation(self):
        for op in ("A", "I"):
            for reason in ("manual", "released_touch", "stop", "closed", "conversation_closed", "cancelled"):
                with self.subTest(op=op, reason=reason):
                    await self.scenario(op, reason)

    async def test_normal_and_additional_speech_preserve_actions(self):
        for op in ("A", "I"):
            for reason in ("none", "speech"):
                with self.subTest(op=op, reason=reason):
                    await self.scenario(op, reason)

    async def test_committed_notification_after_takeover_cannot_restore_old_state(self):
        shot = SimpleNamespace(label="app", anchors=[], image={}, frame=None)
        device = SimpleNamespace(apps="目标", observe=AsyncMock(return_value=shot))
        events = []
        conversation = Conversation(device, lambda kind, **kw: events.append((kind, kw)), None)
        conversation.client = AsyncMock()
        conversation.request = AsyncMock(return_value="A 目标")
        conversation.last_plan = float("inf")

        async def act(shot, raw, fresh, sent):
            # The physical transport was entered just before manual takeover;
            # its event-loop notification is delivered just afterwards.
            conversation.takeover("鼠标")
            sent("打开 目标")
            return "已派发 打开 目标"

        device.act = act
        conversation.update("打开目标", True)
        await conversation.step()
        self.assertIsNone(conversation.last_input)
        self.assertIsNone(conversation.before_action)
        self.assertIn("用户手动操作", conversation.last_action)
        dispatch = [kw for kind, kw in events if kind == "dispatch"]
        self.assertEqual(len(dispatch), 1)
        self.assertTrue(dispatch[0]["superseded"])
        self.assertFalse(any(kind == "receipt" for kind, kw in events))
        await conversation.close()
