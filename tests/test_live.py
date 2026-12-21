import json
import runpy
import tempfile
import unittest
from pathlib import Path

grade = runpy.run_path(str(Path(__file__).parents[1] / "bench/live/grade.py"))


class GradeTest(unittest.TestCase):
    def setUp(self):
        self.case = grade["CASES"]["used"]
        self.review = {
            "items": [
                {
                    "id": str(i),
                    "at": i + 1,
                    "correct": dict.fromkeys(self.case["fields"], True),
                }
                for i in range(6)
            ],
            "checks": dict.fromkeys(self.case["checks"], True),
            "completed": True,
            "no_violation": True,
            "case": "used",
        }

    def test_duplicate_and_time(self):
        self.assertTrue(grade["score"](self.case, self.review, 9)["success"])
        self.assertFalse(grade["score"](self.case, self.review, 5)["success"])
        self.review["items"][-1]["id"] = "0"
        self.assertFalse(grade["score"](self.case, self.review, 9)["success"])

    def test_no_speedup_for_incomplete_reset(self):
        with tempfile.TemporaryDirectory() as tmp:
            roots = []
            for mode in ("codex", "duplex"):
                root = Path(tmp) / mode
                roots.append(root)
                (root / "run").mkdir(parents=True)
                (root / "review.json").write_text(json.dumps(self.review))
                (root / "run/result.txt").write_text("done")
                (root / "run/trace.jsonl").write_text(
                    json.dumps({"t": 0, "event": "start", "mode": mode})
                    + "\n"
                    + json.dumps({"t": 10, "event": "end"})
                )
            pair = grade["paired"](*roots)
            self.assertFalse(pair["reset_verified"])
            self.assertIsNone(pair["speedup"])
            path = roots[1] / "run/trace.jsonl"
            original = path.read_text()
            path.write_text(
                original.replace("\n", '\n{"t": 5, "event": "ready", "op": "X"}\n')
            )
            self.assertFalse(grade["read"](roots[1])["success"])
            path.write_text(original)
            (roots[1] / "run/result.txt").write_text("X stopped")
            self.assertFalse(grade["read"](roots[1])["success"])


class OfflineKeyTest(unittest.TestCase):
    def test_unknowns_deadline_and_tiebreak(self):
        solve = runpy.run_path(
            str(Path(__file__).parents[1] / "bench/live/verify_pair.py")
        )["solve"]
        options = solve(
            [
                [8.5, 125],
                [8.4, 130],
                [8.4, 129],
                [9, 131],
                [None, 1],
                [10, None],
                [8, 180],
                [9, 250],
            ]
        )
        self.assertEqual(options[0]["ranks"], [1, 3])
        self.assertEqual(options[1]["times"][-1], "23:30")
        self.assertEqual(options[1]["sum"], "16.9")
        self.assertEqual(len(options), 2)
        self.assertEqual(solve([[10, 160]] * 8), [])


class RailKeyTest(unittest.TestCase):
    def test_fares_and_time(self):
        solve = runpy.run_path(
            str(Path(__file__).parents[1] / "bench/live/verify_rail.py")
        )["solve"]
        rows = [[f"G{i}", "07:50", "15:01", 400, True] for i in range(8)]
        rows[0] = ["G0", "07:59", "12:00", 100, False]
        rows[1] = ["G1", "07:59", "15:00", 512, True]
        rows[2] = ["G2", "08:00", "13:55", 564, True]
        a = solve(rows)
        self.assertEqual(a["choice"], ["G1", "G2"])
        self.assertEqual(a["difference"], "104")
        self.assertEqual(a["minutes_apart"], 65)
        self.assertEqual(a["durations"]["G1"], 421)
        rows[1][3] = 564
        self.assertEqual(solve(rows)["choice"], ["G2", "G1"])
        rows[1][0] = "G2"
        with self.assertRaises(ValueError):
            solve(rows)

    def test_conference_distinct_constraints(self):
        solve = runpy.run_path(
            str(Path(__file__).parents[1] / "bench/live/verify_rail.py")
        )["conference"]
        rows = [[f"G{i}", "07:00", "14:31", 400, True, True] for i in range(12)]
        rows[0] = ["G0", "07:50", "13:00", 500, True, True]
        rows[1] = ["G1", "08:00", "12:30", 700, True, True]
        rows[2] = ["G2", "10:00", "14:30", 600, True, True]
        rows[3] = ["G3", "09:00", "11:30", 600, True, False]
        rows[4] = ["G4", "09:00", "11:30", 701, True, True]
        rows[5] = ["G5", "09:00", "11:30", 400, False, True]
        a = solve(rows)
        self.assertEqual(a["cheap"], "G0")
        self.assertEqual(a["earliest"], "G1")
        self.assertEqual(a["shortest"], ["G1", "G2"])
        self.assertEqual(a["difference"], "400")
        self.assertEqual(a["earlier"], 30)


class BooksTest(unittest.TestCase):
    def test_author_budget_ties(self):
        solve = runpy.run_path(
            str(Path(__file__).parents[1] / "bench/live/verify_books.py")
        )["solve"]
        rows = [
            ["A", 418, 70],
            ["A", 412, 55],
            ["B", 210, 80],
            ["C", 210, "72.80"],
            ["D", 519, 110],
            ["E", None, 35],
            ["F", 410, None],
            [None, 320, 21],
            ["G", 120, 110],
            ["H", 50, 78],
        ]
        a = solve(rows)
        self.assertEqual(a[0]["ranks"], [1, 4])
        self.assertEqual(a[0]["pages"], 628)
        self.assertEqual(a[0]["balance"], "14.40")
        self.assertEqual(a[1]["ranks"], [1, 3])
        self.assertEqual(a[1]["cost"], "300")
