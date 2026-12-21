import unittest

from bench.life.track_usage import analyze


class TrackUsageTest(unittest.TestCase):
    def test_measure_inclusion_separately_from_plans_and_outcomes(self):
        start = {"event": "start", "mode": "phonedive", "t": 0}
        end = {"event": "end", "t": 7}
        result = analyze(
            [
                start,
                {"event": "strategy_start", "t": 1},
                {"event": "strategy_ready", "review": True, "t": 2},
                {"event": "observe", "t": 3, "epoch": 1},
                {"event": "send", "t": 3.1, "planned": False, "memory": True},
                {"event": "discard", "t": 4, "reason": "stale_answer", "epoch": 1},
                {"event": "closed", "t": 4.2, "epoch": 1},
                {"event": "usage", "lane": "actor", "tokens": 23, "output": 4, "t": 5},
                end,
            ]
        )
        self.assertEqual(result["with_progress"], 1)
        self.assertEqual(result["with_advice"], 0)
        self.assertEqual(result["plans_for_review"], 1)
        self.assertEqual(result["review_handoffs"], 0)
        self.assertEqual(result["elapsed_to_retry_s"]["discard"], 1)
        self.assertEqual(result["reported_tokens_by_lane"], {"actor": 27})
        self.assertIsNone(
            analyze([start, {"event": "send", "t": 1}, end])["with_progress"]
        )
        with self.assertRaises(ValueError):
            analyze([start])
        with self.assertRaises(ValueError):
            analyze([start, {"event": "send", "t": 8}, end])
