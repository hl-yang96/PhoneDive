import asyncio
import copy
import unittest
from types import SimpleNamespace

from PIL import Image

from phonedive.speech_run import image_block, text_block
from phonedive.visual_memory import VisualMemory, planning_view


def turns(n):
    ms = [{"role": "system", "content": "rules"}]
    for i in range(n):
        im = {"type": "image_url", "image_url": {"url": str(i) + "x" * 190000}}
        ms.extend(
            [
                {
                    "role": "user",
                    "content": [
                        text_block(f"语音{i}"),
                        text_block(f"新增执行回执：['已派发{i}']。anchors{i}"),
                        im,
                    ],
                },
                {"role": "assistant", "content": f"T {i} 1"},
            ]
        )
    return ms


class Windows(unittest.IsolatedAsyncioTestCase):
    def test_jpeg_quality_preserves_geometry_and_source(self):
        import base64
        import io
        im = Image.effect_noise((144, 320), 65).convert("RGB")
        before = im.tobytes()
        frame = SimpleNamespace(image=im)
        regular = image_block(frame, [])["image_url"]["url"]
        light = image_block(frame, [], quality=55)["image_url"]["url"]
        self.assertLess(len(light), len(regular))
        with Image.open(io.BytesIO(base64.b64decode(light.split(",")[1]))) as decoded:
            self.assertEqual(decoded.size, im.size)
        self.assertEqual(before, im.tobytes())

    def test_wire_optimization_preserves_decoded_pixels_and_mask(self):
        import base64
        import io

        from phonedive.review import _image

        def decode(url):
            with Image.open(io.BytesIO(base64.b64decode(url.split(",")[1]))) as im:
                return im.convert("RGB")

        im = Image.new("RGB", (576, 1280), "black")
        im.paste(Image.effect_noise((200, 200), 42).convert("RGB"), (90, 310))
        rows = [{"text": "某小区", "bounds": (16, 32, 175, 96)}]
        block = image_block(SimpleNamespace(image=im), rows)
        im.paste("white", (16, 32, 176, 97))
        expected = _image(im)["image_url"]
        actual = block["image_url"]["url"]
        self.assertLess(len(actual), len(expected))
        self.assertEqual(decode(actual).tobytes(), decode(expected).tobytes())

    async def test_stable_prefix_and_repeat_after_cut(self):
        h = turns(9)
        raw = copy.deepcopy(h)
        mem = VisualMemory()
        before = mem.view(h[:14], "actor")
        after = mem.view(h[:16], "actor")
        self.assertEqual(after[: len(before)], before)
        self.assertIn("已派发0", str(after))
        self.assertNotIn("anchors0", str(after))
        self.assertEqual(after[-1], h[15])
        self.assertEqual(h, raw)
        extra = {"role": "user", "content": [text_block("沿用上图")]}
        next_view = mem.view(h + [extra], "actor")
        self.assertIn(h[-2], next_view)
        self.assertEqual(next_view[-1], extra)
        self.assertIs(VisualMemory(False).view(h, "actor"), h)

    async def test_first_in_app_instructions_survive_multiple_cuts(self):
        h = turns(17)
        h[3]["content"].insert(1, text_block("应用内操作规则：只读"))
        mem = VisualMemory()
        for n in (16, 22, 34):
            view = mem.view(h[:n], "actor")
            self.assertEqual(str(view).count("应用内操作规则：只读"), 1)
            self.assertNotIn("anchors0", str(view))

    async def test_do_not_truncate_receipts_containing_punctuation(self):
        h = turns(9)
        h[1]["content"][1] = text_block("新增执行回执：['操作完成。结果待核对。']")
        projected = VisualMemory().view(h[:-1], "actor")
        self.assertIn("结果待核对。", str(projected))
        self.assertNotIn("anchors1", str(projected))

    async def test_planner_prefix_is_frozen_on_first_send_and_review(self):
        from unittest.mock import Mock, patch

        from phonedive.speech_run import Request

        with patch.dict("os.environ", PHONEDIVE_VOICE_HISTORY="prefix"):
            req = Request(SimpleNamespace(cart=None), Mock())
            basket = Request(SimpleNamespace(cart=3), Mock())
        self.assertFalse(basket.freeze_planner)
        h = turns(4)
        raw = copy.deepcopy(h)
        imgs = [m["content"][-1] for m in h[1::2]]
        pending = [asyncio.Future() for _ in imgs]
        for block, job in zip(imgs, pending):
            req.memory.jobs[id(block)] = job
        small = {"type": "image_url", "image_url": {"url": "archived"}}
        pending[0].set_result(small)
        pending[2].set_result(small)
        first = req.wire(h[:6], "planner", planning=True)
        self.assertIs(first[1]["content"][-1], small)
        self.assertIs(first[3]["content"][-1], imgs[1])
        self.assertIs(first[5]["content"][-1], imgs[2])
        pending[1].set_result(small)
        pending[3].set_result(small)
        final = req.wire(
            h + [{"role": "user", "content": [text_block("终审")]}], "planner"
        )
        self.assertEqual(first, final[: len(first)])
        self.assertIs(final[7]["content"][-1], imgs[3])
        self.assertEqual(h, raw)
        self.assertEqual(req.wire(h[:6], "actor"), h[:6])
        await req.memory.close()

    async def test_webp_preserves_prefix_and_actor_and_skips_unsafe_modes(self):
        from unittest.mock import Mock, patch

        from phonedive.speech_run import Request

        with patch.dict("os.environ", PHONEDIVE_VOICE_HISTORY="webp"):
            r = Request(SimpleNamespace(cart=0, terra=False), Mock())
            for cart, terra in [(1, False), (0, True)]:
                off = Request(SimpleNamespace(cart=cart, terra=terra), Mock())
                self.assertFalse(off.freeze_planner)
                self.assertFalse(off.memory.webp)
        h = turns(3)
        images = [msg["content"][-1] for msg in h[1::2]]
        prepared = {
            "type": "image_url",
            "image_url": {"url": "data:image/webp;base64,x"},
        }
        jobs = [asyncio.Future() for _ in images]
        for im, job in zip(images, jobs):
            r.memory.jobs[id(im)] = job
        jobs[1].set_result(prepared)
        preview = r.wire(h[:4], "planner", planning=True)
        self.assertIs(preview[1]["content"][-1], images[0])
        self.assertIs(preview[3]["content"][-1], prepared)
        self.assertEqual(r.emit.call_args.kwargs["webp_images"], 1)
        jobs[0].set_result(prepared)
        jobs[2].set_result(prepared)
        final = r.wire(h[:-1], "planner")
        self.assertEqual(final[:4], preview)
        self.assertIs(final[-1]["content"][-1], images[2])
        self.assertEqual(r.wire(h[:-1], "actor"), h[:-1])
        self.assertIs(h[3]["content"][-1], images[1])
        await r.memory.close()

    async def test_batch_references_only_pending_verbatim_speech_prefixes(self):
        from unittest.mock import AsyncMock, Mock, patch

        from phonedive.speech_run import Request

        with patch.dict("os.environ", PHONEDIVE_VOICE_HISTORY="batch"):
            r = Request(SimpleNamespace(cart=0, terra=False), Mock())
            for cart, terra in [(1, False), (0, True)]:
                other = Request(SimpleNamespace(cart=cart, terra=terra), Mock())
                self.assertFalse(other.batch_voice)
                self.assertFalse(other.freeze_planner)
        r.fast = r.slow = SimpleNamespace(complete_messages=AsyncMock(return_value="W"))
        frame = turns(1)[1]["content"][-1]
        r.text = "查看周一"
        await r.propose(0, "test", frame)
        r.text = "查看周二"
        await r.propose(1, "test", frame)
        r.record("已派发：T 1 2 标题")
        r.evidence.append(text_block("任务开始于 OCR，价格 19.90"))
        original = copy.deepcopy(r.evidence)
        actor = copy.deepcopy(r.actor_history)
        r.text += "晚上"
        await r.plan()
        self.assertEqual(r.actor_history, actor)
        self.assertEqual(r.evidence, original)
        self.assertEqual(r.speech_refs, {})
        wire = r.slow.complete_messages.await_args.args[0]
        first = copy.deepcopy(wire)
        self.assertIn("查看周一", str(wire))
        self.assertEqual(str(wire).count("查看周二"), 1)
        self.assertIn("查看周二晚上", str(wire))
        self.assertIn("已派发：T 1 2 标题", str(wire))
        self.assertIn("任务开始于 OCR，价格 19.90", str(wire))
        self.assertIn("沿用上图", str(wire))
        r.text = "改为周五"
        r.done = True
        await r.plan(True)
        second = r.slow.complete_messages.await_args.args[0]
        self.assertEqual(second[: len(first)], first)
        self.assertIn("改为周五", str(second[-1]))
        await r.memory.close()

    async def test_webp_encodes_only_masked_image_and_never_resizes(self):
        import base64
        import io

        from PIL import features

        if not features.check("webp"):
            self.skipTest("optional WebP codec unavailable")
        mem = VisualMemory(webp=True)
        im = Image.effect_noise((400, 800), 64).convert("RGB")
        block = image_block(
            SimpleNamespace(image=im), [{"text": "某小区", "bounds": (10, 20, 230, 96)}]
        )
        mem.stage(block)
        await asyncio.gather(*mem.jobs.values())
        url = mem._ready(block)["image_url"]["url"]
        self.assertTrue(url.startswith("data:image/webp;base64,"))
        self.assertLess(len(url), len(block["image_url"]["url"]))
        with Image.open(io.BytesIO(base64.b64decode(url.split(",")[1]))) as arch:
            self.assertEqual(arch.size, im.size)
            self.assertGreater(min(arch.getpixel((120, 60))), 245)
        await mem.close()

    async def test_failure_or_late_compression_keeps_original(self):
        mem = VisualMemory()
        h = turns(12)
        mem.stage(h[1]["content"][-1])
        old = mem.view(h[:-1], "planner")
        await asyncio.gather(*mem.jobs.values(), return_exceptions=True)
        self.assertEqual(old, h[:-1])
        self.assertEqual(mem.view(h[:-1], "planner"), old)
        await mem.close()

    async def test_archive_does_not_change_current_batch_or_raw_history(self):
        mem = VisualMemory()
        h = turns(10)
        unique = image_block(
            SimpleNamespace(image=Image.effect_noise((400, 800), 70).convert("RGB")), []
        )
        h[1]["content"][-1] = unique
        mem.stage(unique)
        await asyncio.gather(*mem.jobs.values())
        incoming = {
            "role": "user",
            "content": [b["content"][-1] for b in turns(7)[1::2]],
        }
        view = mem.view(h + [incoming], "planner")
        self.assertLess(len(str(view[1])), len(str(h[1])))
        self.assertEqual(view[-1], incoming)
        self.assertIs(h[1]["content"][-1], unique)
        await mem.close()

    async def test_background_keeps_dispatched_navigation_and_every_incoming_frame(
        self,
    ):
        hist = turns(26)
        for n in [4, 6, 9, 12, 14, 15, 16, 17]:
            hist[2 * n + 1]["content"].append(
                text_block("执行回执：已派发：T 20 50 标题")
            )
        hist[17]["content"].append(text_block("快轨提议：T 20 50 标题"))
        latest = {"role": "user", "content": [m["content"][2] for m in hist[37::2]]}
        messages = hist[:37] + [latest]
        original = copy.deepcopy(messages)
        view = planning_view(messages)
        self.assertEqual(view[-1], latest)
        for n in [1, 2, 4, 6, 12, 14, 15, 16, 17]:
            self.assertEqual(view[2 * n + 1], messages[2 * n + 1])
        for n in [0, 3, 8, 9, 11]:
            self.assertEqual(view[2 * n + 1]["content"][2]["type"], "text")
        self.assertEqual(messages, original)
        short = hist[:18]
        self.assertIs(planning_view(short), short)

    async def test_review_restores_archived_images_even_on_text_only_followup(self):
        from unittest.mock import AsyncMock, Mock, patch

        from phonedive.speech_run import Request

        with patch.dict("os.environ", PHONEDIVE_VOICE_HISTORY="anchors"):
            r = Request(SimpleNamespace(cart=None, terra=False), Mock())
        r.slow = SimpleNamespace(complete_messages=AsyncMock(return_value="已查"))
        r.planner_history = turns(24)
        await r.plan()
        preview = r.slow.complete_messages.await_args.args[0]
        await r.plan(True)
        final = r.slow.complete_messages.await_args.args[0]

        def pictures(msgs):
            return [
                b
                for m in msgs
                if m["role"] == "user"
                for b in m["content"]
                if b["type"] == "image_url"
            ]

        self.assertEqual(len(pictures(preview)), 7)
        self.assertEqual(pictures(preview)[-5:], pictures(final)[-5:])
        self.assertEqual(len(pictures(final)), 24)
        self.assertEqual(pictures(final), pictures(r.planner_history))
        with patch.dict("os.environ", PHONEDIVE_VOICE_HISTORY="append"):
            exact = Request(SimpleNamespace(cart=None), Mock())
            self.assertIs(exact.wire(final, "planner", planning=True), final)
        with patch.dict("os.environ", PHONEDIVE_VOICE_HISTORY="archive"):
            old = Request(SimpleNamespace(cart=None), Mock())
            self.assertEqual(old.wire(final, "planner", planning=True), final)

    async def test_split_mode_keeps_actor_window_and_sends_each_redacted_frame_once(
        self,
    ):
        import base64
        import io
        from unittest.mock import AsyncMock, Mock, patch

        from PIL import features

        from phonedive.speech_run import Request

        if not features.check("webp"):
            self.skipTest("optional WebP codec unavailable")
        with patch.dict("os.environ", PHONEDIVE_VOICE_HISTORY="split"):
            req = Request(SimpleNamespace(cart=0, terra=False), Mock())
            for cart, terra in [(1, False), (0, True)]:
                off = Request(SimpleNamespace(cart=cart, terra=terra), Mock())
                self.assertFalse(off.memory.split)
        req.fast = req.slow = SimpleNamespace(
            complete_messages=AsyncMock(return_value="W")
        )
        mem = req.memory
        self.addAsyncCleanup(mem.close)
        im = Image.effect_noise((384, 768), 30).convert("RGB")
        im.info["phonedive_hidden"] = [(0.4, 0.6)]
        frame = SimpleNamespace(window="app", image=im)
        rows = [{"text": "某小区", "bounds": (16, 32, 175, 96)}]
        orig = image_block(frame, rows)
        block = req.screen_reference.block(frame, rows, 0, req.emit, memory=mem)
        self.assertIsNone(req.screen_reference.reference)
        self.assertFalse(mem.jobs)
        await req.propose(0, "test", block)
        self.assertIsNone(mem.pending)
        self.assertLessEqual(
            len(block["image_url"]["url"]), len(orig["image_url"]["url"])
        )
        self.assertEqual(mem.original_sizes[id(block)], len(orig["image_url"]["url"]))
        job = mem.jobs[id(block)]
        mem.stage(block)
        self.assertIs(mem.jobs[id(block)], job)
        await job
        for image in [block, mem._ready(block)]:
            with Image.open(
                io.BytesIO(base64.b64decode(image["image_url"]["url"].split(",")[1]))
            ) as img:
                self.assertEqual(im.size, img.size)
                self.assertGreater(min(img.getpixel((80, 60))), 245)
                self.assertGreater(min(img.getpixel((80, 380))), 245)
        await req.plan()
        first = req.slow.complete_messages.await_args.args[0]
        await req.plan(True)
        last = req.slow.complete_messages.await_args.args[0]
        self.assertEqual(first, last[: len(first)])
        self.assertIs(req.evidence[1], block)

    async def test_split_falls_back_without_a_codec_and_never_extends_actor_window(
        self,
    ):
        from unittest.mock import patch

        mem = VisualMemory(split=True)
        self.addAsyncCleanup(mem.close)
        frame = SimpleNamespace(image=Image.new("RGB", (40, 80), "white"))
        with patch("phonedive.visual_memory._webp", side_effect=OSError):
            self.assertEqual(image_block(frame, [], memory=mem), image_block(frame, []))
        self.assertFalse(mem.jobs)
        original = turns(19)
        reduced = copy.deepcopy(original)
        baseline = VisualMemory()
        for a, b in zip(original[1::2], reduced[1::2]):
            src = a["content"][-1]
            dst = b["content"][-1]
            mem.original_sizes[id(dst)] = len(src["image_url"]["url"])
            dst["image_url"]["url"] = "tiny"
        for i in range(2, len(original), 2):
            left = baseline.view(original[:i], "actor")
            right = mem.view(reduced[:i], "actor")
            self.assertEqual(mem.cut, baseline.cut)
            self.assertEqual(len(left), len(right))
            self.assertEqual(left[1]["content"][:-1], right[1]["content"][:-1])
