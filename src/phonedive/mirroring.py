"""macOS iPhone Mirroring transport. No Android server, signing or phone app required."""
import asyncio
import base64
import io
import json
import os
import select
import subprocess
import threading
import time

from PIL import Image

from .native_android import Android, Handoff
from .native_touch import Touch


class MirrorVideo:
    """Single-process, private pipes. Frames and commands always pin one window."""
    def __init__(self):
        self.error = self.frame = self.process = None
        self.serial = None
        self.staged = ""
        self.lock = threading.Lock()
        self.closed = threading.Event()

    def start(self):
        binary = os.environ.get("PHONEDIVE_MIRROR_HELPER")
        if not binary or not os.path.isfile(binary):
            raise ConnectionError("unavailable")
        self.process = subprocess.Popen([binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.DEVNULL, close_fds=True)
        self.serial = self._read()["id"]
        self.worker = threading.Thread(target=self._stream, daemon=True)
        self.worker.start()

    def _read(self):
        pipe = self.process.stdout
        if not select.select([pipe], [], [], 3)[0]:
            raise ConnectionError("timeout")
        data = pipe.readline(8_000_000)
        if not data:
            raise ConnectionError("missing")
        response = json.loads(data)
        if "error" in response:
            raise ConnectionError(response["error"])
        return response

    def request(self, op, **params):
        with self.lock:
            if self.closed.is_set() or self.error:
                raise ConnectionError("disconnected")
            try:
                msg = json.dumps(dict(op=op, id=self.serial, **params)) + "\n"
                self.process.stdin.write(msg.encode())
                self.process.stdin.flush()
                return self._read()
            except Exception as exc:
                self.error = exc
                raise

    def _stream(self):
        seq = 0
        try:
            while not self.closed.is_set():
                raw = self.request("frame")
                image = Image.open(io.BytesIO(base64.b64decode(raw["jpeg"]))).convert("RGB")
                seq += 1
                self.frame = seq, time.monotonic(), image
                self.closed.wait(.085)
        except Exception as exc:
            self.error = exc

    def latest(self):
        frame = self.frame
        if frame and not self.error and time.monotonic() - frame[1] < .8:
            return frame[0], frame[1], frame[2].copy()

    def clipboard(self, text):
        # Staging never touches the Mac or the iPhone clipboard.
        self.staged = text

    def edit_shortcut(self, cmd):
        text, self.staged = self.staged, ""
        if cmd != "paste" or not text:
            raise ValueError("invalid typing request")
        self.request("type", text=text)

    def close(self):
        self.closed.set()
        self.staged = ""
        if self.process:
            if hasattr(self, "worker"):
                self.worker.join(.4)
            self.process.stdin.close()
            try:
                self.process.wait(.75)
            except subprocess.TimeoutExpired:
                self.process.terminate()
                self.process.wait()
            self.process.stdout.close()


class MirrorTouch(Touch):
    def send(self, action, size, pos):
        if action and not self.pointer:
            return
        if self.video.error:
            self.pointer = None
            return
        self.video.request(("down", "up", "move")[action], size=size, pos=pos,
                           double=getattr(self, "_second", False))
        self.pointer = None if action == 1 else (size, pos)

    def key(self, code):
        if code == 4:
            # iOS has no global Back. Try the standard edge gesture.
            frame = self.video.latest()
            if frame:
                w, h = size = frame[2].size
                self.video.request("scroll", size=size, pos=(1, h//2), end=(w*2//3, h//2))
        elif code in (3, 187, 66, 84):
            self.video.request({3:"home", 187:"switcher", 66:"return", 84:"search"}[code])

    async def gesture(self, size, start, end=None, *, hold=0, double=False):
        if self.human or self.video.error:
            return False
        generation = self.generation
        if end:
            self.video.request("scroll", size=size, pos=start, end=end)
            return True
        if not await super().gesture(size, start, hold=hold):
            return False
        if double:
            await asyncio.sleep(.085)
            if self.human or generation != self.generation:
                return False
            self._second = True
            try:
                return await super().gesture(size, start)
            finally:
                self._second = False
        return True


class MirroredPhone(Android):
    platform = "iphone"

    def __init__(self, video, *, edge=None):
        super().__init__(None, video, edge=edge, touch=MirrorTouch(video), text_audit=False)

    def load(self):
        self.tool = self.read_rows
        self.apps = ""

    def window(self):
        return "" if self.v.error else f"ScreenContinuity/{self.v.serial}"

    def input_state(self, window):
        if not window or window != self.window():
            raise Handoff("请检查 iPhone 镜像连接。")
        # iOS can hide its software keyboard when a hardware keyboard is present.
        return False, None
