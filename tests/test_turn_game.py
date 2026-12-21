import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

with patch.object(
    sys, "path", [str(Path(__file__).parents[1] / "bench/live"), *sys.path]
):
    from turn_game import comparable_game, same_balatro_edition, validate_game_action
    from turn_layout import fit, layout


class TestTurnGame(unittest.TestCase):
    def test_package_pair(self):
        paid = "com.playstack.balatro.android"
        trial = "com.playstack.balatroiap"
        for package in (paid, trial):
            self.assertTrue(same_balatro_edition(package, package))
        self.assertFalse(same_balatro_edition(paid, trial))
        for package in ("com.zjrx.gamestore", "com.unofficial.balatro", "", None):
            self.assertFalse(same_balatro_edition(package, package))

    def test_commands(self):
        for cmd in ["T 200 70", "W"]:
            validate_game_action(cmd)
        for cmd in [
            "N",
            "B",
            "I hello",
            "W;T 5 6",
            "C median 1 2",
            "T -1 100",
            "V 10 20 50 30",
        ]:
            with self.assertRaises(ValueError):
                validate_game_action(cmd)

    def test_no_stretch(self):
        for dims in [(1280, 576), (576, 1280), (1080, 1920), (1280, 720), (1600, 1200)]:
            (w, h), panes = layout(dims)
            self.assertEqual((w % 2, h % 2), (0, 0))
            for x, y, dx, dy in panes:
                self.assertLessEqual(x + dx, w)
                self.assertLessEqual(y + dy + 46, h)
                im = fit(Image.new("RGB", dims, "white"), (dx, dy)).convert("L")
                l, t, r, b = im.point(lambda x: 255 if x > 100 else 0).getbbox()
                self.assertAlmostEqual((r - l) / (b - t), dims[0] / dims[1], delta=0.01)

    def test_deal_and_completion(self):
        rows = [
            {
                "blind": n,
                "target": 100,
                "score": 120,
                "coins": 2,
                "hands_left": 1,
                "seconds": i + 1,
            }
            for i, n in enumerate(["small", "big", "boss"])
        ]
        a = {
            "version": "1",
            "deck": "a",
            "stake": "b",
            "seed": "c",
            "initial_hand": "observed",
            "fresh_run": True,
            "verified_deal": True,
            "duration": 8,
            "rounds": rows,
        }
        self.assertTrue(comparable_game(a, a))
        for change in [
            {"seed": ""},
            {"initial_hand": "other"},
            {"verified_deal": False},
            {"duration": 2},
            {"rounds": rows[:2]},
            {"rounds": [*rows[:2], dict(rows[-1], score=70)]},
            {"rounds": rows[::-1]},
        ]:
            self.assertFalse(comparable_game(a, dict(a, **change)))
