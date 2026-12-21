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
