import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from PIL import Image, ImageDraw

from phonedive.basket import Basket, allowed, matches, plus
from phonedive.speech_run import (
    Request,
    exit_notice,
    labeled_target,
    meaningful_update,
    public_notice,
    touch,
)


class ReplayTests(unittest.IsolatedAsyncioTestCase):
    def test_late_speech(self):
        self.assertTrue(meaningful_update("哦，对", "哦，对了，我想看一"))
        self.assertTrue(meaningful_update("市场", "时长"))
        self.assertTrue(meaningful_update("我想看", "我想看一个IMAX"))
        self.assertFalse(meaningful_update("几点看完", "几点看完？"))
        self.assertFalse(meaningful_update("几点看完", "几点看完？哦，那个"))

    def test_anchor(self):
        rows = [{"text": "近场", "bounds": [90, 200, 110, 220]}]
        self.assertEqual(
            labeled_target("T 89 198 近场", rows, (1000, 1000)), "T 100 210 近场"
        )
        self.assertFalse(labeled_target("T 89 88 近场", rows, (1000, 1000)))
        self.assertIsNone(touch("T 100 210 选座", (1000, 1000), rows))

    def test_long_label_hit_at_edge_with_other_controls_nearby(self):
        rows = [{"text": "很长的门店名称", "bounds": (20, 512, 460, 542)}]
        cmd = "T 300 402 很长的门店名称"
        self.assertEqual(labeled_target(cmd, rows, (576, 1280)), cmd)
        self.assertEqual(
            labeled_target(cmd.replace("402", "490"), rows, (576, 1280)), ""
        )
        self.assertIsNone(
            touch(
                cmd,
                (576, 1280),
                rows + [{"text": "支付", "bounds": (150, 510, 180, 530)}],
            )
        )

    async def test_mixed_review_never_publishes_an_unfinished_draft(self):
        for marker in ("+", "＋"):
            r = Request(SimpleNamespace(cart=None), Mock())
            r.plan = AsyncMock(
                return_value="已核对第一项，票种IMAX+杜比。\n " + marker + "再核查时间"
            )
            self.assertFalse(await r.answer())
            self.assertEqual(r.handoff, "+再核查时间")
            self.assertNotIn("result", [a.args[0] for a in r.emit.call_args_list])

    async def test_notice_back_only(self):
        rows = [
            {"text": "影院公告"},
            {"text": "大堂经理电话（微信同）：" + "13" + "0" * 9},
        ]
        self.assertFalse(public_notice(rows[1:]))
        dev = Mock()
        dev.fresh.return_value = SimpleNamespace(seq=1, window="app")
        dev.inspect_frame = AsyncMock(return_value=rows)
        dev.focus.return_value = "app"
        dev.latest.return_value = SimpleNamespace(seq=2)
        self.assertFalse(await exit_notice(dev))
        dev.latest.return_value = SimpleNamespace(seq=1)
        self.assertTrue(await exit_notice(dev))
        dev.v.back.assert_called_once()
        dev.act.assert_not_called()
        with self.assertRaises(RuntimeError):
            public_notice([*rows, {"text": "确认并支付"}])

    def test_no_payment(self):
        self.assertTrue(allowed("加入购物车，我来付款"))
        self.assertFalse(allowed("不要加入购物车"))
        self.assertFalse(allowed("查一下价格"))
        self.assertFalse(matches("牛肉卷", "牛肉", "鸡肉卷"))
        self.assertTrue(matches("豆腐", "加购豆腐", "老豆腐"))
        with self.assertRaises(ValueError):
            Basket(None, 0, None)

    def test_badge(self):
        image = Image.new("RGB", (500, 1000), "white")
        pen = ImageDraw.Draw(image)
        self.assertFalse(plus(image, 200, 200))
        pen.ellipse((184, 184, 216, 216), fill="#00d338")
        pen.line((191, 200, 209, 200), fill="white", width=3)
        pen.line((200, 191, 200, 209), fill="white", width=3)
        self.assertTrue(plus(image, 200, 200))
        pen.ellipse((207, 175, 221, 189), fill="#ff2020")
        self.assertFalse(plus(image, 200, 200))
