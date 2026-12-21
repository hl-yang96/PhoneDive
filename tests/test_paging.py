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

    def test_bad_direction(self):
        with self.assertRaises(ValueError):
            drag(Mock(), (576, 1280), "L")

    def test_anchors(self):
        self.assertEqual(anchors("07:55 CA1251 500 MU6108"), {"CA1251", "MU6108"})
