import asyncio
import base64
import io
import time
import unittest
from unittest.mock import AsyncMock

import httpx
from PIL import Image

from phonedive.duplex import Frame
from phonedive.ios import IOS, endpoint, frames, gesture


class Protocol(unittest.IsolatedAsyncioTestCase):
    def test_explicit_private_address(self):
        self.assertEqual(endpoint("127.0.0.1", 8100), "http://127.0.0.1:8100")
        self.assertEqual(endpoint("192.168.1.2", 8100, True), "http://192.168.1.2:8100")
        for host, port, lan in [
            ("192.168.1.2", 8100, False),
            ("8.8.8.8", 80, True),
            ("127.0.0.1", 0, True),
            ("example.com", 8100, True),
            ("169.254.169.254", 80, True),
        ]:
            with self.assertRaises(ValueError):
                endpoint(host, port, lan)

    def test_points_and_bounded_drag(self):
        def ops(cmd):
            return gesture(cmd, (540, 1172), (393, 852))["actions"][0]["actions"]

        tap = ops("T 270 586")
        self.assertEqual((tap[0]["x"], tap[0]["y"]), (196, 426))
        self.assertEqual(tap[-1]["type"], "pointerUp")
        self.assertGreater(ops("N")[0]["y"], ops("N")[2]["y"])
        self.assertEqual(ops("N")[0]["y"], ops("P")[2]["y"])
        self.assertGreaterEqual(ops("P")[-2]["duration"], 100)

    def test_rotation_edges_and_unsupported(self):
        for cmd in (
            "T 4 1",
            "T 550 111",
            "T 111 1171",
            "T 12 -1",
            "A 1",
            "B",
            "I test",
        ):
            with self.assertRaises(ValueError):
                gesture(cmd, (540, 1172), (393, 852))
        with self.assertRaises(ValueError):
            gesture("N", (540, 1172), (852, 393))

    async def test_boundary_fragmentation(self):
        class Body(httpx.AsyncByteStream):
            async def __aiter__(self):
                for part in (
                    b"--b\r\nContent-L",
                    b"ength: 3\r\n\r\nabc\r",
                    b"\n\r\n--b\r\nContent-Length: 1\r\n\r\nd",
                ):
                    yield part

        res = httpx.Response(
            200,
            request=httpx.Request("GET", "http://localhost/"),
            stream=Body(),
            headers={"Content-Type": "multipart/x-mixed-replace;boundary=b"},
        )
        it = frames(res)
        self.assertEqual(await anext(it), b"abc")
        self.assertEqual(await anext(it), b"d")
        with self.assertRaises(ConnectionError):
            await anext(it)


class Driver(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.driver = IOS(None, "unused", "org.example")
        self.driver.session = "test"
        self.driver.frame = Frame(
            1, time.monotonic(), Image.new("RGB", (200, 400), "white"), "org.example"
        )
        self.driver.reader = asyncio.get_running_loop().create_future()
        self.driver.request = AsyncMock(side_effect=self.response)
        self.app = "org.example"
        self.color = "white"
        self.touch = 0

    async def response(self, path, method="GET", body=None):
        if path == "/window/size":
            value = {"width": 100, "height": 200}
        elif path == "/screenshot":
            raw = io.BytesIO()
            Image.new("RGB", (200, 400), self.color).save(raw, "PNG")
            value = base64.b64encode(raw.getvalue()).decode()
        elif path == "/wda/activeAppInfo":
            value = {"bundleId": self.app}
        elif path == "/session/test/actions" and method == "POST":
            self.touch += 1
            value = None
        else:
            raise AssertionError(path)
        return {"value": value, "sessionId": "test"}

    async def test_replay(self):
        original = self.driver.frame
        self.assertTrue(await self.driver.act(original, "N"))
        self.assertFalse(await self.driver.act(original, "N"))
        self.assertEqual(self.touch, 1)

    async def test_stale_stream(self):
        self.color = "black"
        self.assertFalse(await self.driver.act(self.driver.frame, "T 40 100"))
        self.assertEqual(self.touch, 0)

    async def test_app_switch(self):
        self.app = "org.other"
        with self.assertRaisesRegex(RuntimeError, "foreground"):
            await self.driver.act(self.driver.frame, "N")
        self.assertEqual(self.touch, 0)

    async def test_existing_session_left_alone(self):
        self.driver.session = None
        self.driver.request = AsyncMock(
            return_value={
                "value": {"ready": True, "os": {"name": "iOS"}},
                "sessionId": "other",
            }
        )
        with self.assertRaisesRegex(RuntimeError, "already in use"):
            async with self.driver.connect(True):
                self.fail()
        self.driver.request.assert_awaited_once_with("/status")

    async def test_observer_cannot_inject(self):
        self.driver.session = None
        self.assertFalse(await self.driver.act(self.driver.frame, "N"))
        self.driver.request.assert_not_awaited()

    async def test_dead_stream(self):
        self.driver.reader.set_exception(ConnectionError("lost"))
        with self.assertRaises(ConnectionError):
            await self.driver.act(self.driver.frame, "N")
        self.assertEqual(self.touch, 0)
