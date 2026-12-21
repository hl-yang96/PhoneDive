import unittest

from bench.life.score import grade, pair


class GradingTest(unittest.TestCase):
    def setUp(self):
        self.row = dict(
            case="date",
            mode="codex",
            elapsed_s=100,
            run="a",
            cohort="v2",
            model="same",
            requests=1,
            receipts=1,
            input_tokens=80,
            output_tokens=20,
        )

    def score(self, n):
        marks = [[2, 2, [5]]] * n + [[0, 1, [3]]] * (11 - n)
        return grade(self.row, dict(reason="answer", items=marks, delivered=True))

    def test_threshold_and_quality(self):
        self.assertEqual(self.score(8)["verdict"], "partial")
        r = self.score(9)
        self.assertEqual(
            (r["verdict"], r["completion"], r["coverage"]), ("pass", 81.8, 90.9)
        )
        other = dict(self.score(10), mode="phonedive")
        self.assertIsNone(pair(r, other))
        self.assertIsNone(pair(r, dict(r, mode="phonedive", cohort="v1")))
        self.assertIsNone(pair(r, dict(r, mode="phonedive", verdict="partial")))

    def test_no_auto_credit(self):
        self.assertIsNone(grade(self.row, None)["completion"])
        self.assertIsNone(grade(self.row, dict(reason="adapter_error"))["completion"])
        for item in ([1, 0, []], [0, 2, []], [0, 1, [101]], [2, 2, [20]]):
            with self.assertRaises(ValueError):
                grade(
                    self.row, dict(reason="timeout", items=[item] * 11, delivered=False)
                )

    def test_receipts(self):
        r = self.score(10)
        b = dict(r, mode="phonedive", run="b", elapsed_s=50, output_tokens=120)
        self.assertEqual(
            pair(r, b),
            dict(runs=["a", "b"], latency=[50, 100], token_cost=[100, 50], speedup=2),
        )
        self.assertIsNone(pair(r, dict(b, receipts=None))["token_cost"])
        self.assertIsNone(pair(r, dict(b, model="other"))["token_cost"])

    def test_no_cross_protocol(self):
        a = self.score(10)
        self.assertIsNone(
            pair(
                dict(a, protocol="life-v1"),
                dict(a, protocol="life-v2", mode="phonedive"),
            )
        )

    def test_unmatched_times_are_visible_without_ranking(self):
        from bench.life.report import tables

        def row(points, mode):
            return dict(
                self.score(points),
                protocol="life-v2",
                mode=mode,
                run=mode,
                zh="说明",
                en="note",
                cached_tokens=0,
            )

        for zh in (True, False):
            a, b = row(8, "codex"), row(9, "phonedive")
            result = tables([a, b], zh)
            main, logs = result.split("<details>")
            self.assertIn("100.0s", main)
            self.assertIn("1.00×", main)
            self.assertIn("100.0s", logs)
            self.assertNotIn("1×", main)
            main = tables([row(9, "codex"), b, row(9, "freefall")], zh).split(
                "<details>"
            )[0]
            self.assertIn("100.0s", main)
            self.assertIn("1×", main)
            self.assertIn("vs Freefall 100", main)
            self.assertIn("vs PhoneDive 100", main)

    def test_a_later_stop_does_not_hide_either_result(self):
        from bench.life.report import tables

        r = dict(
            self.score(8), protocol="life-v2", zh="说明", en="note", cached_tokens=0
        )
        stop = dict(r, run="b", delivered=False, completion=0, elapsed_s=20)
        for zh in (True, False):
            main = tables([r, stop], zh).split("<details>")[0]
            self.assertIn("100.0s", main)
            self.assertIn("20.0s", main)
            self.assertNotIn("5.00×", main)
