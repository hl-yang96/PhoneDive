import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bench/life"))
from supervisor import Supervisor


class CartTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.s = Supervisor(Path(folder.name), Mock())
        self.frame = SimpleNamespace(image=Image.new("RGB", (100, 100)), seq=1)
        self.rows = [{"text": "加入购物车", "bounds": [2, 2, 70, 70]}]

    async def check(self, answer, cmd="T 50 50"):
        with (
            patch("sys.stdin.isatty", return_value=True),
            patch("supervisor.read_decision", return_value=answer),
            patch("sys.stderr"),
        ):
            await self.s.check(
                self.frame,
                self.rows + [dict(text="Product", bounds=[10, 5, 30, 10])],
                cmd,
            )

    async def test_max_three(self):
        for model in ["A1", "A2", "A3"]:
            await self.check("ADD " + model)
        with self.assertRaises(RuntimeError):
            await self.check("ADD A4")

    async def test_no_duplicate_or_wrong_permission(self):
        await self.check("ADD A1")
        for answer in ("ADD a1", "VIEW", ""):
            with self.assertRaises(RuntimeError):
                await self.check(answer)
        with self.assertRaises(RuntimeError):
            await self.check("ADD b1", "T 80 50")

    async def test_neighbors_and_verification(self):
        for text in ("立即购买", "验证码", "结算", "支付", "领券", "加入购物车"):
            self.rows[1:] = [dict(self.rows[0], text=text)]
            with self.assertRaises(RuntimeError):
                await self.check("ADD A1")

    async def test_bottom_icon_only_opens_cart(self):
        self.frame.image = Image.new("RGB", (576, 1280))
        self.rows = [
            dict(text=t, bounds=[x, 1186, x + 48, 1204])
            for t, x in (("消息", 270), ("购物车", 378), ("我的淘宝", 486))
        ]
        await self.check("VIEW", "T 402 1170")
        for cmd in ("T 402 1170", "T 402 1160"):
            with self.assertRaises(RuntimeError):
                await self.check("ADD X1", cmd)
        self.rows[1]["text"] = "加入购物车"
        with self.assertRaises(RuntimeError):
            await self.check("VIEW", "T 402 1170")
        self.rows[1]["text"] = "购物车"
        self.rows.append(dict(text="立即购买", bounds=[390, 1160, 425, 1175]))
        with self.assertRaises(RuntimeError):
            await self.check("VIEW", "T 402 1170")
