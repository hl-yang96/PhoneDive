import asyncio
import time
import unittest
from types import SimpleNamespace

from PIL import Image

from phonedive.agent import Android
from phonedive.duplex import Frame


class PageFocusTest(unittest.IsolatedAsyncioTestCase):
    async def page(self, settled, fresh):
        from unittest.mock import AsyncMock, Mock, patch

        img = Image.new("RGB", (300, 600), "white")
        f = Frame(1, time.monotonic(), img, "list")
        d = Android(
            None,
            SimpleNamespace(
                latest=lambda: (2, time.monotonic(), img), _control=None, error=None
            ),
            None,
            Mock(),
        )
        d.audit = asyncio.get_running_loop().create_future()
        d.audit.set_result([])
        d.check_action = AsyncMock()
        d.valid = AsyncMock(return_value=True)
        d.page_backend = "bounded"
        d.observe_after_page = True
        d.focus = Mock(return_value=fresh)

        async def settle(**_):
            d.window = settled

        d.settle = settle
        with patch("phonedive.agent.drag"):
            self.assertTrue(await d.act(f, "N"))
        d.focus.assert_not_called()
        self.assertFalse(d.paged)
        self.assertEqual(d.expected_page_window, "list")
        frame = d.fresh()
        d.focus.assert_called_once()
        self.assertEqual(frame.window, "list")
        self.assertIsNone(d.expected_page_window)

    async def test_reuse_settle_check_then_check_next_observation(self):
        await self.page("list", "list")

    async def test_changed_window_during_or_after_settle_is_rejected(self):
        for settled, fresh in (("other", "list"), ("list", "other")):
            with self.assertRaisesRegex(
                RuntimeError, "unexpected navigation during scroll"
            ):
                await self.page(settled, fresh)
