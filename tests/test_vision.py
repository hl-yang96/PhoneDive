import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from phonedive.vision import Worker, inspect_screen


@unittest.skipUnless(os.name == "posix", "Vision worker uses Unix pipes")
class WorkerTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tool = Path(temp.name) / "vision-v2"
        self.tool.write_text("""#!/usr/bin/env python3
import json,sys,time
for path in sys.stdin:
    name=path.strip()
    if name=='hang':time.sleep(2)
    if name=='die':break
    print(json.dumps(dict(width=2,height=4,items=[name])),flush=True)
""")
        self.tool.chmod(0o700)
        self.worker = Worker()
        self.addCleanup(self.worker.close)

    def run_one(self, name):
        return self.worker.audit(str(self.tool), name, (2, 4))

    def test_concurrent_requests_stay_on_one_process(self):
        names = list(map(str, range(20)))
        with ThreadPoolExecutor(4) as pool:
            result = list(pool.map(self.run_one, names))
        self.assertEqual(result, [[n] for n in names])
        p = self.worker.proc
        self.assertEqual(self.run_one("last"), ["last"])
        self.assertIs(self.worker.proc, p)

    def test_reject_and_reset(self):
        for name, error in (
            ("hang", TimeoutError),
            ("die", OSError),
            ("a\nb", OSError),
        ):
            with self.assertRaises(error):
                self.worker.audit(
                    str(self.tool), name, (2, 4), timeout=0.15 if name == "hang" else 5
                )
            self.assertIsNone(self.worker.proc)
            self.assertEqual(self.run_one("next"), ["next"])
        with self.assertRaises(ValueError):
            self.worker.audit(str(self.tool), "wrong", (1, 4))
        self.assertIsNone(self.worker.proc)


class LocalBitmapTest(unittest.TestCase):
    def test_worker_transport_preserves_pixels_and_private_files_are_removed(self):
        for mode, metadata, fmt in (
            ("RGB", {}, "BMP"),
            ("RGBA", {}, "PNG"),
            ("RGB", {"icc_profile": b"profile"}, "PNG"),
        ):
            im = Image.effect_noise((77, 93), 80).convert(mode)
            im.info.update(metadata)
            im.putpixel((0, 0), (12, 34, 56))
            paths = []

            def audit(tool, path, size, paths=paths, fmt=fmt, im=im):
                paths.append(path)
                with Image.open(path) as saved:
                    self.assertEqual(saved.format, fmt)
                    self.assertEqual(saved.size, size)
                    self.assertEqual(saved.tobytes(), im.tobytes())
                return ["ok"]

            with (
                patch.dict(os.environ, PHONEDIVE_VISION_PIPE="1"),
                patch("phonedive.vision._worker.audit", side_effect=audit),
            ):
                self.assertEqual(inspect_screen(im, "vision-v2"), ["ok"])
            self.assertFalse(paths[0].exists())

    def test_failed_bitmap_uses_png_for_same_image(self):
        im = Image.new("RGB", (9, 11), "blue")

        def fallback(args, timeout):
            with Image.open(args[1]) as saved:
                self.assertEqual(saved.format, "PNG")
                self.assertEqual(saved.tobytes(), im.tobytes())
            return b'{"items":["recovered"]}'

        with (
            patch.dict(os.environ, PHONEDIVE_VISION_PIPE="1"),
            patch("phonedive.vision._worker.audit", side_effect=OSError),
            patch("phonedive.vision.subprocess.check_output", side_effect=fallback),
        ):
            self.assertEqual(inspect_screen(im, "vision-v2"), ["recovered"])
