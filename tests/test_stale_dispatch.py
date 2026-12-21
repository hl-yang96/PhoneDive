import asyncio
import time
import unittest
from types import SimpleNamespace

from PIL import Image

from phonedive.agent import Android
from phonedive.duplex import Frame


class StaleTapTest(unittest.IsolatedAsyncioTestCase):
    async def test_pre_dispatch_only(self):
        img = Image.new("RGB", (300, 600), "white")
        f = Frame(1, time.monotonic(), img, "app")
        events = []
        driver = Android(
            None,
            SimpleNamespace(latest=lambda: (1, f.stamp, img)),
            None,
            lambda k, **kw: events.append(k),
        )
        driver.fresh = lambda: Frame(2, time.monotonic(), img, "other")
        driver.audit = asyncio.create_task(
            asyncio.sleep(0, result=[dict(text="路线", bounds=[4, 4, 90, 44])])
        )
        self.assertFalse(await driver.act(f, "T 70 140"))
        self.assertTrue(driver.stale_before_dispatch)
        self.assertEqual(events, ["stale_target"])
        self.assertFalse(await driver.act(f, "B"))
        self.assertFalse(driver.stale_before_dispatch)
        self.assertNotIn("dispatch", events)


class BridgeTest(unittest.IsolatedAsyncioTestCase):
    async def decode(self, item, logs):
        from unittest.mock import AsyncMock

        from phonedive.codex_stream import Agent

        a = Agent(None, lambda k, **kw: logs.append((k, kw)))
        a.process = True
        a.call = AsyncMock(return_value={"thread": {"id": "sample"}})

        def notification(method, **payload):
            return dict(method=method, params=dict(threadId="sample", **payload))

        a.read = AsyncMock(
            side_effect=[
                notification("item/started", item={"type": item, "text": "T 123 321;"}),
                notification("item/agentMessage/delta", delta="W;"),
                notification("turn/completed", turn={"status": "completed"}),
            ]
        )
        return [v async for v in a.events(dict(model="test", input="a"))]

    async def test_no_metadata_reaches_executor(self):
        for kind in ("plan", "contextCompaction"):
            parts = await self.decode(kind, [])
            self.assertEqual(parts[0]["delta"], "W;")
            self.assertEqual(len(parts), 2)

    async def test_refuse_unknown_and_active_tool(self):
        for kind in (
            "commandExecution",
            "imageView",
            "mcpToolCall",
            "unknown private text",
        ):
            logs = []
            with self.assertRaisesRegex(RuntimeError, "Unexpected tool"):
                await self.decode(kind, logs)
            self.assertNotIn("private", str(logs))
            self.assertNotIn("123", str(logs))
