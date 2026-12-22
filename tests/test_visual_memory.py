import asyncio
import copy
import unittest
from types import SimpleNamespace

from PIL import Image

from phonedive.speech_run import image_block, text_block
from phonedive.visual_memory import VisualMemory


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
