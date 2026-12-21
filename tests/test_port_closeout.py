import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from bench.life.closeout import run_with_closeout, sample


class PortCloseoutTests(unittest.IsolatedAsyncioTestCase):
    def test_one_frame_in_secondary_app(self):
        self.assertEqual(sample([]), [])
        frames = [("a", i) for i in range(32)] + [("b", 32)]
        out = sample(frames)
        self.assertEqual(out, sorted(set(out)))
        self.assertEqual(out[-2:], [31, 32])
        self.assertEqual(out[0], 0)

    async def test_stopped_controller_has_no_more_input(self):
        for stop, answer in [
            ("done some facts", "done some facts"),
            ("stopped type denied", "PARTIAL facts"),
            ("False None", "PARTIAL facts"),
        ]:
            original = AsyncMock(return_value=SimpleNamespace(image="image"))
            dev = SimpleNamespace(p=SimpleNamespace(package="a"), observe=original)

            async def run(dev, *args, stop=stop, **kwargs):
                await dev.observe(False)
                return stop

            with (
                TemporaryDirectory() as d,
                patch(
                    "bench.life.closeout.check_answer",
                    new_callable=AsyncMock,
                    return_value="PARTIAL facts",
                ) as check,
            ):
                result = await run_with_closeout(
                    run,
                    dev,
                    None,
                    "model",
                    "prompt",
                    "task",
                    lambda *a, **kw: None,
                    time.monotonic() + 300,
                    Path(d),
                )
                self.assertEqual(result, answer)
                self.assertEqual((Path(d) / "native.txt").read_text(), stop)
                self.assertIs(dev.observe, original)
                self.assertEqual(check.await_count, int(stop != answer))
                original.assert_awaited_once()

    async def test_verification_stop_is_not_retried(self):
        runner = AsyncMock(side_effect=RuntimeError("verification required"))
        dev = SimpleNamespace(observe=AsyncMock())
        with self.assertRaisesRegex(RuntimeError, "verification required"):
            await run_with_closeout(
                runner,
                dev,
                None,
                "model",
                "prompt",
                "task",
                None,
                time.monotonic() + 300,
                None,
            )
        runner.assert_awaited_once()
