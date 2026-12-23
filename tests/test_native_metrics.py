import json
import runpy
import unittest
from pathlib import Path

profile = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "bench/live/native_metrics.py")
)["profile"]


class NativeMetrics(unittest.TestCase):
    def test_no_cross_goal_gap_or_leaked_text(self):
        a, b = profile(
            [
                {"t": 0, "kind": "start"},
                {"t": 0.2, "kind": "dispatch"},
                {"t": 0.4, "kind": "asr", "text": "sensitive"},
                {"t": 1, "kind": "audio_end"},
                {"t": 2, "kind": "dispatch"},
                {"t": 3, "kind": "dispatch"},
                {"t": 4, "kind": "question", "text": "sensitive"},
                {"t": 8, "kind": "start"},
                {"t": 9, "kind": "dispatch"},
                {"t": 10, "kind": "audio_end"},
            ]
        )
        self.assertEqual(
            (a["gap_ms"], a["unchanged_asr_ms"], a["post_audio_n"]), (1400, 1000, 1)
        )
        self.assertEqual((a["outcome"], b["outcome"]), ("question", "unfinished"))
        self.assertIsNone(b["gap_ms"])
        self.assertIsNone(b["elapsed_ms"])
        self.assertNotIn("sensitive", json.dumps(a))

    def test_overlap_is_joined_by_request_including_late_receipts(self):
        case = profile(
            [
                {"t": 0, "kind": "start"},
                {"t": 0.1, "kind": "send", "lane": "actor", "request": 2},
                {"t": 0.2, "kind": "send", "lane": "planner", "request": 3},
                {"t": 0.35, "kind": "proposal", "request": 2},
                {"t": 0.4, "kind": "dispatch", "request": 2},
                {"t": 0.5, "kind": "audio_end"},
                {"t": 0.51, "kind": "answer"},
                {"t": 0.6, "kind": "openai_usage", "request": 2},
                {"t": 0.7, "kind": "send", "lane": "actor", "request": 4},
                {"t": 0.8, "kind": "dispatch", "request": 4},
                {"t": 0.9, "kind": "openai_usage", "request": 4},
            ]
        )[0]
        actor = case["inference"]["actor"]
        self.assertEqual(case["elapsed_ms"], 510)
        self.assertEqual(case["dispatches"], 1)
        self.assertEqual(actor["proposal_ms"], 250)
        self.assertEqual(actor["dispatch_before_usage_n"], 1)
        self.assertEqual(actor["dispatch_before_usage_ms"], 200)
        self.assertEqual(actor["reported"], 1)
        self.assertIsNone(case["inference"]["planner"]["proposal_ms"])

    def test_interval_stages_ignore_planning_and_unmatched_proposals(self):
        case = profile(
            [
                {"t": 0, "kind": "start"},
                {"t": 1, "kind": "dispatch"},
                {"t": 1.1, "kind": "send", "lane": "planner", "request": 1},
                {"t": 1.2, "kind": "send", "lane": "actor", "request": 2},
                {"t": 1.3, "kind": "proposal", "request": 1},
                {"t": 2, "kind": "proposal", "request": 2},
                {"t": 2.1, "kind": "dispatch", "request": 2},
                {"t": 3, "kind": "send", "lane": "actor", "request": 3},
                {"t": 4, "kind": "send", "lane": "actor", "request": 4},
                {"t": 5, "kind": "dispatch", "request": 4},
                {"t": 6, "kind": "dispatch", "request": 5},
            ]
        )[0]
        self.assertEqual(
            case["intervals"],
            {
                "single_n": 1,
                "single_ms": 1100,
                "before_send_ms": 200,
                "send_to_proposal_ms": 800,
                "proposal_to_dispatch_ms": 100,
                "multi_n": 1,
                "multi_ms": 2900,
                "unmatched_n": 1,
            },
        )

    def test_parallel_usage_and_missing_receipts(self):
        data = profile(
            [
                {"t": 0, "kind": "start"},
                {"t": 0.1, "kind": "send", "request": 11, "lane": "actor"},
                {"t": 0.2, "kind": "send", "request": 12, "lane": "planner"},
                {"t": 0.3, "kind": "openai_first_delta", "request": 11},
                {
                    "t": 0.6,
                    "kind": "openai_usage",
                    "request": 11,
                    "tokens": 100,
                    "cached": 90,
                },
                {"t": 0.7, "kind": "send", "request": 13, "lane": "actor"},
                {
                    "t": 0.8,
                    "kind": "openai_usage",
                    "request": 12,
                    "tokens": 900,
                    "cached": 90,
                },
            ]
        )[0]["inference"]
        self.assertEqual(data["all"]["cache_pct"], 18)
        self.assertEqual(data["actor"]["sent"], 2)
        self.assertEqual(data["actor"]["reported"], 1)
        self.assertEqual(data["actor"]["first_ms"], 200)
        self.assertEqual(data["planner"]["full_ms"], 600)
        self.assertIsNone(data["planner"]["first_ms"])
