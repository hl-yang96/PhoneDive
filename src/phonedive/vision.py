"""Local Vision audits. A worker owns one request through its entire reply."""

import atexit
import json
import os
import select
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from PIL import Image, ImageDraw

from .device import CACHE


def vision_tool():
    CACHE.mkdir(exist_ok=True, parents=True, mode=0o700)
    tool = CACHE / "vision-v2"
    if not tool.is_file():
        with tempfile.TemporaryDirectory(dir=CACHE) as directory:
            target = Path(directory) / tool.name
            subprocess.run(
                [
                    "swiftc",
                    str(Path(__file__).with_name("ocr-screen.swift")),
                    "-o",
                    str(target),
                ],
                check=True,
            )
            # macOS may spend tens of seconds compiling the recognition model
            # for a new executable. Keep that outside any device action TTL.
            probe = Path(directory) / "setup.png"
            sample = Image.new("RGB", (576, 1280), "white")
            ImageDraw.Draw(sample).text(
                (40, 64), "PhoneDive", fill="black", font_size=44
            )
            sample.save(probe)
            subprocess.run(
                [str(target), str(probe)],
                check=True,
                stdout=subprocess.DEVNULL,
                timeout=120,
            )
            target.replace(tool)
    return str(tool)


class Worker:
    def __init__(self):
        self.lock = threading.Lock()
        self.proc = None

    def _stop(self):
        proc, self.proc = self.proc, None
        if proc is not None:
            with proc:
                if proc.poll() is None:
                    proc.kill()

    def close(self):
        with self.lock:
            self._stop()

    def audit(self, tool, path, size, timeout=5):
        with self.lock:
            try:
                if (
                    self.proc is None
                    or self.proc.poll() is not None
                    or self.proc.args[0] != tool
                ):
                    self._stop()
                    self.proc = subprocess.Popen(
                        [tool, "--pipe"],
                        stdin=subprocess.PIPE,
                        stdout=subprocess.PIPE,
                        bufsize=0,
                    )
                payload = os.fsencode(path)
                if (
                    b"\n" in payload
                    or self.proc.stdin.write(payload + b"\n") != len(payload) + 1
                ):
                    raise OSError("invalid audit request")
                end = time.monotonic() + timeout
                buf = bytearray()
                out = self.proc.stdout
                while not buf.endswith(b"\n"):
                    if not select.select([out], [], [], max(0, end - time.monotonic()))[
                        0
                    ]:
                        raise TimeoutError("screen audit expired")
                    data = os.read(out.fileno(), 65536)
                    if not data or len(buf) + len(data) > 4_000_000:
                        raise OSError("incomplete or oversize audit")
                    buf.extend(data)
                reply = json.loads(buf)
                if (reply["width"], reply["height"]) != size or not isinstance(
                    reply["items"], list
                ):
                    raise ValueError("invalid audit response")
                return reply["items"]
            except BaseException:
                # Never let a late reply satisfy a later request.
                self._stop()
                raise


_worker = Worker()
atexit.register(_worker.close)


def inspect_screen(im, tool):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "screen.png"
        if (
            Path(tool).name == "vision-v2"
            and os.getenv("PHONEDIVE_VISION_PIPE", "1") == "1"
        ):
            try:
                # For local RGB video only. Avoid PNG encoding and inflate on
                # every observation. Keep alpha and embedded profiles intact.
                if im.mode == "RGB" and not any(
                    key in im.info for key in ("icc_profile", "transparency", "exif")
                ):
                    bitmap = path.with_suffix(".bmp")
                    im.save(bitmap)
                    return _worker.audit(str(tool), bitmap, im.size)
                im.save(path, compress_level=1)
                return _worker.audit(str(tool), path, im.size)
            except (KeyError, TypeError, ValueError, OSError):
                # Retry the same captured pixels with the original PNG path.
                pass
        im.save(path, compress_level=1)
        return json.loads(subprocess.check_output([tool, str(path)], timeout=5))[
            "items"
        ]
