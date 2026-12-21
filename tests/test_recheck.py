import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

BENCH = Path(__file__).parents[1] / "bench/live"
with patch.object(sys, "path", [str(BENCH), *sys.path]):
    spec = importlib.util.spec_from_file_location("recheck", BENCH / "recheck.py")
    replay = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(replay)


class PublicReplayTest(unittest.TestCase):
    def setUp(self):
        self.inputs = json.loads(
            (BENCH / "long-pairs-events.json").read_text(encoding="utf8")
        )
        self.report = json.loads((BENCH / "long-pairs.json").read_text(encoding="utf8"))

    def test_charts_and_times(self):
        with tempfile.TemporaryDirectory() as folder, redirect_stdout(io.StringIO()):
            result = replay.verify(self.inputs, self.report, Path(folder))
            self.assertAlmostEqual(result, 3.332675, places=5)
            self.assertEqual(len(list(Path(folder).glob("*.svg"))), 3)

    def test_fixed_pairs(self):
        with redirect_stdout(io.StringIO()):
            ratio = replay.verify(
                json.loads(
                    (BENCH / "fixed-pairs-events.json").read_text(encoding="utf8")
                ),
                json.loads((BENCH / "fixed-pairs.json").read_text(encoding="utf8")),
            )
        self.assertAlmostEqual(ratio, 3.622649, places=5)

    def test_bad_event_clock(self):
        self.inputs["trials"]["m9"]["events"][2]["t"] = -1
        with self.assertRaisesRegex(ValueError, "invalid clock"):
            replay.verify(self.inputs, self.report)

    def test_forged_average(self):
        self.report["codex"]["mean_seconds_all"] = 900
        with redirect_stdout(io.StringIO()), self.assertRaisesRegex(ValueError, "mean"):
            replay.verify(self.inputs, self.report)

    def test_repeat_rejected(self):
        self.inputs["pairs"][1] = self.inputs["pairs"][0]
        with self.assertRaisesRegex(ValueError, "repeated"):
            replay.verify(self.inputs, self.report)
