import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from phonedive.vision import Worker, VisionStartupResourceError, inspect_screen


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


@unittest.skipUnless(os.name == "posix", "Apple Vision executable fixtures require POSIX pipes and shebangs")
class CompatibilityWarmTest(unittest.TestCase):
    def test_only_explicit_native_compatibility_exit_restarts_once(self):
        for exit_code, recover in ((75, True), (1, False)):
            with self.subTest(exit_code=exit_code), tempfile.TemporaryDirectory() as tmp:
                tool = Path(tmp) / "vision-v2"
                tool.write_text("""#!/usr/bin/env python3
import json,sys
n=0
for path in sys.stdin:
    n+=1
    if sys.argv[1]=='--pipe' and n==2:sys.exit(EXIT_CODE)
    print(json.dumps(dict(width=576,height=1280,items=['visible'])),flush=True)
""".replace("EXIT_CODE", str(exit_code)))
                tool.chmod(0o700)
                worker = Worker()
                try:
                    if not recover:
                        with self.assertRaises(OSError):
                            worker.warm(str(tool))
                        self.assertFalse(worker.compatible)
                        continue
                    worker.warm(str(tool))
                    proc = worker.proc
                    self.assertEqual(proc.args[1], "--pipe-revision2")
                    self.assertEqual(worker.audit(str(tool), "actual", (576,1280)), ["visible"])
                    worker.warm(str(tool))
                    self.assertIs(worker.proc, proc)
                finally:
                    worker.close()

    def test_nil_error_rebuild_is_bounded_and_startup_only(self):
        for failures in (2, 3):
            with self.subTest(failures=failures), tempfile.TemporaryDirectory() as tmp:
                tool = Path(tmp) / "vision-v2"
                counter = Path(tmp) / "count"
                tool.write_text("""#!/usr/bin/env python3
import json,pathlib,sys
counter=pathlib.Path(COUNTER)
compat=sys.argv[1]=='--pipe-revision2'
if compat:
    n=int(counter.read_text())+1 if counter.exists() else 1
    counter.write_text(str(n))
k=0
for path in sys.stdin:
    k+=1
    if not compat and k==2:sys.exit(75)
    if compat and n<=FAILURES:sys.exit(76)
    if path.strip()=='runtime_nil':sys.exit(76)
    print(json.dumps(dict(width=576,height=1280,items=['visible'])),flush=True)
""".replace("COUNTER", repr(str(counter))).replace("FAILURES", str(failures)))
                tool.chmod(0o700)
                worker = Worker()
                try:
                    if failures == 3:
                        with self.assertRaises(VisionStartupResourceError):
                            worker.warm(str(tool))
                        self.assertEqual(counter.read_text(), "3")
                    else:
                        worker.warm(str(tool))
                        self.assertEqual(counter.read_text(), "3")
                        with self.assertRaises(VisionStartupResourceError):
                            worker.audit(str(tool), "runtime_nil", (576,1280))
                        self.assertIsNone(worker.proc)
                        self.assertEqual(counter.read_text(), "3")
                finally:
                    worker.close()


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
