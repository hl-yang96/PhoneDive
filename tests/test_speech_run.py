import asyncio
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from PIL import Image, ImageDraw

from phonedive.basket import Basket, allowed, matches, plus
from phonedive.speech_run import (
    Request,
    ScreenReference,
    clock_rows,
    compare_times,
    displaced_title,
    exit_notice,
    filter_state,
    filter_submit,
    final_review_ready,
    image_block,
    labeled_target,
    local_clock,
    meaningful_update,
    navigation_anchors,
    numeric_evidence,
    outside_start,
    public_notice,
    questions,
    spoken_boundary,
    stale_action,
    timeline_extent,
    touch,
)


class ReplayTests(unittest.IsolatedAsyncioTestCase):
    def test_local_clock_uses_only_ascii_strftime_formats(self):
        import time
        from unittest.mock import patch

        stamp = time.mktime((2026, 12, 31, 23, 15, 7, 0, 0, -1))
        original = time.strftime

        def ascii_format(fmt, *args):
            fmt.encode("ascii")  # Model the Windows 3.11 locale boundary.
            return original(fmt, *args)

        with patch("phonedive.speech_run.time.strftime", side_effect=ascii_format):
            self.assertEqual(local_clock(stamp), "12月31日23:15:07")
            self.assertEqual(local_clock(stamp, seconds=False), "12月31日23:15")
            request = Request(SimpleNamespace(cart=None, terra=False), Mock())
            self.assertIn("任务开始于", request.prompt(""))

    async def test_stop_with_new_requirements_cannot_claim_a_fresh_result(self):
        with TemporaryDirectory() as tmp:
            r = Request(SimpleNamespace(cart=0, out=Path(tmp)), Mock())
            r.answer = AsyncMock()
            r.text = "查附近的门店"
            r.advisor = asyncio.create_task(asyncio.sleep(30))
            task = asyncio.create_task(r.finish_stopped(r.text))
            await asyncio.sleep(0)
            r.text += "，再比较指定商品的价格"
            r.done = True
            r.changed.set()
            await asyncio.wait_for(task, 1)
            r.answer.assert_not_awaited()
            self.assertIsNone(r.advisor)
            r.emit.assert_called_once_with("incomplete", reason="changed_after_stop")
            self.assertIn("未完成", (Path(tmp) / "answer.txt").read_text())
            r.cart = Mock()
            r.cart.report.return_value = "已核实一件"
            await r.finish_stopped("查附近的门店")
            self.assertIn("已核实一件", (Path(tmp) / "answer.txt").read_text())
            r.cart = None
            await r.finish_stopped(r.text)
            r.answer.assert_awaited_once_with(True)

    async def test_only_partial_entry_and_ambiguous_transaction_get_wait_guidance(self):
        r = Request(SimpleNamespace(cart=0), Mock())
        r.fast = SimpleNamespace(complete_messages=AsyncMock(return_value="W"))
        img = image_block(SimpleNamespace(image=Image.new("RGB", (100, 200))), [])
        try:
            for i, (speech, final, expected) in enumerate(
                [
                    ("查一下附近有什么", False, True),
                    ("帮我进购票页", False, False),
                    ("帮我订票", False, True),
                    ("帮我订票", True, False),
                ]
            ):
                r.text = speech
                r.done = final
                await r.propose(i, "", img)
                content = r.fast.complete_messages.await_args.args[0][-1]["content"]
                self.assertEqual(
                    any("停手等澄清" in b.get("text", "") for b in content), expected
                )
        finally:
            await r.memory.close()

    def test_same_audited_screen_requires_same_window_epoch_and_rows(self):
        ref = ScreenReference()
        f = SimpleNamespace(window="A", image=Image.new("RGB", (100, 100), "white"))
        rows = [{"text": "5元", "bounds": (2, 2, 40, 15)}]
        event = Mock()
        old = ref.block(f, rows, 0, event)
        f.image.putpixel((10, 10), (240, 240, 240))
        self.assertIs(ref.block(f, rows, 0, event), old)
        f.image.putpixel((10, 10), (220, 220, 220))
        self.assertIsNot(ref.block(f, rows, 0, event), old)
        rows[0]["text"] = "6元"
        ref.block(f, rows, 0, event)
        f.window = "B"
        ref.block(f, rows, 0, event)
        ref.block(f, rows, 1, event)
        f.image.info["phonedive_hidden"] = ((0.1, 0.3),)
        ref.block(f, rows, 1, event)
        event.assert_called_once_with("idle_image_reuse")

    def test_idle_reuse_requires_the_same_numbers_in_the_same_places(self):
        f = SimpleNamespace(window="A", image=Image.new("RGB", (200, 200), "white"))

        def render(lines, ref):
            rows = [{"text": text, "bounds": (4, y, 160, y + 10)} for y, text in lines]
            return ref.block(f, rows, 0, Mock())

        for changed in (
            "约29.9元起",
            "约39元起",
            "约399元起",
            "约39.9元",
            "已选39.9元起",
        ):
            ref = ScreenReference()
            old = render([(10, "售价39.9元起")], ref)
            self.assertIs(render([(12, "售 价39.9元起")], ref), old)
            self.assertIsNot(render([(10, changed)], ref), old)
        ref = ScreenReference()
        old = render([(10, "10:25"), (40, "11:30")], ref)
        self.assertIsNot(render([(40, "10:25"), (10, "11:30")], ref), old)

    def test_review_only_shortcuts_cosmetic_asr_tails(self):
        for a, b in [
            ("名字和距离也", "名字和距离也告诉我。"),
            ("能差多少", "能差多少钱？"),
            ("票价", "票价呢"),
            ("附近有吗", "附近有吗？"),
        ]:
            self.assertTrue(final_review_ready(a, b))
        for a, b in [
            ("", "告诉我"),
            ("还有片子多", "还有片子多长"),
            ("要看多少", "要看多少钱以内"),
            ("叫什么", "叫什么，也告诉我评分"),
            ("在哪里", "在哪里不要告诉我"),
            ("看第一部", "看第二部"),
            ("两个影院", "两个影院的距离"),
        ]:
            self.assertFalse(final_review_ready(a, b))

    async def test_final_during_second_wait_hands_off_before_next_proposal(self):
        r = Request(SimpleNamespace(cart=None), Mock())
        r.text = "名字和距离也"
        r.plan = AsyncMock()
        r.review_observation = AsyncMock(return_value=True)
        f = SimpleNamespace(window="public", image=Image.new("RGB", (100, 200)))
        dev = Mock(size=(100, 200), stuck_pages=0, skip_source=None)
        dev.observe = AsyncMock(return_value=f)
        dev.audit = asyncio.Future()
        dev.audit.set_result([{"text": "列表", "bounds": (0, 20, 80, 40)}])

        async def respond(step, info, image):
            if step == 1:
                r.done = True
                r.text += "告诉我"
            r.changed.set()
            return "W"

        r.propose = AsyncMock(side_effect=respond)
        try:
            await r.loop(dev)
        finally:
            await r.retire()
            await r.memory.close()
        self.assertEqual(r.propose.await_count, 2)
        r.review_observation.assert_awaited_once_with(dev, f)
        dev.act.assert_not_called()

    def test_final_wait_requires_a_previous_wait_and_no_new_obligation(self):
        r = Request(SimpleNamespace(cart=None), Mock())
        r.text = "请把名字和距离也告诉我"
        before = "请把名字和距离也"
        r.last = "W"
        self.assertFalse(r.review_after_wait(before))
        r.done = True
        self.assertTrue(r.review_after_wait(before))
        self.assertFalse(r.review_after_wait("请把名字"))
        r.last = "F"
        self.assertTrue(r.review_after_wait(before))
        self.assertFalse(r.review_after_wait("请把名字"))
        for r.last in ("T 1 2", "B", "N", "P", None):
            self.assertFalse(r.review_after_wait(before))
        r.last = "W"
        r.handoff = "+查证"
        self.assertFalse(r.review_after_wait(before))
        r.handoff = ""
        r.cart = object()
        self.assertFalse(r.review_after_wait(before))

    async def test_suffix_sends_full_request_to_review_and_allows_continuation(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as out:
            r = Request(SimpleNamespace(cart=None, terra=False, out=Path(out)), Mock())
            r.text = "名字和距离也告诉我。"
            r.done = True
            r.slow = SimpleNamespace(
                complete_messages=AsyncMock(return_value="+查距离")
            )
            self.assertTrue(final_review_ready("名字和距离也", r.text))
            self.assertFalse(await r.answer())
            msg = r.slow.complete_messages.await_args.args[0][-1]
            self.assertIn(r.text, str(msg))
            self.assertEqual(r.handoff, "+查距离")
            self.assertFalse((Path(out) / "answer.txt").exists())

    def test_review_repeats_questions_without_splitting_decimals(self):
        self.assertFalse(questions("有哪几家？"))
        q = questions("最近有啥？换成附近两家。差12.5元吗？")
        self.assertTrue(q.endswith("1. 最近有啥\n2. 换成附近两家\n3. 差12.5元吗"))

    async def test_late_sheet_needs_a_new_observation_before_review(self):
        r = Request(SimpleNamespace(cart=None), Mock())
        r.answer = AsyncMock(return_value=True)
        old = SimpleNamespace(seq=1, image=Image.new("RGB", (100, 200)))
        arriving = SimpleNamespace(seq=2, image=Image.new("RGB", (100, 200), "white"))
        current = SimpleNamespace(seq=3, image=Image.new("RGB", (100, 200), "gray"))
        dev = Mock(stuck_pages=0)
        dev.latest.return_value = arriving
        dev.observe = AsyncMock(return_value=current)
        dev.audit = asyncio.Future()
        dev.audit.set_result([{"text": "列表", "bounds": (5, 30, 35, 60)}])
        self.assertTrue(await r.review_observation(dev, old))
        dev.observe.assert_awaited_once_with(False)
        self.assertEqual(r.evidence[-1], image_block(current, []))
        self.assertNotEqual(r.evidence[-1], image_block(arriving, []))
        dev.latest.return_value = current
        await r.review_observation(dev, current)
        self.assertEqual(len(r.evidence), 2)
        dev.act.assert_not_called()
        await r.memory.close()

    def test_only_aligned_and_requested_rows_support_a_time_hint(self):
        im = Image.new("RGB", (1000, 1000))
        rows = [
            {"text": "英语ABC2D", "bounds": (250, y - 10, 350, y + 10)}
            for y in (210, 310, 410, 510)
        ]
        col = [
            (210, 90, "16:00"),
            (310, 90, "17:00"),
            (410, 90, "19:30"),
            (510, 90, "21:15"),
        ]
        fields = col + [
            (310, 700, "127元起"),
            (410, 700, "120元起"),
            (510, 700, "110元起"),
        ]
        index = clock_rows(im, rows, fields)
        self.assertEqual(len(index), 3)
        result = compare_times("想看abc，晚上6点之后", index)
        self.assertIn("19:30 ABC 120元起", result)
        self.assertIn("21:15 ABC 110元起", result)
        self.assertNotIn("17:00", result)
        self.assertFalse(compare_times("看XYZ晚上六点之后", index))
        self.assertFalse(compare_times("看ABC晚上六点之后或次日", index))
        self.assertFalse(compare_times("看ABC晚上六点之后，改到上午八点前", index))
        self.assertFalse(compare_times("看ABC下午五点之后", index))
        self.assertEqual(len(clock_rows(im, rows, fields + [(408, 700, "130元")])), 2)
        im.info["phonedive_hidden"] = True
        self.assertFalse(clock_rows(im, rows, fields))

    def test_time_boundary_is_shared_and_does_not_guess_ambiguous_hours(self):
        for phrase, expected in [
            ("晚上6点之后", "18:00之后"),
            ("早上七点半以前", "07:30以前"),
            ("下午两点15分后", "14:15后"),
            ("今晚9:20前", "21:20前"),
            ("上午十一点后", "11:00后"),
        ]:
            r = Request(SimpleNamespace(cart=None), Mock())
            r.text = phrase
            self.assertIn(expected, r.prompt("操作"))
            self.assertIn(expected, r.prompt("终审"))
        for phrase in ["两小时后", "晚上12点后", "6点之前", "下午18点", "下午3点起飞"]:
            self.assertFalse(spoken_boundary(phrase))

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
        for op in ("G", "I", "launch"):
            self.assertTrue(stale_action("查一下", "查一下附近商店", op))

    def test_filter_colors_are_only_hints_on_visible_sheet(self):
        image = Image.new("RGB", (500, 1000), "white")
        rows = [
            {"text": text, "bounds": box}
            for text, box in [
                ("确定", (310, 805, 362, 834)),
                ("重置", (74, 803, 126, 832)),
                ("经济", (85, 340, 126, 366)),
                ("舒适", (85, 403, 126, 430)),
                ("高级", (242, 340, 288, 366)),
            ]
        ]
        draw = ImageDraw.Draw(image)
        for y in (340, 403):
            draw.rectangle((85, y, 96, y + 25), fill="red")
        hint = filter_state(image, rows)
        self.assertIn("经济", hint)
        self.assertIn("舒适", hint)
        self.assertNotIn("高级", hint)
        self.assertTrue(filter_submit("T 658 819 确定", rows, image.size))
        self.assertFalse(filter_submit("T 658 500 确定", rows, image.size))
        self.assertFalse(filter_submit("T 658 819 确定", rows + [rows[0]], image.size))
        self.assertFalse(filter_state(image, rows[1:]))
        image.info["phonedive_hidden"] = True
        self.assertFalse(filter_state(image, rows))

    def test_asr_correcting_no_seats_keeps_only_filter_confirmation_live(self):
        old = "筛一下，不用小座"
        new = "筛一下，不用选座，就告诉我前两家"
        self.assertTrue(stale_action(old, new, "T"))
        self.assertFalse(stale_action(old, new, "T", filter_confirm=True))
        for tail in ("，别点", "，先停一下", "，不要选了"):
            self.assertTrue(stale_action(old, new + tail, "T", filter_confirm=True))
        self.assertTrue(stale_action(old, new, "G", filter_confirm=True))
        r = Request(SimpleNamespace(cart=0), Mock())
        r.inflight = (old, "T")
        r.text = new
        self.assertTrue(r.dispatch_veto())
        r.filter_confirm = True
        self.assertFalse(r.dispatch_veto())
        r.text += "不要点了"
        self.assertTrue(r.dispatch_veto())

    def test_read_only_navigation_uses_revisions_on_the_next_turn(self):
        for op in ("T", "N", "P", "B"):
            for before, after in (
                ("查一下", "查一下附近商店"),
                ("影片武士", "影片5"),
                ("电影", "电影改成第二个"),
                ("帮我看看", "帮我看看IMAX"),
                ("比较票价", "比较票价，最后告诉我两家分别多少钱"),
                ("看第一场", "看第一场，特别便宜的"),
            ):
                self.assertFalse(stale_action(before, after, op))
            for before, after in (
                ("先", "先别点"),
                ("帮我先", "帮我先停一下"),
                ("帮我", "帮我不要往上滑"),
                ("详情", "详情等一下"),
                ("不要", "不要翻页"),
                ("保持", "保持不动"),
                ("看", "看，别返回"),
            ):
                self.assertTrue(stale_action(before, after, op))
        r = Request(SimpleNamespace(cart=None), Mock())
        r.inflight = ("选最近的一家", "N")
        r.text = "选第二家，看看价格"
        self.assertFalse(r.dispatch_veto())
        r.text += "，先别滑"
        self.assertTrue(r.dispatch_veto())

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

    def test_start_constraints_are_local_to_a_single_requested_time_and_tag(self):
        text = "看ABC晚上六点之后"
        index = {("17:00", "ABC", "127元起"), ("19:50", "ABC", "99元起")}
        for reply in ("17:00开场，19:31散场", "17:00、19:50", "17:00，19:50已排除"):
            self.assertEqual(outside_start(text, index, reply), "17:00")
        for reply in (
            "17:00→19:31散场（不符，已排除）",
            "排除17:00",
            "17:00散场",
            "结束于17:00",
            "14:30→17:00",
            "19:50",
            "+ 查17:00",
        ):
            self.assertFalse(outside_start(text, index, reply), reply)
        for request in (
            "看XYZ晚上六点之后",
            text + "或者次日",
            text + "或下午四点以前",
            "ABC晚上六点之前",
        ):
            self.assertFalse(outside_start(request, index, "17:00"))

    async def test_outside_rows_cannot_become_planner_facts_but_next_step_survives(
        self,
    ):
        r = Request(SimpleNamespace(cart=None, terra=False), Mock())
        r.text = "看ABC晚上六点之后"
        r.observed_times = {("17:00", "ABC", "127元起"), ("19:30", "ABC", "110元起")}
        r.slow = SimpleNamespace(
            complete_messages=AsyncMock(
                side_effect=[
                    "今晚有17:00场。",
                    "已见17:00。下一步查更晚的时间。",
                    "只有19:30场。",
                ]
            )
        )
        self.assertEqual(await r.plan(), "")
        self.assertEqual(r.guide, "")
        self.assertEqual(await r.plan(), "下一步查更晚的时间。")
        self.assertNotIn(
            "17:00", str([m for m in r.planner_history if m["role"] == "assistant"])
        )
        prefix = str(r.planner_history)
        self.assertEqual(await r.plan(True), "只有19:30场。")
        self.assertEqual(str(r.planner_history[:-2]), prefix)

    async def test_review_can_correct_once_without_issuing_an_action(self):
        import tempfile
        from pathlib import Path

        for second in ("仅19:30", "两场17:00、19:30"):
            with tempfile.TemporaryDirectory() as folder:
                r = Request(SimpleNamespace(cart=None, out=Path(folder)), Mock())
                r.text = "看ABC晚上六点之后"
                r.observed_times = {("17:00", "ABC", "127元起")}
                r.plan = AsyncMock(side_effect=["两场17:00、19:30", second])
                self.assertTrue(await r.answer())
                self.assertEqual(r.plan.await_count, 2)
                self.assertEqual(r.actions, [])
                answer = (Path(folder) / "answer.txt").read_text()
                self.assertNotIn("17:00", answer)
                self.assertIn(
                    "19:30" if second.startswith("仅") else "核对未通过", answer
                )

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

    def test_timeline_coverage_is_evidence_not_a_gesture(self):
        col = [
            (y, 90, t)
            for y, t in zip((610, 700, 800, 905), ("17:00", "18:00", "18:45", "20:00"))
        ]
        self.assertIn("未证明", timeline_extent(col))
        self.assertIn(
            "检查最后一行", timeline_extent([(y - 60, x, t) for y, x, t in col])
        )
        self.assertFalse(timeline_extent(col[:3]))
        self.assertFalse(timeline_extent(col[::-1]))
        self.assertFalse(timeline_extent([(y, 550, t) for y, x, t in col]))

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
        r.emit.assert_any_call("wait_frame_changed")
        self.assertEqual(r.emit.call_args.args, ("wait_update_end",))
        self.assertEqual(r.emit.call_args.kwargs["reason"], "frame")
        dev.act.assert_not_called()

    async def test_revision_already_arrived_is_not_an_idle_gap(self):
        r = Request(SimpleNamespace(cart=None), Mock())
        r.text = "看一下今日排片"
        await r.wait_for_revision(2, "看一下")
        self.assertEqual(r.emit.call_args.args, ("speech_resumed",))
        self.assertEqual(r.emit.call_args.kwargs["reason"], "revision")
        self.assertGreaterEqual(r.emit.call_args.kwargs["elapsed_ms"], 0)

    def test_anchor(self):
        rows = [{"text": "近场", "bounds": [90, 200, 110, 220]}]
        self.assertEqual(
            labeled_target("T 89 198 近场", rows, (1000, 1000)), "T 100 210 近场"
        )
        self.assertFalse(labeled_target("T 89 88 近场", rows, (1000, 1000)))
        self.assertIsNone(touch("T 100 210 选座", (1000, 1000), rows))

    def test_long_title_vertical_miss_stays_in_same_column(self):
        size = (576, 1280)
        word = "某某城市中心店"
        for x, y, box, cy in [
            (201, 291, (22, 344, 322, 370), 279),
            (200, 394, (20, 514, 460, 540), 412),
        ]:
            row = {"text": word, "bounds": box}
            cmd = f"T {x} {y} {word}"
            self.assertEqual(labeled_target(cmd, [row], size), f"T {x} {cy} {word}")
            for other in [
                {"text": word, "bounds": (20, 710, 460, 740)},
                {
                    "text": "另一项",
                    "bounds": (95, round(y * 1.28) - 3, 130, round(y * 1.28) + 3),
                },
            ]:
                self.assertFalse(labeled_target(cmd, [row, other], size))
            self.assertFalse(labeled_target(f"T {x} {y + 64} {word}", [row], size))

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
    def test_recycled_row_cannot_reuse_a_previous_title_location(self):
        old = {"秋日：城市旅行": (6, 610)}
        cmd = "T 260 610 秋日城市旅行"
        rows = [{"text": "夏日的海边", "bounds": (100, 590, 320, 630)}]
        self.assertTrue(displaced_title(cmd, rows, old, (1000, 1000)))
        self.assertFalse(displaced_title(cmd, rows, {}, (1000, 1000)))
        self.assertFalse(displaced_title("T 260 610 详细", rows, old, (1000, 1000)))
        self.assertFalse(
            displaced_title("T 260 610 夏日的海边", rows, old, (1000, 1000))
        )
        rows.append({"text": "3 秋日：城市旅行 IMAX", "bounds": (100, 800, 320, 850)})
        self.assertTrue(displaced_title(cmd, rows, old, (1000, 1000)))
        self.assertFalse(
            displaced_title(cmd.replace("610", "825"), rows, old, (1000, 1000))
        )

    def test_merged_title_boundary_is_not_a_different_row(self):
        rows = [{"text": "3秋日旅行", "bounds": (40, 460, 190, 480)}]
        self.assertFalse(
            displaced_title("T 90 459 秋日旅行", rows, ["秋日旅行"], (1000, 1000))
        )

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

    def test_price_prefix_only_on_the_control_under_the_finger(self):
        from unittest.mock import patch

        from phonedive.speech_run import refine_label

        size = (576, 1280)
        f = SimpleNamespace(image=Image.new("RGB", size))
        row = {"text": "19.9元起 特惠购票", "bounds": [188, 1160, 386, 1186]}
        cmd = "T 500 922 购票"
        with patch("phonedive.speech_run.inspect_screen", return_value=[]) as read:
            line = refine_label(cmd, f, [row], None)
            read.assert_not_called()
            self.assertEqual(line, "T 500 922 19.9元起特惠购票")
            self.assertEqual(
                touch(labeled_target(line, [row], size), size, [row]), "T 288 1180"
            )
            for rows in ([row, row], [dict(row, text="19元起 即刻购票")]):
                self.assertFalse(refine_label(cmd, f, rows, None))
            self.assertFalse(refine_label("T 500 903 购票", f, [row], None))
            self.assertIsNone(touch(cmd, size, [dict(row, text="购票支付")]))
            self.assertIsNone(touch("T 500 958 购票", size, [row]))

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

    def test_closed_sort_selector_does_not_expose_a_hidden_option(self):
        size = (576, 1280)
        rows = [
            {"text": "推荐排序、", "bounds": (178, 454, 268, 474)},
            {"text": "选、Q", "bounds": (463, 454, 548, 474)},
        ]
        self.assertFalse(labeled_target("T 868 384 距离排序", rows, size))
        self.assertFalse(labeled_target("T 868 384 推荐排序", rows, size))
        self.assertEqual(
            labeled_target("T 387 362 推荐排序", rows, size), "T 387 362 推荐排序"
        )
        self.assertIn(
            ("推荐排序", 387, 362), navigation_anchors(Image.new("RGB", size), rows)
        )
        rows.append({"text": "距离排序", "bounds": (114, 584, 222, 615)})
        self.assertTrue(labeled_target("T 292 469 距离排序", rows, size))

    def test_ranked_title_in_other_cards_cannot_validate_a_remote_tap(self):
        size = (576, 1280)
        rows = [
            {"text": "1 以他人之名", "bounds": (28, 370, 126, 390)},
            {"text": "3 以他人之名", "bounds": (310, 455, 408, 477)},
        ]
        self.assertFalse(labeled_target("T 777 929 以他人之名", rows, size))
        self.assertEqual(
            labeled_target("T 134 297 以他人之名", rows, size), "T 134 297 以他人之名"
        )
        anchors = navigation_anchors(Image.new("RGB", size), rows)
        self.assertIn(("以他人之名", 134, 297), anchors)
        self.assertIn(("以他人之名", 623, 364), anchors)
        for label in ("3小时之后", "3D打印", "21世纪", "3.5公里"):
            from phonedive.speech_run import visible_caption

            self.assertEqual(visible_caption(label), label)

    def test_rank_prefix_does_not_invalidate_a_title(self):
        from phonedive.speech_run import refine_label

        f = SimpleNamespace(image=Image.new("RGB", (576, 1280)))
        rows = [{"text": "2一切如你所见", "bounds": [30, 414, 142, 432]}]
        cmd = "T 125 343 一切如你所见"
        self.assertEqual(refine_label(cmd, f, rows, None), cmd)
        more = [{"text": "全部41＞", "bounds": [482, 933, 554, 953]}]
        self.assertIn(("全部41", 899, 737), navigation_anchors(f.image, more))


class ReviewProtocolTests(unittest.IsolatedAsyncioTestCase):
    async def test_read_instruction_in_a_draft_is_returned_to_actor(self):
        for marker in ("+", "＋"):
            r = Request(SimpleNamespace(cart=0), Mock())
            r.plan = AsyncMock(
                return_value="信息不全，需展开核实。"
                + marker
                + "下滑点“演职员”看导演全名。"
            )
            self.assertFalse(await r.answer())
            self.assertEqual(r.handoff, "+下滑点“演职员”看导演全名。")
            self.assertNotIn("result", [c.args[0] for c in r.emit.call_args_list])

    async def test_formats_and_exhausted_review_do_not_reopen_the_phone(self):
        with TemporaryDirectory() as folder:
            r = Request(SimpleNamespace(cart=0, out=Path(folder)), Mock())
            text = "IMAX+杜比影厅。+20元升级。"
            r.plan = AsyncMock(return_value=text)
            self.assertTrue(await r.answer())
            self.assertEqual((Path(folder) / "answer.txt").read_text(), text)
            r.plan = AsyncMock(return_value="待查。+点击详情。")
            self.assertTrue(await r.answer(force=True))
            self.assertIn("未完成", (Path(folder) / "answer.txt").read_text())
            self.assertEqual(r.handoff, "")

    async def test_gap_and_unmarked_followup(self):
        r = Request(SimpleNamespace(cart=None), Mock())
        r.plan = AsyncMock(return_value="导演栏被截断，未核实。下一步：点全部确认。")
        self.assertFalse(await r.answer())
        self.assertEqual(r.handoff, "+点全部确认。")
