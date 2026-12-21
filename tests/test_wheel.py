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


def dates(day, hour=12):
    rows = wheel(hour)
    for offset in range(-2, 3):
        y = 410 + offset * 42
        half = 10 if offset else 12
        weekday = "一二三四五六日"[(day + offset) % 7]
        rows.append(
            dict(
                text=f"12月{21 + day + offset}日 周{weekday}",
                bounds=(80, y - half, 200, y + half),
            )
        )
    return rows


class DateTest(unittest.TestCase):
    def test_two_step_date_and_rollover(self):
        self.assertEqual(drag_path(dates(2), 145, 494, (500, 900)), (140, 494, 410))
        self.assertTrue(moved(dates(2), dates(4), 145, 494))
        self.assertTrue(moved(dates(6), dates(7), 145, 452))
        self.assertFalse(moved(dates(6), dates(7, 13), 145, 452))
        self.assertFalse(moved(dates(6), dates(7), 145, 494))
        self.assertFalse(moved(dates(3), dates(3), 145, 494))

    def test_refuse_ambiguous_or_incomplete_dates(self):
        rows = dates(2)
        self.assertIsNone(drag_path(rows[10:], 145, 494, (500, 900)))
        self.assertIsNone(drag_path(rows, 145, 410, (500, 900)))
        rows[-1]["text"] = "12月25日周四"
        self.assertIsNone(drag_path(rows, 145, 494, (500, 900)))
        rows = dates(2)
        rows[-2]["bounds"] = (80, 440, 200, 464)
        self.assertIsNone(drag_path(rows, 145, 494, (500, 900)))

    def test_tied_calendar_only_with_two_independent_time_columns(self):
        rows = dates(2)
        rows[-2]["bounds"] = (80, 440, 200, 464)
        rows[2]["bounds"] = (290, 396, 310, 424)
        self.assertIsNone(drag_path(rows, 145, 494, (500, 900)))
        rows[7]["bounds"] = (380, 396, 400, 424)
        self.assertEqual(drag_path(rows, 145, 494, (500, 900)), (140, 494, 410))
        rows[8]["bounds"] = (380, 438, 400, 466)
        self.assertIsNone(drag_path(rows, 145, 494, (500, 900)))


class CompactHourTest(unittest.TestCase):
    def test_three_hours_require_paired_minutes_and_label(self):
        def control(n):
            return [
                dict(text=name, bounds=(x - 14, y - 12, x + 14, y + 12))
                for x, y, name in [
                    (140, 887, "开始时间"),
                    (120, 950, str(n - 1)),
                    (120, 1004, str(n)),
                    (120, 1058, str(n + 1)),
                    (221, 1004, "00"),
                    (221, 1058, "30"),
                ]
            ]

        a = control(19)
        self.assertTrue(moved(a, control(18), 120, 950))
        self.assertFalse(moved(a, control(17), 120, 950))
        self.assertFalse(moved(a, control(19), 120, 950))
        self.assertEqual(drag_path(a, 120, 950, (576, 1280)), (120, 950, 1004))
        for rows in (a[1:], a[:-1], a[:2] + a[3:]):
            self.assertIsNone(drag_path(rows, 120, 950, (576, 1280)))
