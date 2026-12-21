import asyncio
import unittest
from unittest.mock import patch

from PIL import Image

from phonedive.gestures import play


class Device:
    def __init__(self):
        self.im = Image.new("RGB", (400, 800))
        self.moves = []
        self.got = asyncio.Event()

    def log(self, *a, **kw):
        pass

    async def swipe(self, k):
        self.moves.append(k)
        self.got.set()

    async def snap(self):
        pass


class GestureTest(unittest.IsolatedAsyncioTestCase):
    async def test_overlap(self):
        d = Device()

        async def response(*args, **kwargs):
            if d.moves:
                yield "F OK;"
                return
            yield "L"
            await asyncio.wait_for(d.got.wait(), 0.5)
            yield "UD;"

        with patch("phonedive.gestures.stream", response):
            self.assertEqual(await play(None, d, "fixture"), "F OK")
            self.assertEqual(d.moves, list("LUD"))

    async def test_no_execution_after_end(self):
        d = Device()

        async def response(*args, **kwargs):
            yield "F verified;UDLR"

        with patch("phonedive.gestures.stream", response):
            self.assertEqual(await play(None, d, "fixture"), "F verified")
            self.assertFalse(d.moves)

    async def test_transport_loss_after_swipe(self):
        import httpx

        d = Device()

        async def response(client, model, local, im, task, h, *args, **kw):
            if h:
                self.assertEqual(h[-1][0], "L")
                yield "F done;"
                return
            yield "L"
            raise httpx.ReadTimeout("offline")

        with patch("phonedive.gestures.stream", response):
            self.assertEqual(await play(None, d, "retry"), "F done")
            self.assertEqual(d.moves, ["L"])

    async def test_chinese_terminator_and_internal_punctuation(self):
        d = Device()

        async def response(*args, **kwargs):
            yield "F 分数940；"
            yield "最大方块128；"

        with patch("phonedive.gestures.stream", response):
            self.assertEqual(await play(None, d, "read"), "F 分数940；最大方块128")
            self.assertFalse(d.moves)
