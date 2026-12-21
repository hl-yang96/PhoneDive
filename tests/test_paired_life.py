import unittest

from bench.life.protocol import PAIRED_CHECKS, paired_prompt
from bench.life.score import grade


class PairedTests(unittest.TestCase):
    def test_distinct_rental_arms(self):
        before, _ = paired_prompt("rental", {})
        after, brief = paired_prompt("rental", {}, unavailable=["com.sankuai.meituan"])
        self.assertEqual(
            before, ["ctrip.android.view", "com.sankuai.meituan", "com.Qunar"]
        )
        self.assertEqual(after, ["ctrip.android.view", "com.Qunar"])
        self.assertIn("禁止进入", brief)
        self.assertNotIn("高德", brief)
        self.assertIn("72小时", brief)

    def test_date_scoring(self):
        _, text = paired_prompt(
            "date", {"origin_a": "x", "origin_b": "y", "destination": "private"}
        )
        self.assertNotIn("private", text)
        self.assertEqual(len(PAIRED_CHECKS["date"]), 10)
        row = {"case": "date", "protocol": "paired-300-v1", "elapsed_s": 60}
        review = {
            "items": [[2, 2, [1]]] * 8 + [[0, 0, []]] * 2,
            "delivered": True,
            "reason": "answer",
        }
        self.assertEqual(grade(row, review)["completion"], 80)
