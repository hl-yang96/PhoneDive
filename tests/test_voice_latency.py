import json
import runpy
import unittest
from pathlib import Path

profile = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "bench/live/voice_latency.py")
)["profile"]


class VoiceMetrics(unittest.TestCase):
    def test_all_dispatches_count_even_with_speech_rejections_and_waits(self):
        rows = [
            {"t": 0, "event": "speech"},
            {"t": 1, "event": "dispatch", "op": "A"},
            {"t": 1.2, "event": "voice_context", "image_bytes": 100, "lane": "actor"},
            {"t": 1.2, "event": "send"},
            {"t": 1.3, "event": "propose", "line": "F"},
            {"t": 1.4, "event": "asr", "text": "private transcript"},
            {"t": 2.2, "event": "send"},
            {"t": 2.5, "event": "not_dispatched"},
            {"t": 2.7, "event": "review_start"},
            {"t": 3, "event": "dispatch", "op": "T"},
            {"t": 3.8, "event": "dispatch", "op": "B"},
            {"t": 5, "event": "review_refresh"},
            {"t": 5.1, "event": "result", "text": "private result"},
        ]
        summary = profile(rows, timeline=True)
        self.assertNotIn("private", json.dumps(summary))
        a, b = summary["dispatch_timeline"]
        self.assertEqual(
            [
                a[k]
                for k in (
                    "gap_ms",
                    "asr",
                    "sends",
                    "waits",
                    "rejected",
                    "reviews",
                    "next_send_ms",
                )
            ],
            [2000, 1, 2, 1, 1, 1, 200],
        )
        self.assertEqual(b["gap_ms"], 800)
        self.assertIsNone(b["next_send_ms"])
        self.assertEqual(summary["actor"]["image_url_bytes"], 100)
        self.assertEqual(summary["under_2s"], 1)
        self.assertNotIn("dispatch_timeline", profile(rows))
