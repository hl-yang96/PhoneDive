import asyncio
import time
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock

import numpy as np
from PIL import Image

from phonedive.duplex import Frame, run
from phonedive.parallel import displacement, readable, retarget
from phonedive.tracks import Tracks


def texture(n=1):
    pixels = np.random.default_rng(n).integers(0, 255, (300, 150), dtype=np.uint8)
    return Frame(
        n,
        time.monotonic(),
        Image.fromarray(pixels).resize((300, 600), 0).convert("RGB"),
        "app",
    )


def move(f, dy):
    return Frame(
        f.seq + 1,
        f.stamp + 1 / 30,
        Image.fromarray(np.roll(np.asarray(f.image), dy, axis=0)),
        f.window,
    )


class Matching(unittest.TestCase):
    def test_vertical_shift_and_limits(self):
        f = texture()
        for op, d in [("N", -45), ("P", 25)]:
            g = move(f, d)
            self.assertEqual(displacement(f, g, op), d)
            self.assertEqual(retarget(f, g, d, "T 112 250"), f"T 112 {250 + d}")
            self.assertIsNone(retarget(f, g, d, "T 112 48"))
            self.assertIsNone(retarget(f, g, d, "N"))
            self.assertIsNone(displacement(f, replace(g, window="other"), op))
        self.assertIsNone(displacement(f, move(f, 25), "N"))
        self.assertIsNone(displacement(f, move(f, -130), "N"))

    def test_occlusion_reorder_duplicate(self):
        f = texture()
        g = move(f, -12)
        g.image.paste("red", (99, 228, 145, 242))
        self.assertIsNone(displacement(f, g, "N"))
        self.assertIsNone(retarget(f, g, -12, "T 110 250"))
        g = move(f, -12)
        g.image.paste(f.image.crop((0, 200, 300, 300)), (0, 420))
        self.assertIsNone(retarget(f, g, -12, "T 110 250"))
        self.assertIsNone(displacement(f, g, "N"))
        self.assertFalse(readable(Image.new("RGB", (300, 600), "white")))


class PipelineTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        # Adjacent calls to the monotonic clock can tie on Windows.
        self.f = replace(texture(), stamp=time.monotonic() - 0.05)
        self.g = texture(2)
        self.current = self.f
        self.events = []

        def wait(seq, timeout):
            time.sleep(0.004)
            return seq < self.current.seq

        async def observe(*_):
            return self.current

        self.driver = SimpleNamespace(
            p=SimpleNamespace(package="app"),
            v=SimpleNamespace(wait=wait),
            latest=lambda: self.current,
            observe=observe,
            valid=AsyncMock(return_value=True),
            settle=AsyncMock(),
            audit_candidate=observe,
            page_backend="bounded",
        )
        self.tr = Tracks(
            None, "m", "request", self.driver, self.log, slow=False, parallel=2
        )
        self.addAsyncCleanup(self.tr.close)
        await asyncio.wait_for(self.tr.pipeline.changed.wait(), 1)
        self.assertIs(self.tr.pipeline.frame, self.f)
        self.motion_seen = asyncio.Event()

    def log(self, k, **kw):
        self.events.append(k)
        if k == "motion_seen":
            self.motion_seen.set()

    async def test_decoder_pause_does_not_select_mid_drag(self):
        self.driver.page_brake = float("inf")
        sample = asyncio.create_task(self.tr.pipeline.sample(self.f, "N"))
        self.current = replace(self.g, stamp=time.monotonic())
        await asyncio.wait_for(self.motion_seen.wait(), 1)
        await asyncio.sleep(0.115)
        self.assertIn("motion_seen", self.events)
        self.assertNotIn("frame_selected", self.events)
        self.driver.page_brake = time.monotonic()
        await asyncio.sleep(0.12)
        self.current = replace(self.g, seq=3, stamp=time.monotonic())
        result = await asyncio.wait_for(sample, 0.5)
        self.assertEqual(result.seq, 3)

    async def test_before_release_and_after_feedback(self):
        started = asyncio.Event()
        sequence = []

        async def plan(im, h, live, req):
            if not h:
                yield "N|"
                await asyncio.sleep(0.01)
                yield "data;"
            else:
                self.assertEqual(h, [("N", "data")])
                sequence.append("predict")
                started.set()
                yield "T 150 300;" if len(h) == 1 else "X stop;"

        async def act(f, cmd):
            sequence.append(cmd)
            if cmd == "N":
                self.driver.motion_start()
                self.current = replace(self.g, stamp=time.monotonic())
                await asyncio.wait_for(started.wait(), 0.6)
                sequence.append("released")
            else:
                self.tr.inhibit()
            return True

        self.driver.act = act
        with self.assertRaises(asyncio.CancelledError):
            await asyncio.wait_for(
                run(
                    self.driver,
                    plan,
                    "duplex",
                    4,
                    self.log,
                    tracks=self.tr,
                    reviewer=True,
                ),
                1.5,
            )
        self.assertEqual(sequence, ["N", "predict", "released", "T 150 300"])
        self.assertIn("preview_hit", self.events)
        self.assertLess(self.events.index("feedback"), self.events.index("preview_hit"))

    async def test_takeover_veto_before_injection(self):
        ready = asyncio.Event()
        gate = asyncio.Event()

        async def act(f, cmd):
            ready.set()
            await gate.wait()
            return not self.driver.dispatch_veto()

        self.driver.act = act
        p = self.tr.pipeline
        old = p.ticket(self.f)
        pending = asyncio.create_task(p.submit(self.f, "T 20 70"))
        await ready.wait()
        self.assertFalse(p.valid(old))
        self.tr.inhibit()
        gate.set()
        self.assertFalse(await pending)
        self.assertFalse(await p.submit(self.g, "B"))
        self.assertEqual(self.events.count("executor_start"), 1)

    async def test_no_action_from_changed_task(self):
        self.tr.turn = self.tr.request(self.f, [])
        self.tr.inhibit()
        self.assertIsNone(self.tr.reconcile(self.f, "N", ""))
        self.assertEqual(self.tr.reconcile(self.f, "X blocked", ""), "X blocked")

    async def test_candidate_revoked_before_feedback(self):
        self.current = replace(self.g, stamp=time.monotonic())
        started = asyncio.Event()

        async def planner(*args):
            started.set()
            await asyncio.sleep(1)
            yield "T 100 200;"

        self.tr.prepare_next(planner, self.f, "N", [("N", "")])
        await asyncio.wait_for(started.wait(), 0.5)
        self.current = texture(3)
        await asyncio.wait_for(self.tr.scout, 0.4)
        self.assertIn("preview_revoked", self.events)
        self.assertIsNone(self.tr.candidate)

    async def test_identical_frame_inspected_once_even_if_scout_cancelled(self):
        from unittest.mock import patch

        from phonedive.studio import StudioDriver

        self.driver.v.latest = lambda: (0, 0, self.f.image)
        driver = StudioDriver(self.driver.p, self.driver.v, "tool", self.log)
        driver.share_ocr = True
        with patch("phonedive.agent.inspect_screen", return_value=[1]) as inspect:
            task = asyncio.create_task(driver.inspect_frame(self.f))
            await asyncio.sleep(0)
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            self.assertEqual(await driver.inspect_frame(self.f), [1])
            await driver.inspect_frame(replace(self.f, image=self.g.image))
            self.assertEqual(inspect.call_count, 2)

    async def test_silence_does_not_dispatch_or_count_as_action(self):
        self.tr.model_wait = True
        self.driver.act = AsyncMock()
        calls = []

        async def predict(im, h, live, req):
            calls.append(req)
            if len(calls) == 1:
                req.silent = True
                self.current = self.g
                yield "W;"
            else:
                yield "X stop;"

        result = await run(
            self.driver, predict, "duplex", 1, self.log, tracks=self.tr, reviewer=True
        )
        self.assertEqual(result, "X stop")
        self.assertIn("model_wait", self.events)
        self.assertNotIn("executor_start", self.events)
        self.assertNotIn("applied", self.events)
        self.driver.act.assert_not_called()

    async def test_chroma_does_not_authorize_a_tap(self):
        from phonedive.parallel import minor_chroma

        f = texture()
        im = f.image.copy()
        im.paste((120, 120, 120), (51, 90, 54, 93))
        source = replace(f, image=im)
        noisy = im.copy()
        noisy.paste((120, 120, 145), (51, 90, 54, 93))
        dest = Frame(4, f.stamp + 1 / 30, noisy, f.window)
        self.assertTrue(minor_chroma(source, dest))
        self.tr.turn = self.tr.request(source, [])
        self.tr.turn.color_only = True
        self.assertIsNone(self.tr.reconcile(dest, "T 110 250", ""))
        self.assertEqual(self.tr.reconcile(dest, "N", "note"), "N")
        noisy.paste("black", (51, 90, 54, 93))
        self.assertFalse(minor_chroma(source, dest))

    async def test_raster_jitter_rejects_transitions(self):
        from phonedive.parallel import raster_jitter

        f = texture()
        im = f.image.copy()
        im.paste(f.image.crop((0, 240, 300, 241)), (0, 241))
        g = Frame(5, f.stamp + 1 / 30, im, f.window)
        self.assertTrue(raster_jitter(f, g))
        self.assertFalse(raster_jitter(f, move(f, -12)))
        im.paste("black", (100, 110, 230, 180))
        self.assertFalse(raster_jitter(f, g))
