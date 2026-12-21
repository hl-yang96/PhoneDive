import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw

from phonedive.duplex import Frame

with patch.object(
    sys, "path", [str(Path(__file__).parents[1] / "bench/live"), *sys.path]
):
    from edge_motion import header_only


class MotionTest(unittest.TestCase):
    def test_isolated_header(self):
        im = Image.new("RGB", (576, 1280), "white")
        old = Frame(1, 1, im, "window")
        new = Frame(2, 2, im.copy(), "window")
        draw = ImageDraw.Draw(new.image)
        draw.rectangle((0, 70, 575, 245), fill="black")
        self.assertTrue(header_only(old, new, "T 280 465"))
        for cmd in ["B", "I abc", "T 260 173", "N", "A 1"]:
            self.assertFalse(header_only(old, new, cmd))
        self.assertFalse(header_only(old, Frame(3, 3, new.image, "other"), "T 280 465"))
        draw.rectangle((270, 462, 280, 472), fill="black")
        self.assertFalse(header_only(old, new, "T 280 465"))
        draw.rectangle((10, 841, 566, 900), fill="black")
        self.assertFalse(header_only(old, new, "T 280 550"))

    def test_recommendations_do_not_identify_a_post(self):
        from phonedive.duplex import discussion_footer

        def rows(text):
            return [dict(text=text, bounds=(0, 1160, 111, 1190))]

        self.assertEqual(
            discussion_footer(rows("首页 消息 社区 行程 我的"), 1280), set()
        )
        self.assertEqual(discussion_footer(rows("… 说点什么…"), 1280), {"说点什么"})
        self.assertFalse(discussion_footer(rows("说点什么"), 1600))

    def test_remote_cards_only_defer_invalidation(self):
        from phonedive.agent import fixed_tab
        from phonedive.duplex import changed, interrupt

        im = Image.new("RGB", (576, 1280), "white")
        draw = ImageDraw.Draw(im)
        draw.rectangle((10, 65, 170, 225), fill="red")
        draw.rectangle((110, 1160, 450, 1210), fill="black")
        old = Frame(1, 1, im, "window")
        new = Frame(2, 2, im.copy(), "window")
        draw = ImageDraw.Draw(new.image)
        draw.rectangle((0, 620, 575, 845), fill="black")
        self.assertFalse(interrupt(old, new))
        self.assertTrue(changed(old, new, "T 75 176"))
        self.assertTrue(fixed_tab(old, new, "T 75 176"))
        for cmd in ("N", "B", "T 65 718", "I query"):
            self.assertFalse(fixed_tab(old, new, cmd))
        draw.rectangle((68, 171, 80, 180), fill="blue")
        self.assertFalse(fixed_tab(old, new, "T 75 176"))
        self.assertFalse(fixed_tab(old, Frame(3, 3, im, "other"), "T 75 176"))
