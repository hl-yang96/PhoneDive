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
    navigation_anchors,
    numeric_evidence,
    public_notice,
    stale_action,
    touch,
)


class ReplayTests(unittest.IsolatedAsyncioTestCase):
    def test_late_speech(self):
        self.assertTrue(meaningful_update("哦，对", "哦，对了，我想看一"))
        self.assertTrue(meaningful_update("市场", "时长"))
        self.assertTrue(meaningful_update("我想看", "我想看一个IMAX"))
        self.assertFalse(meaningful_update("几点看完", "几点看完？"))
        self.assertFalse(meaningful_update("几点看完", "几点看完？哦，那个"))

    def test_live_navigation_under_refinement(self):
        for op, old, extra in [
            ("B", "想看IMAX", "版本的，帮我选一家"),
            ("B", "尽量离我家", "近一点，价格还可以"),
            ("T", "我能在", "2个小时以内去看"),
            ("T", "看看", "12小时内的票价"),
            ("T", "看看", "价格和距离"),
        ]:
            self.assertFalse(stale_action(old, old + extra, op), extra)
        for op in ("N", "P", "G", "I"):
            self.assertTrue(stale_action("查一下", "查一下附近商店", op))

    def test_one_forward_page_survives_additive_speech_only(self):
        task = "比较一下列表里有哪些合适的，分别"
        for extra in ("是多少钱", "告诉我", "看一下晚上六点以后"):
            self.assertFalse(stale_action(task, task + extra, "N"))
            for op in ("I", "G", "P"):
                self.assertTrue(stale_action(task, task + extra, op))
        for extra in (
            "点开这个",
            "改成第二个",
            "停",
            "别翻了",
            "看看上面",
            "换成IMAX",
            "不需要",
        ):
            self.assertTrue(stale_action(task, task + extra, "N"))
        self.assertTrue(stale_action(task, "重新看看", "N"))
        r = Request(SimpleNamespace(cart=None), Mock())
        r.inflight = (task, "N")
        r.text = task + "多少钱"
        self.assertFalse(r.dispatch_veto())
        r.text += "先别翻"
        self.assertTrue(r.dispatch_veto())

    def test_conflicts_revoke_pending_navigation(self):
        for old, new in [
            ("影片武士", "影片5"),
            ("看看", "看看，改成另一家"),
            ("帮我先", "帮我先别点"),
            ("详情", "详情，等一下"),
            ("这个", "这个，不对"),
            ("看看", "看看，别返回"),
            ("哦，对", "哦，对了，我想看一"),
        ]:
            for op in ("B", "T"):
                self.assertTrue(stale_action(old, new, op), new)
        for tail in ("5", "IMAX", "《另一部》", "限定版本"):
            self.assertTrue(stale_action("打开影片", "打开影片" + tail, "T"))

    def test_check_again_at_dispatch(self):
        r = Request(SimpleNamespace(cart=None), Mock())
        r.inflight = ("选一家", "B")
        r.text = "选一家近一点的"
        self.assertFalse(r.dispatch_veto())
        r.text += "，别返回"
        self.assertTrue(r.dispatch_veto())
        r.revoked = True
        r.text = "选一家"
        self.assertTrue(r.dispatch_veto())

    async def test_deadline_in_review_only(self):
        import time

        r = Request(SimpleNamespace(cart=None, terra=False), Mock())
        r.start_time = time.mktime((2026, 12, 31, 23, 15, 0, 0, 0, -1))
        r.text = "两个小时以内"
        r.slow = SimpleNamespace(complete_messages=AsyncMock(return_value="已查"))
        await r.plan()
        prefix = str(r.planner_history)
        self.assertNotIn("截止到", prefix)
        await r.plan(True)
        self.assertEqual(str(r.planner_history[:-2]), prefix)
        self.assertIn("截止到01月01日01:15", str(r.planner_history[-2]))

    def test_mixed_label_anchors_respect_visibility_and_masking(self):
        im = Image.new("RGB", (500, 1000))
        rows = [
            {"text": word, "bounds": (30, y, 70, y + 20)}
            for word, y in [
                ("IMAX厅", 600),
                ("22:40", 500),
                ("12345678901", 450),
                ("VIP", 1),
            ]
        ]
        self.assertEqual(
            navigation_anchors(im, rows), (("IMAX厅", 100, 610), ("22:40", 100, 510))
        )
        im.info["phonedive_hidden"] = True
        self.assertFalse(navigation_anchors(im, rows))

    def test_correction_after_confirmed_filter(self):
        prefix = "想看IMAX厅"
        before = prefix + "你和最近的那家"
        after = prefix + "离我最近的那家，今晚"
        self.assertTrue(stale_action(before, after, "T"))
        self.assertFalse(stale_action(before, after, "T", prefix))
        self.assertFalse(
            stale_action(after + "几点开车", after + "几点开场多少钱", "T", prefix)
        )
        for replacement in (
            "改成另一家",
            "不看了",
            "只看两点",
            "别点",
            "换一家",
            "最近的第3家",
        ):
            self.assertTrue(stale_action(before, after + replacement, "T", prefix))
        self.assertTrue(stale_action(before, "想看其他厅最近的", "T", prefix))
        self.assertTrue(stale_action(before, after, "G", prefix))

    def test_numbers_in_reading_order(self):
        im = Image.new("RGB", (500, 1000))
        rows = [
            {"text": v, "bounds": (10, y, 110, y + 20)}
            for v, y in [
                ("01:11散场", 720),
                ("22:40", 680),
                ("117.9元起", 700),
                ("00000000000", 615),
                ("25:81", 630),
            ]
        ]
        self.assertEqual(
            [v[-1] for v in numeric_evidence(im, rows)],
            ["22:40", "117.9元起", "01:11散场"],
        )
        im.info["phonedive_hidden"] = True
        self.assertEqual(numeric_evidence(im, rows), [])

    async def test_wake_on_frame_change(self):
        r = Request(SimpleNamespace(cart=None), Mock())
        old = SimpleNamespace(seq=1, image=Image.new("RGB", (100, 100)))
        dev = Mock()
        dev.latest.return_value = SimpleNamespace(
            seq=2, image=Image.new("RGB", (100, 100), "white")
        )
        await r.wait_update(dev, old)
        r.emit.assert_called_once_with("wait_frame_changed")
        dev.act.assert_not_called()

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

    async def test_inline_followup_after_sentence_requests_more_evidence(self):
        r = Request(SimpleNamespace(cart=None), Mock())
        r.plan = AsyncMock(return_value="无法确认。+下一步只读：核实详情。")
        self.assertFalse(await r.answer())
        self.assertEqual(r.handoff, "+下一步只读：核实详情。")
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


class ContinuousBrowseTests(unittest.TestCase):
    def test_page_progress_is_not_a_repeated_tap(self):
        r = Request(SimpleNamespace(cart=None), Mock())
        dev = SimpleNamespace(stuck_pages=0)
        for _ in range(8):
            self.assertFalse(r.repeated_action("N", dev))
        dev.stuck_pages = 1
        self.assertFalse(r.repeated_action("N", dev))
        self.assertTrue(r.repeated_action("N", dev))
        dev.stuck_pages = 0
        for expected in (False, False, True):
            self.assertEqual(r.repeated_action("T 44 66", dev), expected)

    def test_merged_control_needs_exact_local_read(self):
        from unittest.mock import patch

        from phonedive.speech_run import refine_label

        f = SimpleNamespace(image=Image.new("RGB", (500, 1000)))
        rows = [{"text": "选、Q", "bounds": (380, 350, 480, 374)}]
        with patch("phonedive.speech_run.inspect_screen") as read:
            read.return_value = [{"text": "筛选、", "bounds": (420, 132, 540, 192)}]
            self.assertEqual(
                refine_label("T 826 397 筛选", f, rows, None), "T 820 360 筛选"
            )
            read.return_value *= 2
            self.assertFalse(refine_label("T 826 397 筛选", f, rows, None))
            read.return_value = [{"text": "选", "bounds": (420, 132, 540, 192)}]
            self.assertFalse(refine_label("T 826 397 筛选", f, rows, None))

    def test_rank_prefix_does_not_invalidate_a_title(self):
        from phonedive.speech_run import refine_label

        f = SimpleNamespace(image=Image.new("RGB", (576, 1280)))
        rows = [{"text": "2一切如你所见", "bounds": [30, 414, 142, 432]}]
        cmd = "T 125 343 一切如你所见"
        self.assertEqual(refine_label(cmd, f, rows, None), cmd)
        more = [{"text": "全部41＞", "bounds": [482, 933, 554, 953]}]
        self.assertIn(("全部41", 899, 737), navigation_anchors(f.image, more))


class ReviewProtocolTests(unittest.IsolatedAsyncioTestCase):
    async def test_gap_and_unmarked_followup(self):
        r = Request(SimpleNamespace(cart=None), Mock())
        r.plan = AsyncMock(return_value="导演栏被截断，未核实。下一步：点全部确认。")
        self.assertFalse(await r.answer())
        self.assertEqual(r.handoff, "+点全部确认。")
