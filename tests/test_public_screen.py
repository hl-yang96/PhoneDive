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

    async def test_inline_panel_has_only_whitelisted_pixels_and_os_back(self):
        from phonedive.agent import audit_observation
        from phonedive.runtime import model_image

        def row(text, y):
            return {"text": text, "bounds": (20, y, 160, y + 19)}

        im = Image.new("RGB", (400, 800), "black")
        rows = [row("SUV 5座 自动挡", 300), row("证件要求", 600), row("去支付", 720)]
        for source in [rows[:2], rows]:
            guarded = audit_observation(im, source, allow_extract=True)
            protect(guarded, "B")
            for cmd in ["T 50 300", "N", "D 30 50", "I x", "A 0"]:
                with self.assertRaises(RuntimeError):
                    protect(guarded, cmd)
            for actual in [im, im.resize((200, 400))]:
                clean = model_image(actual)
                self.assertEqual(
                    clean.getpixel((25, round(0.38 * actual.height))), (0, 0, 0)
                )
                self.assertEqual(
                    clean.getpixel((25, round(0.76 * actual.height))), (255, 255, 255)
                )
                self.assertEqual(
                    clean.getpixel((25, round(0.91 * actual.height))), (255, 255, 255)
                )
            with self.assertRaises(RuntimeError):
                audit_observation(im, source)
        for more in [
            row("订单填写", 80),
            row("去支付", 300),
            row("联系手机", 600),
            row("安全验证", 70),
        ]:
            with self.assertRaises(RuntimeError):
                audit_observation(im, rows + [more], allow_extract=True)

    async def test_video_header_revalidates_exit_only_catalog_for_back(self):
        import time

        from phonedive.duplex import Frame

        driver = Android.__new__(Android)
        driver.tool = "unused"
        driver.prefetch = driver.pending_resume = None
        driver.exit_only_allowed = Mock(return_value=True)
        driver.event = Mock()
        f = Frame(1, time.monotonic(), Image.new("RGB", (400, 800)), "a/.Catalog")
        new = Frame(2, f.stamp, f.image.copy(), f.window)
        driver.fresh = Mock(return_value=new)
        rows = [
            {"text": "证件要求", "bounds": (10, 570, 100, 590)},
            {"text": "去支付", "bounds": (20, 730, 70, 768)},
        ]
        with (
            patch("phonedive.agent.inspect_screen", return_value=rows) as audit,
            patch("phonedive.agent.changed", return_value=True),
            patch("phonedive.agent.stable_page_body", return_value=True),
        ):
            self.assertTrue(await driver.valid(f, "B"))
            audit.return_value = rows + [
                {"text": "订单填写", "bounds": (10, 40, 160, 60)}
            ]
            with self.assertRaisesRegex(RuntimeError, "protected action"):
                await driver.valid(f, "B")

    def test_explanatory_copy_is_not_an_order_header_or_clickable(self):
        row = {
            "text": "以上权益可在填写订单时进行兑换操作",
            "bounds": (10, 620, 270, 650),
        }
        protect([row], "F")
        with self.assertRaises(ProtectedTarget):
            protect([row], "T 70 630")
        for header in ["订单填写", "填写订单", "立即填写订单", "联系手机", "去支付"]:
            with self.assertRaisesRegex(RuntimeError, "protected action"):
                protect([row, {"text": header}], "F")
        with self.assertRaisesRegex(RuntimeError, "protected action"):
            protect([{**row, "text": row["text"] + "填写订单"}], "F")
