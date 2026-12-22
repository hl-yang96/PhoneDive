import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from phonedive.device import Phone
from phonedive.focus_pipe import FocusPipe

# Exercise real pipes, including split replies, without an attached phone.
RESPONDER = r"""
import re, sys
for i, command in enumerate(sys.stdin.buffer):
    marker = re.search(rb"[a-f0-9]{32}", command)[0]
    print("mCurrentFocus=Window{%d u0 app/Activity}" % i, flush=True)
    if sys.argv[1] == "eof":
        break
    if sys.argv[1] == "hang":
        continue
    print(marker.decode(), sys.argv[1], flush=True)
"""


@unittest.skipUnless(os.name == "posix", "POSIX transport")
class Transport(unittest.TestCase):
    def responder(self, mode):
        proc = subprocess.Popen(
            [sys.executable, "-c", RESPONDER, mode],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            bufsize=0,
        )
        self.addCleanup(proc.__exit__, None, None, None)
        if not proc.poll():
            self.addCleanup(proc.kill)
        return patch("phonedive.focus_pipe.subprocess.Popen", return_value=proc)

    def test_transport_does_not_cache_or_mutate_sibling_window(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("phonedive.device.CACHE", Path(tmp)),
            patch.dict(os.environ, PHONEDIVE_AUDIT_PIPE="1"),
            self.responder("0"),
        ):
            phone = Phone("mock", "app")
            with phone.lease():
                phone.check()
                sibling = phone.probe()
                sibling.check()
                self.assertNotEqual(sibling.window, phone.window)
                with self.assertRaisesRegex(RuntimeError, "replaced"):
                    phone.check()
            with self.assertRaisesRegex(RuntimeError, "closed"):
                sibling.check()
            self.assertIsNone(phone._focus_pipe)

    def test_invalid_reply_closes_pipe(self):
        for mode, error in [
            ("eof", RuntimeError),
            ("hang", TimeoutError),
            ("1", RuntimeError),
        ]:
            with self.subTest(mode=mode), self.responder(mode):
                pipe = FocusPipe("mock")
                with self.assertRaises(error):
                    pipe.read(timeout=0.3)
                with self.assertRaisesRegex(RuntimeError, "closed"):
                    pipe.read()
                pipe.close()
