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

    async def test_synced_order_hidden_in_both_sizes_and_not_tappable(self):
        from phonedive.agent import shield_suggestions
        from phonedive.runtime import model_image

        rows = [{"text": "已同步您的住宿订单", "bounds": [40, 664, 402, 693]}]
        im = Image.new("RGB", (576, 1280), "black")
        shield_suggestions(im, rows)
        for sample in (im, im.resize((288, 640))):
            clean = model_image(sample)
            self.assertEqual(
                clean.getpixel((50, round(sample.height * 0.59))), (255, 255, 255)
            )
            self.assertEqual(
                clean.getpixel((50, round(sample.height * 0.75))), (0, 0, 0)
            )
        self.assertEqual(im.getpixel((50, 760)), (0, 0, 0))
        with self.assertRaises(ProtectedTarget):
            await Android.check_action(
                None, SimpleNamespace(image=im), rows, "T 250 760"
            )

    def test_inline_contact_does_not_reach_evidence(self):
        from phonedive.agent import shield_suggestions
        from phonedive.runtime import model_image

        im = Image.new("RGB", (200, 600), "black")
        for token in ["12***34", "123 ＊＊＊＊ 4567", "12••••34"]:
            shield_suggestions(im, [{"text": token, "bounds": [80, 370, 160, 400]}])
            self.assertEqual(model_image(im).getpixel((2, 375)), (255, 255, 255))
            self.assertEqual(model_image(im).getpixel((2, 305)), (0, 0, 0))
        with self.assertRaisesRegex(RuntimeError, "protected action"):
            protect([{"text": "联系 " + "13" + "0" * 9 + " 更换"}], "F")
