import asyncio
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

from phonedive.agent import Android
from phonedive.duplex import Frame


class StageScanTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.f = Frame(1, 3.0, Image.new("RGB", (64, 128)), "app")
        video = SimpleNamespace(latest=lambda: (1, 3, self.f.image))
        self.d = Android(None, video, None, lambda *_: None)
        self.d.overlap_scan = True

    async def test_same_frame_once(self):
        with patch(
            "phonedive.agent.inspect_screen", side_effect=[["old"], ["new"]]
        ) as scan:
            self.d.stage_scan(self.f)
            self.d.stage_scan(self.f)
            same = replace(self.f, image=self.f.image.copy())
            self.assertEqual(await self.d.scan_frame(same, False), ["old"])
            self.assertEqual(await self.d.scan_frame(same, False), ["new"])
            self.assertEqual(scan.call_count, 2)

    async def test_opaque_id_is_not_enough(self):
        for changes in (
            {"window": "other"},
            {"seq": 4},
            {"stamp": 4},
            {"image": Image.new("RGB", (64, 128), "red")},
            {},
        ):
            with patch(
                "phonedive.agent.inspect_screen", side_effect=[["old"], ["new"]]
            ):
                self.d.stage_scan(self.f)
                await self.d.staged_scan[1]
                frame = replace(self.f, **changes)
                self.assertEqual(await self.d.scan_frame(frame, not changes), ["new"])

    async def test_error_retries_audit_and_fails_closed(self):
        with patch("phonedive.agent.inspect_screen", side_effect=OSError):
            self.d.stage_scan(self.f)
            with self.assertRaises(OSError):
                await self.d.scan_frame(self.f, False)
            await asyncio.sleep(0)
