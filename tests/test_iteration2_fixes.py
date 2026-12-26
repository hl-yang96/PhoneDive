"""Regression tests for iteration 2: block-cache hysteresis, HTTP SSE early dispatch, and lower-sheet skeleton hint."""

import asyncio
import itertools
import json
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

from phonedive.astra import AstraSession
from phonedive.native_android import sparse_loading
from phonedive.native_memory import Journal, message
from phonedive.native_session import Conversation
from phonedive.readiness import lower_sheet_skeleton


class _FakeSSEStream:
    """Controllable async context manager mimicking httpx.AsyncClient.stream."""

    def __init__(self, chunks):
        self._chunks = chunks
        self.closed = False
        self.status_code = 200

    def raise_for_status(self):
        return None

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        self.closed = True

    async def aiter_lines(self):
        for item in self._chunks:
            if isinstance(item, asyncio.Event):
                await item.wait()
            else:
                yield item


class _FakeHTTPClient:
    def __init__(self, stream):
        self._stream = stream
        self.calls = 0

    def stream(self, method, url, json=None):
        self.calls += 1
        return self._stream

    async def aclose(self):
        return None


def _sse(payload):
    return "data: " + json.dumps(payload, ensure_ascii=False)


class BlockCacheHysteresisTest(unittest.TestCase):
    def test_block_cache_stays_append_only_until_high_watermark_then_resets(self):
        j = Journal(actor_max_images=2, actor_max_text=8, actor_block_cache=True)
        wires = []
        for i in range(1, 7):
            j.add(f"obs {i}", {"type": "image_url", "n": i})
            wires.append(j.wire("sys", True))

        # High watermark for keep_img=2 is 4: turns 1..4 must be strictly append-only.
        for a, b in itertools.pairwise(wires[:4]):
            self.assertEqual(b[: len(a)], a)
            self.assertGreater(len(b), len(a))
        self.assertFalse(j.last_actor_block_reset)

        # Turn 5 hits 5 images > 4 -> resets cleanly to keep the latest 2 images [4, 5].
        imgs_5 = [b["n"] for m in wires[4][1:] for b in m["content"][1:]]
        self.assertEqual(imgs_5, [4, 5])

        # Turn 6 (3 images <= 4) is append-only relative to turn 5!
        self.assertEqual(wires[5][: len(wires[4])], wires[4])
        imgs_6 = [b["n"] for m in wires[5][1:] for b in m["content"][1:]]
        self.assertEqual(imgs_6, [4, 5, 6])

        # Slow track always keeps full history untouched.
        planner_imgs = [
            b["n"] for m in j.wire("sys", False)[1:] for b in m["content"][1:]
        ]
        self.assertEqual(planner_imgs, [1, 2, 3, 4, 5, 6])

    def test_block_cache_can_be_disabled_for_ab(self):
        j = Journal(actor_max_images=2, actor_max_text=4, actor_block_cache=False)
        for i in range(1, 5):
            j.add(f"obs {i}", {"type": "image_url", "n": i})
        imgs = [b["n"] for m in j.wire("sys", True)[1:] for b in m["content"][1:]]
        self.assertEqual(imgs, [3, 4])

    def test_block_cache_keeps_last_image_after_cut_and_text_only_turns(self):
        j = Journal(actor_max_images=2, actor_max_text=4, actor_block_cache=True)
        j.add("obs 1", {"type": "image_url", "n": 1})
        for i in range(2, 16):
            j.add(f"text {i}")
        j._cut(10)
        actor_wire = j.wire("sys", True)
        imgs = [b["n"] for m in actor_wire[1:] for b in m["content"][1:]]
        self.assertEqual(imgs, [1])


class HTTPActorEarlyDispatchTest(unittest.IsolatedAsyncioTestCase):
    async def test_http_actor_returns_before_completed_and_records_usage_in_tail(self):
        gate = asyncio.Event()
        stream = _FakeSSEStream(
            [
                _sse({"type": "response.output_text.delta", "delta": "T 120 "}),
                _sse({"type": "response.output_text.delta", "delta": "340 筛选;"}),
                gate,
                _sse(
                    {
                        "type": "response.completed",
                        "response": {
                            "id": "r1",
                            "model": "gpt-6.1-terra",
                            "status": "completed",
                            "usage": {
                                "input_tokens": 3500,
                                "output_tokens": 10,
                                "input_tokens_details": {"cached_tokens": 2048},
                            },
                        },
                    }
                ),
            ]
        )
        events = []
        session = AstraSession(
            "dummy",
            lambda k, **kw: events.append((k, kw)),
            engine="terra",
            actor_stateless=True,
        )
        session.client = _FakeHTTPClient(stream)
        self.addAsyncCleanup(session.close)

        msgs = [
            {"role": "system", "content": "sys"},
            message("obs 1", {"type": "image_url", "image_url": {"url": "data:a"}}),
        ]
        # Must return immediately on ';' without waiting for `gate` / response.completed!
        line = await asyncio.wait_for(
            session.complete_lane(msgs, 1, "actor", 350), timeout=0.5
        )
        self.assertEqual(line, "T 120 340 筛选;")
        kinds_before_gate = [k for k, _ in events]
        self.assertIn("api_http_fast_request", kinds_before_gate)
        self.assertIn("openai_first_delta", kinds_before_gate)
        self.assertIn("actor_ready", kinds_before_gate)
        self.assertNotIn("openai_usage", kinds_before_gate)
        self.assertFalse(stream.closed)

        # Now release completion tail; usage must be recorded and stream closed.
        gate.set()
        await asyncio.gather(*list(session._http_tails))
        kinds_after = [k for k, _ in events]
        self.assertIn("openai_usage", kinds_after)
        self.assertIn("actor_tail_done", kinds_after)
        self.assertNotIn("actor_tail_error", kinds_after)
        self.assertTrue(stream.closed)
        usage = next(kw for k, kw in events if k == "openai_usage")
        self.assertEqual(usage["cached"], 2048)

    async def test_http_actor_prefix_diag_tracks_continued_vs_block_reset(self):
        def make_stream(text):
            return _FakeSSEStream(
                [
                    _sse({"type": "response.output_text.delta", "delta": text}),
                    _sse(
                        {
                            "type": "response.completed",
                            "response": {
                                "id": "r",
                                "model": "gpt-6.1-terra",
                                "status": "completed",
                                "usage": {"input_tokens": 100, "output_tokens": 5},
                            },
                        }
                    ),
                ]
            )

        events = []
        session = AstraSession(
            "dummy",
            lambda k, **kw: events.append((k, kw)),
            engine="terra",
            actor_stateless=True,
        )
        self.addAsyncCleanup(session.close)
        m1 = message("obs 1", {"type": "image_url", "image_url": {"url": "data:a"}})
        m2 = message("obs 2", {"type": "image_url", "image_url": {"url": "data:b"}})
        sys_m = {"role": "system", "content": "sys"}

        session.client = _FakeHTTPClient(make_stream("V;"))
        await session.complete_lane([sys_m, m1], 1, "actor", 350)
        await asyncio.gather(*list(session._http_tails))

        session.client = _FakeHTTPClient(make_stream("V;"))
        await session.complete_lane([sys_m, m1, m2], 2, "actor", 350)
        await asyncio.gather(*list(session._http_tails))

        session.client = _FakeHTTPClient(make_stream("V;"))
        await session.complete_lane([sys_m, m2], 3, "actor", 350)
        await asyncio.gather(*list(session._http_tails))

        reqs = [kw for k, kw in events if k == "api_http_fast_request"]
        self.assertEqual(
            [r["continuation_reason"] for r in reqs],
            ["initial", "continued", "block_reset"],
        )
        self.assertEqual([r["prefix_len"] for r in reqs], [0, 2, 1])

    async def test_http_actor_tail_flags_extra_text_and_eof_errors(self):
        for tail_events in (
            [
                _sse({"type": "response.output_text.delta", "delta": " extra"}),
                _sse(
                    {
                        "type": "response.completed",
                        "response": {"id": "r", "status": "completed", "usage": {}},
                    }
                ),
            ],
            [],
        ):
            stream = _FakeSSEStream(
                [
                    _sse({"type": "response.output_text.delta", "delta": "V;"}),
                    *tail_events,
                ]
            )
            events = []
            session = AstraSession(
                "dummy",
                lambda k, events=events, **kw: events.append((k, kw)),
                engine="terra",
                actor_stateless=True,
            )
            session.client = _FakeHTTPClient(stream)
            msgs = [{"role": "system", "content": "sys"}, message("obs")]
            self.assertEqual(await session.complete_lane(msgs, 1, "actor", 350), "V;")
            await asyncio.gather(*list(session._http_tails))
            self.assertTrue(any(k == "actor_tail_error" for k, _ in events))
            self.assertTrue(any(k == "actor_tail_done" for k, _ in events))
            self.assertTrue(stream.closed)
            await session.close()

    async def test_http_actor_keeps_input_command_on_full_path(self):
        stream = _FakeSSEStream(
            [
                _sse({"type": "response.output_text.delta", "delta": "I 乌鲁木齐;"}),
                _sse(
                    {
                        "type": "response.completed",
                        "response": {
                            "id": "r",
                            "status": "completed",
                            "usage": {"input_tokens": 500, "output_tokens": 8},
                        },
                    }
                ),
            ]
        )
        events = []
        session = AstraSession(
            "dummy",
            lambda k, **kw: events.append((k, kw)),
            engine="terra",
            actor_stateless=True,
        )
        session.client = _FakeHTTPClient(stream)
        self.addAsyncCleanup(session.close)
        out = await session.complete_lane(
            [{"role": "system", "content": "sys"}, message("obs")], 1, "actor", 350
        )
        self.assertEqual(out, "I 乌鲁木齐;")
        self.assertFalse(any(k == "actor_ready" for k, _ in events))
        self.assertTrue(any(k == "openai_usage" for k, _ in events))
        self.assertTrue(stream.closed)

    async def test_env_block_cache_switches(self):
        with patch.dict(
            "os.environ",
            {
                "PHONEDIVE_ACTOR_MAX_IMAGES": "2",
                "PHONEDIVE_ACTOR_MAX_TEXT": "8",
                "PHONEDIVE_ACTOR_BLOCK_CACHE": "0",
                "PHONEDIVE_ACTOR_BLOCK_HIGH_IMAGES": "5",
                "PHONEDIVE_ACTOR_BLOCK_HIGH_TEXT": "20",
            },
        ):
            c = Conversation(None, lambda *a, **k: None, None)
        self.assertFalse(c.mem.actor_block_cache)
        self.assertEqual(c.mem.actor_block_high_images, 5)
        self.assertEqual(c.mem.actor_block_high_text, 20)
        await c.close()


class LowerSheetSkeletonTest(unittest.TestCase):
    def test_detects_continuous_lower_skeleton_even_with_dark_header_photo(self):
        im = Image.new("RGB", (144, 288), (249, 250, 252))
        draw = ImageDraw.Draw(im)
        # Hero photo / dark header region above y=120
        draw.rectangle((10, 20, 134, 110), fill=(45, 50, 60))
        # Stacked smooth light-gray skeleton cards covering the lower half
        for y in (128, 152, 176, 200, 224):
            draw.rectangle((10, y, 132, y + 14), fill=(232, 236, 241))
        self.assertTrue(lower_sheet_skeleton(im))
        self.assertTrue(sparse_loading(im))

        # Flat white, flat gray, and populated text pages must stay False.
        self.assertFalse(lower_sheet_skeleton(Image.new("RGB", (144, 288), "white")))
        self.assertFalse(
            lower_sheet_skeleton(Image.new("RGB", (144, 288), (242, 242, 242)))
        )
        # Populated colorful / ad-like lower area must stay False.
        ad = im.copy()
        ad_draw = ImageDraw.Draw(ad)
        for y in (140, 170, 200, 230):
            ad_draw.rectangle((14, y, 90, y + 12), fill=(20, 110, 210))
        self.assertFalse(lower_sheet_skeleton(ad))
        self.assertFalse(sparse_loading(ad))
