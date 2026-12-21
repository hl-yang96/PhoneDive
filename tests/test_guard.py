import unittest

from PIL import Image, ImageDraw

from phonedive.guard import changed, compare


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.old = Image.new("RGB", (400, 800), "white")

    def patch(self, box, color="black"):
        frame = self.old.copy()
        ImageDraw.Draw(frame).rectangle(box, fill=color)
        return frame

    def test_identical(self):
        self.assertIsNone(compare(self.old, self.old.copy(), (200, 400)))
        self.assertFalse(changed(self.old, self.old.copy()))

    def test_global_navigation(self):
        frame = Image.new("RGB", self.old.size, "black")
        self.assertIsNotNone(compare(self.old, frame, (200, 400)))
        self.assertTrue(changed(self.old, frame))

    def test_local_button_change_is_meaningful(self):
        frame = self.patch((150, 350, 250, 380))
        self.assertTrue(changed(self.old, frame))
        self.assertIsNotNone(compare(self.old, frame))

    def test_small_target_change(self):
        frame = self.patch((198, 398, 202, 402))
        self.assertFalse(changed(self.old, frame))
        self.assertIsNotNone(compare(self.old, frame, (200, 400)))
        self.assertIsNone(compare(self.old, frame, (300, 600)))

    def test_small_unrelated_jitter(self):
        frame = self.patch((10, 10, 19, 19))
        self.assertFalse(changed(self.old, frame))
        self.assertIsNone(compare(self.old, frame, (200, 400)))

    def test_low_amplitude_noise(self):
        frame = Image.new("RGB", self.old.size, (245, 245, 245))
        self.assertFalse(changed(self.old, frame))
        self.assertIsNone(compare(self.old, frame, (200, 400)))

    def test_resolution_change(self):
        frame = Image.new("RGB", (800, 400), "white")
        self.assertTrue(changed(self.old, frame))
        self.assertIn("resolution", compare(self.old, frame))

    def test_out_of_bounds_target(self):
        for point in [(-1, 5), (400, 5), (5, 800), (float("nan"), 5)]:
            self.assertIsNotNone(compare(self.old, self.old, point))

    def test_target_at_edge(self):
        self.assertIsNotNone(compare(self.old, self.patch((0, 0, 4, 4)), (0, 0)))

    def test_tiny_frames(self):
        frame = Image.new("RGB", (1, 1), "white")
        self.assertFalse(changed(frame, frame))
        self.assertTrue(changed(frame, Image.new("RGB", (1, 1), "black")))


if __name__ == "__main__":
    unittest.main()
