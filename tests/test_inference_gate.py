import asyncio
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from PIL import Image

from phonedive.duplex import Frame
from phonedive.studio import StudioDriver
from phonedive.tracks import Strategy, Tracks


def frame(seq, value=255, window="public"):
    return Frame(
        seq, time.monotonic() - 1, Image.new("RGB", (72, 144), (value,) * 3), window
    )


class GateTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.seen = []
        self.log = lambda kind, **kw: self.seen.append(kind)
        self.dev = SimpleNamespace(
            p=SimpleNamespace(package="app"), latest=lambda: frame(4)
        )
        self.tr = Tracks(None, "model", "goal", self.dev, self.log, slow=False)
        self.addAsyncCleanup(self.tr.close)

    def commit(self, cmd, note=""):
        self.tr.turn = self.tr.request(frame(1), [])
        h = [(cmd, note)]
        self.tr.commit(frame(1), h)
        return h

    async def test_changed_or_new_facts_do_not_wait(self):
        for f in [frame(2, 0), frame(2, window="other")]:
            self.assertFalse(await self.tr.defer_unchanged(f, self.commit("T 5 5")))
        f = frame(2)
        f.image.putpixel((5, 6), (1, 1, 1))
        self.assertFalse(await self.tr.defer_unchanged(f, self.commit("T 5 5")))
        self.assertFalse(
            await self.tr.defer_unchanged(frame(2), self.commit("B", "new evidence"))
        )
        h = self.commit("N")
        h.append(("Withheld", "different"))
        self.assertFalse(await self.tr.defer_unchanged(frame(2), h))

    async def test_delayed_arrival_observe_again_before_predicting(self):
        self.dev.latest = lambda: frame(5, 0)
        h = self.commit("T 5 5")
        self.assertTrue(await self.tr.defer_unchanged(frame(2, 254), h))
        self.assertEqual(len(h), 1)
        self.assertIn("input_changed", self.seen)
        self.assertFalse(self.tr.work)

    async def test_unchanged_page_times_out_to_new_information_only_once(self):
        h = self.commit("N")
        self.assertTrue(await self.tr.defer_unchanged(frame(2), h))
        self.assertEqual(h[-1][0], "No visible response")
        self.assertFalse(await self.tr.defer_unchanged(frame(3), h))

    async def test_no_unchanged_scout_and_no_duplicate_strategy(self):
        self.dev.preview = AsyncMock(return_value=frame(2))
        self.tr.prepare_next(None, frame(1), "T 5 5", [("T 5 5", "")])
        await self.tr.scout
        self.assertIsNone(self.tr.candidate)
        s = Strategy(None, "model", "goal", self.log)
        s.last_snapshot = (frame(1), (), 0)
        s.last_app = "app"
        s.tick([], "app", frame(2))
        self.assertIsNone(s.job)
        self.assertIn("strategy_unchanged", self.seen)
        await s.close()

    async def test_two_audits_suffice_for_autoplay_above_fixed_content(self):
        from PIL import ImageDraw

        def sample(i):
            im = Image.new("RGB", (288, 576), "white")
            d = ImageDraw.Draw(im)
            d.rectangle((8, 320, 250, 351), fill="black")
            d.rectangle((0, 40, 280, 150), fill=("red", "white", "black", "white")[i])
            return Frame(i, time.monotonic() - 1 + i / 10, im, "app")

        driver = object.__new__(StudioDriver)
        driver.coalesce_fades = True
        driver.event = self.log
        driver.audit = asyncio.Future()
        driver.audit.set_result([{"text": "ok"}])
        driver.latest = iter([sample(1), sample(3)]).__next__
        driver.settle = AsyncMock()
        with patch(
            "phonedive.studio.Android.observe",
            new=AsyncMock(side_effect=[sample(0), sample(2)]),
        ):
            self.assertEqual((await driver.observe(False)).seq, 2)
        driver.settle.assert_awaited_once()
        self.assertIn("stable_body_observed", self.seen)

    async def test_animation_reaudit(self):
        audit = asyncio.Future()
        audit.set_result([{"text": "OK"}])
        d = SimpleNamespace(
            audit=audit,
            coalesce_fades=True,
            latest=lambda: frame(3, 0),
            settle=AsyncMock(),
            event=self.log,
        )
        driver = object.__new__(StudioDriver)
        driver.__dict__.update(vars(d))
        with patch(
            "phonedive.studio.Android.observe",
            new=AsyncMock(side_effect=[frame(1), frame(3, 0)]),
        ):
            f = await driver.observe(False)
        self.assertEqual(f.seq, 3)
        self.assertIn("animation_deferred", self.seen)
        d.settle.assert_awaited_once()

    async def test_completed_duplicate_checks_state_before_actor_and_planner(self):
        async def model(*args):
            yield "W;"

        pending = await self.tr.consume(model, frame(1), [], False)
        await self.tr.active
        self.assertEqual([x async for x in pending], ["W;"])
        self.assertFalse(
            await self.tr.duplicate_prediction(frame(2), [("Withheld", "new")])
        )
        self.assertFalse(await self.tr.duplicate_prediction(frame(2, 0), []))
        self.dev.latest = lambda: frame(3, 0)
        self.assertTrue(await self.tr.duplicate_prediction(frame(2), []))
        self.assertEqual(self.tr.serial, 1)
        self.assertIn("duplicate_prediction_skipped", self.seen)

    async def test_page_speculation_cancelled_before_upload(self):
        self.tr.continuation = AsyncMock()
        self.dev.preview = AsyncMock(return_value=frame(2, 0))
        self.tr.prepare_next(None, frame(1), "N", [("N", "")])
        await asyncio.sleep(0.02)
        self.tr.discard_preview()
        self.dev.preview.assert_not_awaited()


class TickerTest(unittest.TestCase):
    def test_header_and_small_ticker_preserve_inference_but_not_tap(self):
        from PIL import ImageDraw

        from phonedive.duplex import changed, interrupt, stable_page_body

        a = Image.new("RGB", (288, 576), "white")
        ImageDraw.Draw(a).rectangle((30, 399, 219, 420), fill="black")
        b = a.copy()
        draw = ImageDraw.Draw(b)
        draw.rectangle((0, 36, 287, 136), fill="black")
        draw.rectangle((60, 300, 218, 318), fill="black")
        old, new = Frame(1, 1, a, "detail"), Frame(2, 2, b, "detail")
        self.assertFalse(interrupt(old, new))
        self.assertTrue(changed(old, new, "T 113 305"))
        self.assertFalse(stable_page_body(old, new))
        draw.rectangle((101, 422, 141, 470), fill="black")
        self.assertTrue(interrupt(old, new))
