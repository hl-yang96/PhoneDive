import unittest
from unittest.mock import patch

from PIL import Image

from phonedive.scan import regions, sheet


class ScanTests(unittest.TestCase):
    @patch("phonedive.scan.subprocess.check_output")
    def test_original_pixels_and_margins(self, run):
        run.return_value = b'{"items":[{"text":"ANGLE v WRONG","bounds":[22,210,130,250]},{"text":"Cronet","bounds":[20,10,120,30]}]}'
        image = Image.new("RGB", (360, 720), "white")
        image.putpixel((25, 215), (13, 56, 100))
        crops = regions(image, "fixture", ["ANGLE", "Cronet"])
        self.assertEqual(list(crops), ["ANGLE"])
        self.assertEqual(crops["ANGLE"].getpixel((11, 10)), (13, 56, 100))
        self.assertEqual(sheet(crops, ["ANGLE"]).getpixel((19, 14)), (13, 56, 100))
