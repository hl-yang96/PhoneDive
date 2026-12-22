"""A leased ADB connection for one fixed read-only foreground query."""

import os
import secrets
import select
import subprocess
import threading
import time


class FocusPipe:
    def __init__(self, serial):
        self._lock = threading.Lock()
        self._process = subprocess.Popen(
            ["adb", "-s", serial, "shell", "-T"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            bufsize=0,
        )

    def _close(self):
        p = self._process
        if p is not None:
            self._process = None
            with p:
                if p.poll() is None:
                    p.kill()

    def close(self):
        with self._lock:
            self._close()

    def read(self, timeout=3.0):
        # Every caller gets a fresh probe. A cancelled thread may still be
        # draining its own reply, so serialize the full write/read exchange.
        with self._lock:
            if self._process is None:
                raise RuntimeError("foreground pipe closed")
            try:
                return self._probe(timeout)
            except BaseException:
                self._close()
                raise

    def _probe(self, timeout):
        p = self._process
        marker = secrets.token_hex(16).encode()
        # Android's echo is built in. printf can spawn an extra process.
        command = b'dumpsys window displays; echo "' + marker + b' $?"\n'
        limit = time.monotonic() + timeout
        if p.stdin.write(command) != len(command):
            raise RuntimeError("incomplete foreground query")
        data = bytearray()
        fd = p.stdout.fileno()
        while len(data) <= 2_097_152:
            left = limit - time.monotonic()
            if left <= 0 or not select.select([fd], [], [], left)[0]:
                raise TimeoutError("foreground query timed out")
            block = os.read(fd, 65536)
            if not block:
                raise RuntimeError("foreground pipe interrupted")
            data.extend(block)
            if data.endswith(b"\n") and marker in data[-64:]:
                body, _, status = data.rpartition(b"\n" + marker)
                if status != b" 0\n":
                    raise RuntimeError("foreground query failed")
                return bytes(body)
        raise RuntimeError("foreground reply too large")
