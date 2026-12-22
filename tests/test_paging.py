import struct
import unittest
from unittest.mock import Mock, patch

from phonedive.paging import anchors, drag


class Paging(unittest.TestCase):
    @patch("phonedive.paging.time.sleep")
    def test_bounded(self, _):
        for op, sign in [("N", -1), ("P", 1)]:
            sock = Mock()
            drag(sock, (576, 1280), op)
            msgs = [
                struct.unpack(">BBqiiHHHii", c.args[0])
                for c in sock.sendall.call_args_list
            ]
            self.assertEqual([msgs[0][1], msgs[-1][1]], [0, 1])
            ys = [m[4] for m in msgs]
            self.assertTrue(0 < sign * (ys[-1] - ys[0]) < 1280 * 0.5)
            self.assertEqual(len(set(ys[-5:])), 1)

    @patch("phonedive.paging.time.sleep")
    def test_paced_mode_marks_endpoint_before_full_brake(self, sleep):
        for op in ("N", "P"):
            sock = Mock()
            marks = []
            drag(
                sock,
                (576, 1280),
                op,
                fraction=0.68,
                brisk=True,
                paced=True,
                brake=lambda marks=marks, sock=sock: marks.append(
                    sock.sendall.call_count
                ),
            )
            self.assertEqual(marks, [sock.sendall.call_count - 5])
            self.assertEqual(
                [call.args[0] for call in sleep.call_args_list[-4:]], [0.024] * 4
            )
            end = [
                struct.unpack(">BBqiiHHHii", c.args[0])
                for c in sock.sendall.call_args_list[-6:]
            ]
            self.assertEqual([packet[1] for packet in end], [2] * 5 + [1])
            self.assertEqual(len({packet[4] for packet in end}), 1)
            self.assertEqual(
                end[0][4],
                round(
                    1280
                    * ((0.745 - 0.505 * 0.68) if op == "N" else (0.24 + 0.505 * 0.68))
                ),
            )

    @patch("phonedive.paging.time.sleep")
    def test_slow_finish_advances_by_single_pixels_without_moving_the_endpoint(
        self, sleep
    ):
        for op, direction in (("N", -1), ("P", 1)):
            sock = Mock()
            drag(sock, (576, 1280), op, fraction=0.68, brisk=True, slow_finish=True)
            packets = [
                struct.unpack(">BBqiiHHHii", c.args[0])
                for c in sock.sendall.call_args_list
            ]
            self.assertEqual([row[1] for row in packets], [0] + [2] * 17 + [1])
            ys = [packet[4] for packet in packets]
            self.assertEqual(
                [b - a for a, b in zip(ys[-9:], ys[-8:])], [direction] * 5 + [0] * 3
            )
            end = (0.745 if op == "N" else 0.24) + direction * 0.505 * 0.68
            self.assertEqual(ys[-1], round(end * 1280))
            self.assertEqual(
                [c.args[0] for c in sleep.call_args_list[-7:]],
                [0.019] * 5 + [0.024] * 2,
            )

    def test_bad_direction(self):
        with self.assertRaises(ValueError):
            drag(Mock(), (576, 1280), "L")

    def test_anchors(self):
        self.assertEqual(anchors("07:55 CA1251 500 MU6108"), {"CA1251", "MU6108"})

    @patch("phonedive.paging.time.sleep")
    def test_shorter_drag_preserves_endpoint_and_brake(self, sleep):
        for op in ("N", "P"):

            def positions(brisk, op=op):
                sock = Mock()
                sleep.reset_mock()
                drag(sock, (576, 1280), op, fraction=0.68, brisk=brisk)
                self.assertEqual(
                    [s.args for s in sleep.call_args_list[-4:]], [(0.024,)] * 4
                )
                return [
                    struct.unpack(">BBqiiHHHii", c.args[0])[4]
                    for c in sock.sendall.call_args_list
                ]

            a, b = positions(True), positions(False)
            self.assertEqual(a[0], b[0])
            self.assertEqual(a[-5:], b[-5:])
            self.assertLess(len(a), len(b))

    def test_shortcut_is_one_write_and_cannot_submit(self):
        from phonedive.video import Video

        v = Video("test", "server")
        v._control = Mock()
        with self.assertRaises(ValueError):
            v.edit_shortcut("enter")
        v._control.sendall.assert_not_called()
        for op, code in [("select", 29), ("paste", 50)]:
            v.edit_shortcut(op)
            self.assertEqual(
                list(
                    struct.iter_unpack(">BBIII", v._control.sendall.call_args.args[0])
                ),
                [(0, action, code, 0, 0x3000) for action in (0, 1)],
            )
        self.assertEqual(v._control.sendall.call_count, 2)
