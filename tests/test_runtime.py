import contextlib
import io
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

from phonedive.demo import Fixture, demo
from phonedive.device import Phone, select, verify
from phonedive.model import chunks, parse
from phonedive.runtime import Loop, Trace, drift, grid, precondition


class Tests(unittest.TestCase):
    def setUp(self):
        c = contextlib.redirect_stdout(io.StringIO())
        c.__enter__()
        self.addCleanup(c.__exit__, None, None, None)

    def test_demo(self):
        self.assertEqual(demo(Trace(), False), "Details visible")

    def test_stale(self):
        trace = Trace()
        demo(trace, True)
        self.assertEqual([r["event"] for r in trace.rows].count("discard"), 1)

    def test_dry(self):
        f = Fixture()
        self.assertEqual(Loop(f, f, f, Trace()).run("task", 2), "Preview only: D")
        self.assertFalse(f.actions)

    def test_limit(self):
        f = Fixture()
        with self.assertRaises(RuntimeError):
            Loop(f, f, f, Trace(), True).run("task", 1)
        self.assertEqual(f.actions, ["D"])

    def test_small_update(self):
        im = Image.new("RGB", (486, 1080), "white")
        old = grid(im)
        ImageDraw.Draw(im).rectangle((100, 250, 106, 255), fill="black")
        self.assertIsNotNone(drift(old, grid(im)))

    def test_refresh_requires_new_config(self):
        from unittest.mock import Mock

        from phonedive.video import Video

        v = Video("fake", "fake", control=True)
        v._control = Mock()
        v._seq = v._config_frame = 7
        v._control.sendall.side_effect = lambda data: setattr(v, "_seq", 8)
        self.assertFalse(v.refresh(0))
        v._control.sendall.assert_called_once_with(bytes([17]))
        v._control.sendall.side_effect = lambda data: setattr(v, "_config_frame", 9)
        self.assertTrue(v.refresh(0))
        v._error = EOFError()
        with self.assertRaises(RuntimeError):
            v.refresh(0)

    def test_lease_selection(self):
        with patch("subprocess.check_output", return_value="a device\nb device\n"):
            with self.assertRaises(RuntimeError):
                select(None)
            self.assertEqual(select("b"), "b")

    def test_no_tap(self):
        p = Phone("fake", "org.test")
        p.display = (360, 720)
        with self.assertRaises(RuntimeError):
            p.send("T", (100, 120), p.display)

    def test_overlay(self):
        p = Phone("fake", "org.test")
        with patch.object(
            p,
            "adb",
            side_effect=[
                b"mCurrentFocus=Window{1 u0 org.test/.Main}",
                b"mCurrentFocus=Window{2 u0 org.test/.Main}",
            ],
        ):
            p.check()
            with self.assertRaises(RuntimeError):
                p.check()

    def test_checksum(self):
        with self.assertRaises(RuntimeError):
            verify(b"bad")

    def test_stream(self):
        a = 'data: {"type":"response.output_text.delta","sequence_number":3,"delta":"T 12"}'
        b = 'data: {"type":"response.output_text.delta","sequence_number":4,"delta":" 150;"}'
        self.assertEqual(list(chunks([a, a, b])), ["T 12", "T 12 150;"])
        for msg in [b.replace(":4", ":6"), b.replace(":4", ":3")]:
            with self.assertRaises(RuntimeError):
                list(chunks([a, msg]))

    def test_no_shell(self):
        for cmd in (
            "D;U;",
            "T 100 1;",
            "T 10 4000;",
            "T 200 300",
            "F x\x1b;",
            "shell;",
        ):
            with self.assertRaises(ValueError):
                parse(cmd, 360, 720)

    def test_expired(self):
        im = Image.new("RGB", (360, 720))
        with patch("phonedive.runtime.clock", return_value=12):
            self.assertEqual(precondition((0, 1, im), (1, 12, im), None), "expired")

    def test_cloud_mock_no_key(self):
        import os

        import httpx

        from phonedive.model import Planner

        with patch.dict(os.environ, OPENAI_API_KEY="unit-test"):
            p = Planner("fixture")
        p.client.close()

        def stream(request):
            self.assertIn(b'"store":false', request.content)
            return httpx.Response(
                200,
                text='data: {"type":"response.output_text.delta","sequence_number":5,"delta":"T 20"}\n\ndata: {"type":"response.output_text.delta","sequence_number":6,"delta":" 140;"}\n\n',
            )

        with httpx.Client(transport=httpx.MockTransport(stream)) as client:
            p.client = client
            self.assertEqual(p.decide(Fixture().png(), "find", [])[0], ("T", (20, 140)))
