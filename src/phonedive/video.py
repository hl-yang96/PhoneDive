"""Newest-frame-only scrcpy video receiver (PyAV and Pillow).

The caller must acquire the shared phone's device-session lease first.
Control socket is opt-in. No audio. Importing this module does not touch ADB.
"""

import collections
import pathlib
import secrets
import socket
import struct
import subprocess
import threading
import time


class Video:
    def __init__(
        self, serial, server, size=1080, fps=30, control=False, stay_awake=False
    ):
        if int(size) < 0 or int(fps) <= 0:
            raise ValueError("size must be nonnegative and fps must be positive")
        self.stay_awake = stay_awake
        self.server = pathlib.Path(server)
        self.serial, self.size, self.fps = serial, int(size), int(fps)
        self._lock = threading.Lock()
        self._ready = threading.Event()
        self._stop = threading.Event()
        self._latest = None
        self._recent = collections.deque(maxlen=3)
        self._seq = 0
        self._config_frame = 0
        self._error = None
        self._signal = threading.Condition(self._lock)
        self._process = self._socket = self._thread = None
        self._log_thread = None
        self._port = self._remote = None
        self._logs = collections.deque(maxlen=20)
        self._entered = False
        self.control = control
        self._control = None

    def _adb(self, *args):
        return subprocess.run(
            ["adb", "-s", self.serial, *args],
            check=True,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=15,
        )

    @property
    def error(self):
        """Background decoding error, if the stream has stopped unexpectedly."""
        with self._lock:
            return self._error

    def latest(self):
        """Return (sequence, monotonic decode time, RGB Pillow image), or None.

        The returned image is a copy and may safely be modified by the caller.
        No queue accumulates when the caller is slower than the video stream.
        """
        with self._lock:
            if self._latest is None:
                return None
            seq, stamp, image = self._latest
            return seq, stamp, image.copy()

    def recent(self):
        with self._lock:
            return list(self._recent)

    def wait(self, seq, timeout):
        with self._signal:
            return self._signal.wait_for(
                lambda: self._seq > seq or self._error is not None, timeout
            )

    def _drain_log(self):
        try:
            for line in self._process.stdout:
                self._logs.append(line.decode("utf-8", errors="replace").strip())
        except (OSError, ValueError):
            pass

    def __enter__(self):
        if self._entered:
            raise RuntimeError("Video instances are single-use")
        self._entered = True
        # Import before touching the device so missing dependencies fail cleanly.
        import av

        self._av = av
        server = self.server
        if not server.is_file():
            raise FileNotFoundError(str(server))
        scid = secrets.randbelow(0x7FFFFFFE) + 1
        self._remote = "/data/local/tmp/phonedive-%08x.jar" % scid
        try:
            self._adb("push", str(server), self._remote)
            result = self._adb("forward", "tcp:0", "localabstract:scrcpy_%08x" % scid)
            self._port = int(result.stdout.strip())
            args = [
                "adb",
                "-s",
                self.serial,
                "shell",
                "CLASSPATH=" + self._remote,
                "app_process",
                "/",
                "com.genymobile.scrcpy.Server",
                "5.0.1",
                "scid=%08x" % scid,
                "tunnel_forward=true",
                "power_on=false",
                "stay_awake=" + str(self.stay_awake).lower(),
                "audio=false",
                "control=" + str(self.control).lower(),
                "clipboard_autosync=false",
                "video_codec=h264",
                "max_size=%d" % self.size,
                "max_fps=%d" % self.fps,
                "send_device_meta=false",
                "send_dummy_byte=" + str(self.control).lower(),
                "send_stream_meta=false",
                "send_frame_meta=true",
                "cleanup=true",
                "log_level=warn",
            ]
            self._process = subprocess.Popen(
                args,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
            )
            self._log_thread = threading.Thread(target=self._drain_log, daemon=True)
            self._log_thread.start()
            deadline = time.monotonic() + 12
            while True:
                if self._process.poll() is not None:
                    raise RuntimeError("scrcpy server exited: " + "\n".join(self._logs))
                try:
                    self._socket = socket.create_connection(
                        ("127.0.0.1", self._port), 0.5
                    )
                    # ADB may accept TCP before the device socket exists,
                    # then immediately close it. Require real stream bytes.
                    self._socket.settimeout(0.5)
                    if not self._socket.recv(1, socket.MSG_PEEK):
                        raise ConnectionError("forwarded socket is not ready")
                    self._socket.settimeout(None)
                    break
                except OSError:
                    if self._socket is not None:
                        self._socket.close()
                        self._socket = None
                    if time.monotonic() >= deadline:
                        raise TimeoutError(
                            "scrcpy video socket did not become available"
                        )
                    time.sleep(0.05)
            if self.control:
                if self._socket.recv(1) != b"\x00":
                    raise RuntimeError("scrcpy handshake failed")
                self._control = socket.create_connection(("127.0.0.1", self._port), 2)
            self._thread = threading.Thread(
                target=self._decode, daemon=True, name="phonedive-video"
            )
            self._thread.start()
            if not self._ready.wait(max(0.1, deadline - time.monotonic())):
                raise TimeoutError("scrcpy did not deliver a decoded video frame")
            if self._latest is None:
                raise RuntimeError(
                    "scrcpy decode failed: %s; %s" % (self.error, "\n".join(self._logs))
                )
            return self
        except BaseException:
            self.close()
            raise

    def _decode(self):
        try:
            # Length-prefixed packets avoid retaining the last frame on idle screens.
            with self._socket.makefile("rb") as stream:
                codec = self._av.CodecContext.create("h264", "r")
                codec.thread_count = 1
                config = b""
                while not self._stop.is_set():
                    head = stream.read(12)
                    if len(head) != 12:
                        raise EOFError("stream stopped")
                    flags, length = struct.unpack(">QI", head)
                    if length == 0:
                        continue
                    if not 0 < length <= 16 * 1024 * 1024:
                        raise ValueError("bad packet length %d %x" % (length, flags))
                    data = stream.read(length)
                    if len(data) != length:
                        raise EOFError("partial packet")
                    if flags & (1 << 62):
                        config = data
                        continue
                    new_config = bool(config)
                    packet = self._av.Packet(config + data)
                    config = b""
                    for frame in codec.decode(packet):
                        image = frame.to_image().convert("RGB")
                        with self._lock:
                            self._seq += 1
                            if new_config:
                                self._config_frame = self._seq
                                new_config = False
                            self._latest = (self._seq, time.monotonic(), image)
                            self._recent.append(self._latest)
                        self._ready.set()
                        with self._signal:
                            self._signal.notify_all()
        except Exception as exc:
            if not self._stop.is_set():
                with self._lock:
                    self._error = exc
        finally:
            self._ready.set()

    def refresh(self, timeout=0.48):
        """Request scrcpy 5.0.1 RESET_VIDEO and require a new codec configuration.

        A regular packet may already be in flight. Do not use it as an ACK.
        Single controller only. A timeout requires an independent capture.
        """
        if self._control is None:
            return False
        with self._signal:
            start = self._seq
            self._control.sendall(bytes([17]))
            self._signal.wait_for(
                lambda: self._config_frame > start or self._error is not None,
                timeout,
            )
            if self._error:
                raise RuntimeError("video refresh failed") from self._error
            return self._config_frame > start

    def back(self):
        """One Android BACK down/up pair. Never retry an uncertain socket write."""
        if self._control is None:
            raise RuntimeError("control unavailable")
        self._control.sendall(
            b"".join(struct.pack(">BBIII", 0, action, 4, 0, 0) for action in (0, 1))
        )

    def edit_shortcut(self, key):
        """Android Ctrl+A or Ctrl+V only. Never retransmit a partial write."""
        if key not in ("select", "paste"):
            raise ValueError("unknown shortcut")
        if self._control is None:
            raise RuntimeError("control unavailable")
        code = 29 if key == "select" else 50
        ctrl = 0x1000 | 0x2000
        self._control.sendall(
            b"".join(
                struct.pack(">BBIII", 0, action, code, 0, ctrl) for action in (0, 1)
            )
        )

    def clipboard(self, text):
        if self._control is None:
            raise RuntimeError("control unavailable")
        data = text.encode()
        self._control.sendall(struct.pack(">BQBI", 9, 1, 0, len(data)) + data)
        with self._control.makefile("rb") as stream:
            ack = stream.read(9)
            if ack != struct.pack(">BQ", 1, 1):
                raise RuntimeError("clipboard not acknowledged")

    def close(self):
        if self._control is not None:
            self._control.close()
        """Stop decoding, terminate this server and remove only its forwarding."""
        self._stop.set()
        if self._socket is not None:
            try:
                self._socket.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self._socket.close()
        if self._process is not None:
            if self._process.poll() is None:
                self._process.terminate()
                try:
                    self._process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    self._process.kill()
                    self._process.wait(timeout=3)
        if self._thread is not None:
            self._thread.join(timeout=3)
        if self._log_thread is not None:
            self._log_thread.join(timeout=3)
        if self._process is not None and self._process.stdout is not None:
            self._process.stdout.close()
        if self._port is not None:
            try:
                self._adb("forward", "--remove", "tcp:%d" % self._port)
            except (subprocess.SubprocessError, OSError):
                pass
            self._port = None
        if self._remote is not None:
            try:
                self._adb("shell", "rm", "-f", self._remote)
            except (subprocess.SubprocessError, OSError):
                pass
            self._remote = None

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()
