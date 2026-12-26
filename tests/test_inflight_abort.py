"""Targeted tests for D3 in-flight abort and anti-storm circuit breakers."""
import asyncio
import time
import unittest
from PIL import Image, ImageDraw

from phonedive.duplex import Frame
from phonedive.native_android import stale_observation_reason
from phonedive.native_session import Conversation


def _page(color, bar_color=None):
    im = Image.new("RGB", (300, 600), color)
    draw = ImageDraw.Draw(im)
    if bar_color is not None:
        draw.rectangle([0, 40, 300, 110], fill=bar_color)
    return im


def _shot(seq, im, win="app/1"):
    return type("Shot", (), {
        "frame": Frame(seq, time.monotonic(), im, win),
        "rows": [],
        "label": "测试页",
        "anchors": (),
        "image": {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,seq{seq}"}},
        "private": False,
        "wide_rows": (),
        "pixels": (300, 600),
    })()


class _FakeVideo:
    def __init__(self, frames):
        self._frames = list(frames)
        self._idx = 0

    def peek(self):
        item = self._frames[min(self._idx, len(self._frames) - 1)]
        if self._idx < len(self._frames) - 1:
            self._idx += 1
        return item

    def latest(self):
        return self.peek()


class _FakeDevice:
    edge = None
    text_audit = False
    apps = "测试页"
    trace = None

    def __init__(self, video, shots, win_seq):
        self.v = video
        self._shots = list(shots)
        self._win_seq = list(win_seq)
        self._wi = 0
        self.settle_calls = 0

    def window(self):
        val = self._win_seq[min(self._wi, len(self._win_seq) - 1)]
        if self._wi < len(self._win_seq) - 1:
            self._wi += 1
        return val

    async def observe(self):
        return self._shots.pop(0) if len(self._shots) > 1 else self._shots[0]

    async def settle_after_abort(self, frame, budget=0.35):
        self.settle_calls += 1
        return 10.0, 2

    async def act(self, *a, **kw):
        return "已派发 点击 测试"

    async def refreshed(self, *a, **kw):
        return


class InflightAbortTests(unittest.TestCase):
    def test_stale_observation_ignores_small_banner(self):
        src_im = _page((250, 250, 250), bar_color=(200, 40, 40))
        cur_im = _page((250, 250, 250), bar_color=(40, 120, 220))
        reason, g, rows = stale_observation_reason(
            Frame(1, 0, src_im, "app/1"), Frame(2, 1, cur_im, "app/1")
        )
        self.assertIsNone(reason)
        self.assertLess(rows, 0.55)

    def test_stale_observation_detects_window_loading_and_scene_jump(self):
        dark = _page((30, 40, 60))
        light = _page((245, 245, 245))
        # Window change
        r, _, _ = stale_observation_reason(Frame(1, 0, dark, "app/1"), Frame(1, 0, dark, "app/2"))
        self.assertEqual(r, "window")
        # Loading appeared (non-loading -> solid white loading surface)
        busy = _page((120, 130, 150))
        r, _, _ = stale_observation_reason(Frame(1, 0, busy, "app/1"), Frame(2, 1, light, "app/1"))
        self.assertEqual(r, "loading")
        # Broad scene jump
        r, g, rows = stale_observation_reason(Frame(1, 0, dark, "app/1"), Frame(2, 1, _page((220, 180, 100)), "app/1"))
        self.assertEqual(r, "scene_jump")
        self.assertGreaterEqual(g, 0.30)
        self.assertGreaterEqual(rows, 0.55)

    def test_window_change_aborts_before_first_delta(self):
        events = []
        im = _page((30, 40, 60))
        vid = _FakeVideo([(2, time.monotonic(), im)])
        dev = _FakeDevice(vid, [_shot(1, im, "app/1")], ["app/1", "app/1", "app/2"])

        class SlowClient:
            async def complete_messages(self, *a, **kw):
                await asyncio.sleep(0.8)
                return "T 100 200 测试;"
            async def close(self): pass

        async def run():
            conv = Conversation(dev, lambda k, **f: events.append((k, f)), "", engine=None)
            conv.client = SlowClient()
            conv.update("测试", True, typed=True)
            t0 = time.monotonic()
            await conv.step()
            return time.monotonic() - t0, conv._visual_aborts_used

        elapsed, vis_used = asyncio.run(run())
        self.assertLess(elapsed, 0.5)
        self.assertEqual(vis_used, 0)  # window abort does not consume visual budget
        self.assertTrue(any(k == "actor_abort" and f["reason"] == "window" for k, f in events))

    def test_anti_storm_caps_visual_aborts_at_one(self):
        events = []
        im1 = _page((20, 30, 40))
        im2 = _page((230, 200, 120))
        im3 = _page((40, 210, 160))
        # Continuously jumping frames across two requests!
        vid = _FakeVideo([
            (2, time.monotonic(), im2),
            (3, time.monotonic(), im2),
            (4, time.monotonic(), im2),
            (5, time.monotonic(), im3),
            (6, time.monotonic(), im3),
            (7, time.monotonic(), im3),
        ])
        dev = _FakeDevice(vid, [_shot(1, im1, "app/1"), _shot(4, im2, "app/1")], ["app/1"])

        class SlowClient:
            calls = 0
            async def complete_messages(self, messages, seq, max_tokens=350):
                if max_tokens == 350:  # actor lane only (ignore background planner)
                    self.calls += 1
                await asyncio.sleep(0.32)
                return "V;"
            async def close(self): pass

        async def run():
            conv = Conversation(dev, lambda k, **f: events.append((k, f)), "", engine=None)
            conv.client = SlowClient()
            conv.update("测试", True, typed=True)
            await conv.step()  # 1st step: scene_jump aborts once!
            await conv.step()  # 2nd step: visual abort budget=1 -> immune, completes!
            return conv.client.calls, conv._visual_aborts_used

        calls, vis_used = asyncio.run(run())
        aborts = [f for k, f in events if k == "actor_abort"]
        self.assertEqual(len(aborts), 1)
        self.assertEqual(aborts[0]["reason"], "scene_jump")
        self.assertEqual(calls, 2)
        self.assertEqual(vis_used, 0)  # reset after successful completion!

    def test_first_delta_prevents_abort(self):
        events = []
        im1 = _page((20, 30, 40))
        im2 = _page((230, 200, 120))
        vid = _FakeVideo([(2, time.monotonic(), im2), (3, time.monotonic(), im2)])
        dev = _FakeDevice(vid, [_shot(1, im1, "app/1")], ["app/1", "app/2"])

        async def run():
            conv = Conversation(dev, lambda k, **f: events.append((k, f)), "", engine=None)
            class StreamingClient:
                async def complete_messages(self, messages, seq, max_tokens=350):
                    # Signal first delta immediately before sleeping
                    conv.provider("flash_first_delta", request=seq)
                    await asyncio.sleep(0.28)
                    return "V;"
                async def close(self): pass
            conv.client = StreamingClient()
            conv.update("测试", True, typed=True)
            await conv.step()

        asyncio.run(run())
        self.assertFalse(any(k == "actor_abort" for k, _ in events))

    def test_single_frame_glitch_does_not_abort(self):
        events = []
        im1 = _page((20, 30, 40))
        im2 = _page((230, 200, 120))
        # One glitch frame then immediately back to normal im1!
        vid = _FakeVideo([
            (2, time.monotonic(), im2),
            (3, time.monotonic(), im1),
            (4, time.monotonic(), im1),
            (5, time.monotonic(), im1),
        ])
        dev = _FakeDevice(vid, [_shot(1, im1, "app/1")], ["app/1"])

        class SlowClient:
            async def complete_messages(self, *a, **kw):
                await asyncio.sleep(0.32)
                return "V;"
            async def close(self): pass

        async def run():
            conv = Conversation(dev, lambda k, **f: events.append((k, f)), "", engine=None)
            conv.client = SlowClient()
            conv.update("测试", True, typed=True)
            await conv.step()

        asyncio.run(run())
        self.assertFalse(any(k == "actor_abort" for k, _ in events))


if __name__ == "__main__":
    unittest.main()
