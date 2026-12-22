import time
import unittest
from unittest.mock import Mock

from PIL import Image, ImageDraw

from phonedive.agent import Android
from phonedive.duplex import Frame
from phonedive.readiness import centered_progress, placeholders


class ReadinessTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.text = Image.new("RGB", (144, 288), "white")
        draw = ImageDraw.Draw(self.text)
        for i in range(4):
            draw.text((10, 40 + i * 12), "ABC 123", fill="black")
        self.sheet = self.text.copy()
        draw = ImageDraw.Draw(self.sheet)
        for i in range(6):
            y = 140 + i * 12
            draw.rectangle((12, y, 114, y + 2), fill=(239, 239, 239))

    def status_panel(self):
        image = Image.new("RGB", (576, 1280), "white")
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((210, 610, 366, 670), radius=12, fill="#303030")
        draw.text((236, 630), "Loading...", fill="white", font_size=17)
        return image

    def test_compact_panel_does_not_match_dark_screens_or_background_changes(self):
        self.assertTrue(centered_progress(self.status_panel()))
        self.assertFalse(centered_progress(self.text))
        image = Image.new("RGB", (576, 1280), "black")
        ImageDraw.Draw(image).text((230, 630), "Loading...", fill="white", font_size=17)
        self.assertFalse(centered_progress(image))
        image = Image.new("RGB", (576, 1280), "white")
        ImageDraw.Draw(image).rectangle((0, 30, 575, 250), fill="black")
        self.assertFalse(centered_progress(image))

    async def test_voice_waits_for_result_after_progress_panel_but_never_forever(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        from phonedive.speech_run import Request

        panel = self.status_panel()
        source = Frame(0, 0, Image.new("RGB", panel.size, "gray"), "app")
        result = Image.new("RGB", panel.size, "white")
        content = result.copy()
        ImageDraw.Draw(content).rectangle((0, 300, 576, 540), fill="gray")
        for kind in ("ready", "delayed", "stuck"):
            now = [0.0]

            async def sleep(seconds, now=now):
                now[0] += seconds

            def frame(kind=kind, now=now):
                t = now[0]
                im = (
                    panel
                    if kind == "stuck" or (kind == "delayed" and t < 0.69)
                    else (result if t < 0.83 else content)
                )
                return Frame(int(t * 60), t, im, "app")

            dev = Mock()
            dev.latest.side_effect = frame
            r = Request(SimpleNamespace(cart=None), Mock())
            with (
                patch(
                    "phonedive.speech_run.time",
                    SimpleNamespace(monotonic=lambda now=now: now[0]),
                ),
                patch("phonedive.speech_run.asyncio.sleep", sleep),
            ):
                self.assertTrue(await r.transition(dev, source))
            dev.act.assert_not_called()
            if kind == "ready":
                self.assertLess(now[0], 0.2)
            elif kind == "delayed":
                self.assertTrue(0.89 <= now[0] < 1.0)
                r.emit.assert_any_call("progress_panel")
            else:
                self.assertTrue(1.25 <= now[0] < 1.28)

    def test_modal_and_real_text(self):
        self.assertTrue(placeholders(self.sheet))
        self.assertFalse(placeholders(self.text))
        self.assertFalse(placeholders(Image.new("RGB", (144, 288), "white")))

    def test_irregular_skeleton_versus_price_rows(self):
        im = Image.new("L", (144, 288), 255)
        draw = ImageDraw.Draw(im)
        for i in range(12):
            y = 40 + 16 * i
            draw.rectangle((10, y, 48 + i, y + 4), fill=235)
        self.assertTrue(placeholders(im))
        for i in range(12):
            draw.text((12, 37 + 16 * i), "50", fill=20)
        self.assertFalse(placeholders(im))

    async def test_rechecks_after_loading_or_deadline(self):
        before = Frame(5, time.monotonic(), self.sheet, "app")
        after = Frame(6, time.monotonic(), self.text, "app")
        for budget in (0, 0.2):
            driver = Mock()
            driver.latest.return_value = after
            driver.fresh.return_value = after
            self.assertIs(await Android.wait_for_content(driver, before, budget), after)
            driver.fresh.assert_called_once()
            driver.act.assert_not_called()

    async def test_repeat_wait_only_on_identical_unresolved_window(self):
        f = Frame(5, time.monotonic(), self.sheet, "app")
        driver = Mock(low_latency=True)
        driver.fresh.return_value = f
        await Android.wait_for_content(driver, f, 0)
        self.assertTrue(Android.same_skeleton(driver, f))
        for image, window in ((self.sheet, "another"), (self.text, "app")):
            self.assertFalse(
                Android.same_skeleton(driver, Frame(6, f.stamp, image, window))
            )
        driver.low_latency = False
        self.assertFalse(Android.same_skeleton(driver, f))

    def test_paired_blocks_on_gray_sheet(self):
        cards = Image.new("RGB", (144, 288), (246, 246, 246))
        draw = ImageDraw.Draw(cards)
        draw.rectangle((4, 180, 58, 187), fill=(225, 225, 225))
        self.assertFalse(placeholders(cards))
        draw.rectangle((90, 180, 139, 187), fill=(225, 225, 225))
        self.assertTrue(placeholders(cards))
        draw.rectangle((94, 180, 110, 187), fill="black")
        self.assertFalse(placeholders(cards))

    def test_one_faint_selected_filter_row_still_has_content(self):
        im = Image.new("L", (144, 288), 255)
        draw = ImageDraw.Draw(im)
        for y in range(32, 256, 16):
            draw.rectangle((12, y, 110, y + 4), fill=235)
        for i in range(6):
            y = 24 + i * 40
            draw.rectangle((5, y, 22, y + (1 if i == 3 else 5)), fill=30)
        self.assertFalse(placeholders(im))
        draw.rectangle((5, 144, 22, 145), fill=255)
        self.assertTrue(placeholders(im))

    def test_loaded_filter_gutters_and_partial_sheet(self):
        im = Image.new("L", (144, 288), 255)
        draw = ImageDraw.Draw(im)
        for y in range(32, 256, 16):
            draw.rectangle((12, y, 110, y + 4), fill=235)
        for y in range(40, 256, 16):
            draw.rectangle((5, y, 22, y + 3), fill=30)
        self.assertFalse(placeholders(im))
        for y in range(152, 256, 16):
            draw.rectangle((5, y, 22, y + 3), fill=255)
        self.assertTrue(placeholders(im))
