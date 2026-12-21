import unittest

from phonedive.duplex import parse
from phonedive.wheel import drag_path, moved


def wheel(hour=12, minute=20):
    return [
        dict(
            text=str(n + offset * step),
            bounds=(x - 10, 400 + offset * 42, x + 10, 420 + offset * 42),
        )
        for x, n, step in [(300, hour, 1), (390, minute, 5)]
        for offset in range(-2, 3)
    ]


class WheelTest(unittest.TestCase):
    def test_only_expected_increment(self):
        self.assertTrue(moved(wheel(), wheel(14), 300, 494))
        self.assertTrue(moved(wheel(), wheel(12, 15), 390, 368))
        self.assertFalse(moved(wheel(), wheel(), 300, 494))
        self.assertFalse(moved(wheel(), wheel(13), 300, 494))
        self.assertFalse(moved(wheel(), wheel(14, 25), 300, 494))
        self.assertFalse(moved(wheel(), wheel(14), 300, 410))
        self.assertFalse(moved(wheel(), wheel(14), 100, 494))
        self.assertFalse(moved(wheel(), wheel(14)[:-1], 300, 494))
        self.assertFalse(moved(None, wheel(), 300, 494))

    def test_drag_only_on_recognized_wheel(self):
        self.assertEqual(parse("D 300 494"), ("D 300 494", ""))
        self.assertEqual(drag_path(wheel(), 300, 494, (500, 900)), (300, 494, 410))
        self.assertIsNone(drag_path(wheel(), 300, 410, (500, 900)))
        self.assertIsNone(drag_path(wheel(), 300, 494, (500, 501)))
        self.assertIsNone(drag_path(wheel()[:5], 300, 494, (500, 900)))
