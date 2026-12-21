import json
import tempfile
import unittest
from pathlib import Path

from bench.life.summary import summarize


class SummaryTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.events = [
            dict(
                event="start", t=0, case="date", mode="phonedive", task_hash="sensitive"
            ),
            dict(event="codex_request", t=0.5),
            dict(event="usage", t=1, tokens=100, cached=80, output=7),
            dict(event="applied", t=2, op="T"),
            dict(event="codex_request", t=3),
            dict(event="applied", t=4, op="B"),
            dict(event="declared", t=5, ok=True),
            dict(event="end", t=6),
        ]

    def summary(self):
        (self.folder / "trace.jsonl").write_text(
            "\n".join(map(json.dumps, self.events)), encoding="utf-8"
        )
        return summarize(self.folder)

    def test_unfinished_and_overclaim(self):
        r = self.summary()
        self.assertEqual((r["actions"], r["median_gap_s"], r["elapsed_s"]), (2, 2, 6))
        self.assertEqual(
            (r["receipts"], r["requests"], r["verdict"]), (1, 2, "unreviewed")
        )
        self.assertNotIn("sensitive", str(r))
        self.events.pop()
        with self.assertRaises(ValueError):
            self.summary()

    def test_unknown_is_not_zero(self):
        self.events.pop(2)
        self.assertIsNone(self.summary()["input_tokens"])
        self.events[1]["t"] = 100
        with self.assertRaises(ValueError):
            self.summary()
