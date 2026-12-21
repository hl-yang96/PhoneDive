import struct
import time
import unittest
from collections import deque
from unittest.mock import Mock

from PIL import Image

from phonedive.duplex import Frame, retain_source, run, visual_transition
from phonedive.readiness import dim_overlay
from phonedive.video import Video


class Stack:
    def __init__(self):
        self.level = 0
        self.start = time.monotonic() - 1
        self.sent = []
        self.same = False
        self.readable = True
        self.images = [
            Image.new("RGB", (240, 480), c) for c in ("black", "white", "gray")
        ]

    def latest(self):
        return Frame(
            len(self.sent),
            self.start + len(self.sent) * 0.01,
            self.images[self.level],
            "root" if self.same else str(self.level),
        )

    async def observe(self, base):
        return self.latest()

    async def valid(self, frame, cmd):
        return True

    async def act(self, f, cmd):
        self.sent.append(cmd)
        self.level += -1 if cmd == "B" else 1
        return True

    async def settle(self):
        pass

    async def confirm_sheet(self, f):
        return self.readable


class TestHandoff(unittest.IsolatedAsyncioTestCase):
    async def execute(
        self, commands, verdicts=("FINAL answer",), enabled=True, collect=False
    ):
        self.called = []
        it = iter(commands)
        reviews = iter(verdicts)

        async def plan(*args):
            yield next(it)

        async def review(history, draft, images):
            self.called.append(images)
            return next(reviews)

        return await run(
            self.dev,
            plan,
            "duplex",
            10,
            lambda *a, **k: None,
            reviewer=review,
            resume=True,
            handoff=enabled,
            collect=collect,
        )

    def setUp(self):
        self.dev = Stack()

    def test_sheet_requires_broad_change_below_the_video(self):
        from dataclasses import replace

        frame = self.dev.latest()
        self.assertFalse(visual_transition(frame, frame))
        banner = frame.image.copy()
        banner.paste("white", (0, 0, 240, 175))
        self.assertFalse(visual_transition(frame, replace(frame, image=banner)))
        self.assertTrue(
            visual_transition(frame, replace(frame, image=self.dev.images[1]))
        )

    async def test_sheet_then_verified_return(self):
        self.assertEqual(
            await self.execute(
                ["T 90 110;", "Q 80 90|first;", "Z 80 200|last;"], collect=True
            ),
            "F answer",
        )
        self.assertEqual(self.dev.sent, ["T 90 110", "T 80 90", "B", "B", "T 80 200"])
        self.assertIn(self.dev.images[2], self.called[0])

    async def test_disabled(self):
        for cmd in ["Q 80 100|a;", "Z 90 100;"]:
            with self.assertRaises(ValueError):
                await self.execute([cmd], enabled=False)
        self.assertFalse(self.dev.sent)

    async def test_stale(self):
        self.dev.same = True
        self.assertEqual(await self.execute(["Z 30 60;", "X blocked;"]), "X blocked")
        self.assertFalse(self.called)

    async def test_no_unchecked_return(self):
        self.dev.readable = False
        await self.execute(["T 90 110;", "Q 80 90|first;", "X blocked;"], collect=True)
        self.assertEqual(self.dev.sent, ["T 90 110", "T 80 90"])

    async def test_review_cannot_inject(self):
        result = await self.execute(
            ["Z 20 100;", "F ready;"], ["MORE T 44 55;", "STOP"]
        )
        self.assertTrue(result.startswith("X "))
        self.assertEqual(self.dev.sent, ["T 20 100"])

    def test_socket(self):
        v = Mock()
        v._control.sendall.side_effect = OSError()
        with self.assertRaises(OSError):
            Video.back(v)
        v._control.sendall.assert_called_once_with(
            b"".join(struct.pack(">BBIII", 0, a, 4, 0, 0) for a in (0, 1))
        )

    def test_fade(self):
        im = Image.linear_gradient("L").convert("RGB")
        self.assertTrue(dim_overlay(im, im.point(lambda x: x * 0.4)))
        self.assertFalse(dim_overlay(im, im))
        self.assertFalse(dim_overlay(im, im.transpose(Image.Transpose.FLIP_TOP_BOTTOM)))

    async def test_deliberate_review(self):
        from unittest.mock import AsyncMock

        from phonedive.review import check_answer

        client = AsyncMock()
        reply = client.post.return_value = Mock()
        reply.json.return_value = {
            "status": "completed",
            "output": [
                {
                    "type": "message",
                    "content": [{"type": "output_text", "text": "FINAL full"}],
                }
            ],
        }
        for flag in [False, True]:
            result = await check_answer(
                client,
                "m",
                "goal",
                [],
                "ready",
                self.dev.images,
                synthesize=True,
                deliberate=flag,
            )
            self.assertEqual(result, "FINAL full")
            data = client.post.await_args.kwargs["json"]
            self.assertEqual(data["reasoning"]["effort"], "low" if flag else "none")
            self.assertEqual(len(data["input"][0]["content"]), 4)


class SourceRetention(unittest.TestCase):
    def test_image_only_records_survive_eviction(self):
        sources, types = deque(maxlen=3), deque(maxlen=3)
        for i, kind in enumerate(
            ["sheet", "detail", "page", "detail", "sheet", "sheet"]
        ):
            self.assertTrue(retain_source(sources, types, i, kind))
        self.assertEqual(list(sources), [0, 4, 5])
        self.assertFalse(retain_source(sources, types, 6, "page"))
        self.assertEqual(list(types), ["sheet"] * 3)
        self.assertEqual(list(sources), [0, 4, 5])
