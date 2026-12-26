"""Local Vision audits. A worker owns one request through its entire reply."""

import atexit
import hashlib
import json
import os
import select
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from PIL import Image, ImageDraw

from .device import CACHE


def vision_tool():
    source = Path(__file__).with_name("ocr-screen.swift")
    fingerprint = hashlib.sha256(source.read_bytes()).hexdigest()[:20]
    directory = CACHE / "vision" / fingerprint
    directory.mkdir(exist_ok=True, parents=True, mode=0o700)
    # Keep the basename: inspect_screen uses it to select the persistent pipe.
    tool = directory / "vision-v2"
    if not tool.is_file():
        with tempfile.TemporaryDirectory(dir=directory) as temporary:
            target = Path(temporary) / tool.name
            subprocess.run(["swiftc", str(source), "-o", str(target)], check=True)
            target.replace(tool)
    # Both the default revision and any compatibility fallback must be warm
    # before a caller captures an actionable frame and starts its freshness TTL.
    _worker.warm(str(tool))
    return str(tool)


class VisionCompatibilityRestart(OSError):
    """The native default backend requires a fresh compatibility worker."""


class VisionStartupResourceError(OSError):
    """An opaque native nilError; only startup warmup may rebuild."""


class Worker:
    def __init__(self):
        self.lock = threading.RLock()
        self.ready = False
        self.compatible = False
        self.tool = None
        self.proc = None

    def _stop(self):
        self.ready = False
        proc, self.proc = self.proc, None
        if proc is not None:
            with proc:
                if proc.poll() is None:
                    proc.kill()

    def close(self):
        with self.lock:
            self._stop()

    def warm(self, tool):
        with self.lock:
            if (self.ready and self.proc is not None and self.proc.poll() is None
                    and self.proc.args[0] == tool):
                return
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "warm.png"
                sample = Image.new("RGB", (576, 1280), "white")
                ImageDraw.Draw(sample).text((40, 64), "PhoneDive", fill="black", font_size=44)
                sample.save(path)
                print("Vision startup: warmup budget=240s; nilError rebuild limit=2", file=sys.stderr)
                deadline = time.monotonic() + 240
                resource_restarts = 0
                while True:
                    try:
                        for _ in range(2):
                            remaining = deadline - time.monotonic()
                            if remaining <= 0:
                                raise TimeoutError("Vision startup warmup exceeded 240 seconds")
                            self.audit(tool, path, sample.size, timeout=min(120, remaining))
                        break
                    except VisionCompatibilityRestart:
                        if self.compatible:
                            raise
                        self.compatible = True
                    except VisionStartupResourceError:
                        if not self.compatible or resource_restarts >= 2:
                            raise
                        resource_restarts += 1
                        print(f"Vision startup: rebuild revision-2 worker after nilError "
                              f"({resource_restarts}/2)", file=sys.stderr)
                        # No phone action or model request exists during warmup.
                        time.sleep(min(0.2, max(0, deadline - time.monotonic())))
            self.ready = True

    def audit(self, tool, path, size, timeout=5):
        with self.lock:
            try:
                if (
                    self.proc is None
                    or self.proc.poll() is not None
                    or self.proc.args[0] != tool
                ):
                    self._stop()
                    if self.tool != tool:
                        self.compatible = False
                        self.tool = tool
                    self.proc = subprocess.Popen(
                        [tool, "--pipe-revision2" if self.compatible else "--pipe"],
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
                    if not data:
                        code = self.proc.wait(timeout=1)
                        if code == 75:
                            raise VisionCompatibilityRestart("e5rt backend requires revision 2 restart")
                        if code == 76:
                            raise VisionStartupResourceError("native revision-2 worker reported nilError")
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
