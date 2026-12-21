import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from PIL import Image

from phonedive.agent import Android, protect
from phonedive.guard import ProtectedTarget


class PublicScreenTest(unittest.IsolatedAsyncioTestCase):
    async def test_form_stops_before_observation_or_preview_is_returned(self):
        driver = Mock()
        driver.audit = None
        driver.stop_precheck = AsyncMock()
        for text in ("订单填写", "填写 订单", "联系手机", "去支付", "身份证 1＊＊＊"):
            rows = [{"text": text}]
            with (
                patch("phonedive.agent.inspect_screen", return_value=rows),
                self.assertRaisesRegex(RuntimeError, "protected action"),
            ):
                await Android.observe(driver, True)
            with self.assertRaisesRegex(RuntimeError, "protected action"):
                protect(rows, "F")

    async def test_no_tap_on_partial_offer(self):
        frame = SimpleNamespace(image=Image.new("RGB", (576, 1280)))
        rows = [{"text": "总价", "bounds": (411, 1095, 510, 1112)}]
        with self.assertRaises(ProtectedTarget):
            await Android.check_action(None, frame, rows, "T 521 1199")
        await Android.check_action(None, frame, rows, "T 521 1060")
        await Android.check_action(None, frame, rows, "N")
        await Android.check_action(
            None, frame, [{**rows[0], "text": "播放列表"}], "T 521 1199"
        )
