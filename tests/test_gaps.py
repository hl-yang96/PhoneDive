import unittest

from bench.life.gaps import audit


class GapTest(unittest.TestCase):
    def test_cancellation_and_parallel_predictions(self):
        names = ["observe", "applied", "closed", "observe", "preview_hit", "first_token", "cancel", "closed", "observe", "first_token", "ready", "applied", "review_start"]
        events = [{"event": kind, "t": i} for i, kind in enumerate(names)]
        result = audit(events)
        self.assertEqual(result["seconds"], 10)
        self.assertEqual(
            result["stages"],
            {
                "feedback": 1,
                "observe_wait": 2,
                "until_first": 3,
                "decode": 3,
                "dispatch": 1,
                "review": 0,
            },
        )
        with self.assertRaises(ValueError):
            audit(events[::-1])
