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
