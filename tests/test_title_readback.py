import asyncio
import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image

from phonedive.speech_run import Request
from phonedive.title_readback import TitleReadback, clipped, complete_titles

P = "城市艺术中心（北"
FULL = P + "馆）"
ROWS = [{"text": P + "…", "bounds": (10, 100, 210, 122)}]
SIZE = (300, 600)
TARGET = ((P, (10, 100, 210, 122)),)


def xml(title=FULL, **changes):
    attrs = {
        "package": "a.test",
        "class": "android.widget.TextView",
        "password": "false",
        "text": title,
        "bounds": "[20,200][430,244]",
        **changes,
    }
    node = " ".join(f'{k}="{v}"' for k, v in attrs.items())
    return (
        '<?xml version="1.0"?><hierarchy rotation="0"><node '
        + node
        + "/></hierarchy>dumped"
    ).encode()


class ReadbackTest(unittest.IsolatedAsyncioTestCase):
    def test_strict_targets(self):
        self.assertEqual(clipped(ROWS, SIZE), TARGET)
        for rows in (
            ROWS * 2,
            ROWS + [{"text": "确定", "bounds": (10, 480, 280, 540)}],
            [dict(ROWS[0], text="城市艺术中心北馆")],
            [dict(ROWS[0], text="城市艺术中心地址...")],
        ):
            self.assertEqual(clipped(rows, SIZE), ())

    def test_same_geometry_and_app_only(self):
        def check(raw):
            return complete_titles(raw, "a.test", (600, 1200), SIZE, TARGET)

        self.assertEqual(check(xml()), ((P, FULL),))
        for raw in (
            xml(password="true"),
            xml(package="b.test"),
            xml(**{"visible-to-user": "false"}),
            xml(**{"class": "android.widget.EditText"}),
            xml(P + "验证"),
            xml(P + "123456"),
            xml(bounds="[20,300][430,344]"),
            xml().replace(b'rotation="0"', b'rotation="1"'),
            xml().replace(b"<node", b"<broken><node"),
            b"<?xml <!ENTITY",
            b"",
        ):
            self.assertFalse(check(raw))

    async def test_observation_must_match_without_waiting(self):
        phone = SimpleNamespace(package="a.test", display=(600, 1200), serial="device")
        for epoch, window, shift, ok in [
            (1, "list", 1, True),
            (1, "dialog", 0, False),
            (2, "list", 0, False),
            (1, "list", 20, False),
        ]:
            frame = SimpleNamespace(image=Image.new("RGB", SIZE), window="list")
            r = TitleReadback(Mock())
            with patch("phonedive.title_readback.dump", return_value=xml()) as worker:
                self.assertFalse(r.observe(phone, frame, ROWS, 1, False))
                frame.image.info["phonedive_hidden"] = True
                self.assertFalse(r.observe(phone, frame, ROWS, 1, True))
                frame.image.info.clear()
                self.assertIsNone(r.job)
                self.assertFalse(r.observe(phone, frame, ROWS, 1, True))
                self.assertFalse(r.observe(phone, frame, ROWS, 1, True))
                await asyncio.sleep(0)
                frame.window = window
                updated = [dict(ROWS[0], bounds=(10, 100 + shift, 210, 122 + shift))]
                pairs = r.observe(phone, frame, updated, epoch, False)
                self.assertEqual(bool(pairs), ok)
                worker.assert_awaited_once()
                await r.close()

    async def test_cancel_inflight_and_cap(self):
        r = TitleReadback(Mock())
        phone = SimpleNamespace(package="a.test", display=(600, 1200), serial="device")
        frame = SimpleNamespace(image=Image.new("RGB", SIZE), window="list")
        with patch("phonedive.title_readback.dump", return_value=xml()):
            for epoch in range(8):
                r.observe(phone, frame, ROWS, epoch, True)
                await asyncio.sleep(0)
            self.assertEqual(r.reads, 3)

        async def blocked(serial):
            await asyncio.Event().wait()

        with patch("phonedive.title_readback.dump", side_effect=blocked):
            r = TitleReadback(Mock())
            r.observe(phone, frame, ROWS, 1, True)
            await asyncio.sleep(0)
            job = r.job
            r.observe(phone, frame, ROWS, 2, True)
            await r.close()
            self.assertTrue(job.cancelled())

    def test_read_only_opt_in(self):
        for flag, cart, expected in [("0", 0, False), ("1", 0, True), ("1", 7, False)]:
            with patch.dict(os.environ, PHONEDIVE_VOICE_TITLES=flag):
                self.assertEqual(
                    bool(Request(SimpleNamespace(cart=cart), Mock()).readback), expected
                )
