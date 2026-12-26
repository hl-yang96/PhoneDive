import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from PIL import Image, ImageDraw

from phonedive.duplex import Frame
from phonedive.native_touch import Touch, on_target, point


class TouchTests(unittest.IsolatedAsyncioTestCase):
    async def test_nearby_count_rejects_one_proposal_without_requiring_handoff(self):
        from unittest.mock import AsyncMock

        from phonedive.native_android import Android, Observation

        device = Android(None, Mock(), edge=720)
        f = Frame(1, 1, Image.new("RGB", (576, 1280)), "app")
        metric = {"text": "673点评 · 6116收藏", "bounds": (184, 414, 434, 434)}
        shot = Observation(f, [metric], "app", (), {}, pixels=(324, 720))
        device.capture = AsyncMock(return_value=f)
        device.touch = Mock(human=False, gesture=AsyncMock(return_value=True))
        send = Mock()
        for op in ("T", "L", "D"):
            reason = await device.act(shot, op + " 157 222 详情", lambda: True, send)
            self.assertEqual(device.last_rejection, "metric")
            self.assertIn("未点击", reason)
        for name in ("收藏", "提交订单", "支付"):
            shot.rows = [metric, dict(metric, text=name)]
            reason = await device.act(shot, "T 157 222 详情", lambda: True, send)
            self.assertTrue(reason.startswith("需要接管"))
        send.assert_not_called()
        device.touch.gesture.assert_not_awaited()
        shot.rows = [metric]
        await device.act(shot, "T 150 189 标题", lambda: True, send)
        send.assert_called_once_with(
            "点击 标题",
            gesture={
                "size": f.image.size,
                "start": device.touch.gesture.await_args.args[1],
                "end": None,
            },
        )

    async def test_mouse_preempts_drag_without_late_up(self):
        sock = Mock()
        t = Touch(SimpleNamespace(_control=sock))
        size = (720, 1280)
        job = asyncio.create_task(t.gesture(size, (400, 300), (200, 200)))
        await asyncio.sleep(0)
        t.mouse("down", size, (90, 310))
        self.assertFalse(await job)
        self.assertTrue(t.human)
        t.mouse("move", size, (99, 330))
        t.mouse("up", size, (99, 330))
        self.assertEqual(
            [m.args[0][1] for m in sock.sendall.call_args_list], [0, 1, 0, 2, 1]
        )
        self.assertEqual(point(size, 1000, 1000), (719, 1279))

    def test_manual_wake_sends_wakeup_and_never_toggles_power(self):
        import struct

        sock = Mock()
        touch = Touch(SimpleNamespace(_control=sock))
        touch.key(224)
        with self.assertRaises(ValueError):
            touch.key(26)
        sock.sendall.assert_called_once_with(
            b"".join(struct.pack(">BBIII", 0, a, 224, 0, 0) for a in (0, 1))
        )

    def test_banner_window_target_and_countdown(self):
        im = Image.new("RGB", (400, 800), "white")
        ImageDraw.Draw(im).rectangle((115, 450, 285, 510), fill="black")
        old = Frame(1, 1, im, "app")
        new = im.copy()
        ImageDraw.Draw(new).rectangle((0, 105, 400, 180), fill="blue")
        self.assertTrue(on_target(old, Frame(2, 2, new, "app"), (200, 480)))
        self.assertFalse(on_target(old, Frame(2, 2, new, "app"), (200, 125)))
        self.assertFalse(on_target(old, Frame(2, 2, im, "other"), (200, 480)))
        rows = lambda sec: [{"text": f"跳过{sec}", "bounds": (320, 70, 390, 110)}]
        ImageDraw.Draw(new).rectangle((320, 70, 390, 110), fill="black")
        for sec, expected in [(3, True), (5, False), (None, False)]:
            self.assertEqual(
                on_target(
                    old,
                    Frame(2, 2, new, "app"),
                    (355, 90),
                    prior=rows(4),
                    rows=rows(sec) if sec else [],
                ),
                expected,
            )

    def test_system_prompt_with_application_focus(self):
        from phonedive.native_android import permission_prompt

        def labels(*names):
            return [{"text": value} for value in names]

        self.assertTrue(
            permission_prompt(
                labels("允许“应用”发送通知？", "拒绝且不再询问", "始终允许")
            )
        )
        self.assertTrue(permission_prompt(labels("拒绝", "允许")))
        self.assertFalse(permission_prompt(labels("通知中心", "搜索", "消息")))

    async def test_private_form_can_be_left_without_exporting_it(self):
        from unittest.mock import AsyncMock, patch

        from phonedive.native_android import Android, Handoff

        d = Android(None, None)
        d.tool = "test"
        d.capture = AsyncMock(
            return_value=Frame(1, 1, Image.new("RGB", (200, 400)), "app/.Page")
        )
        d.touch = Mock(human=False)
        rows = [{"text": "订单填写"}, {"text": "驾驶员信息"}]
        with patch("phonedive.native_android.inspect_screen", return_value=rows):
            shot = await d.observe()
            self.assertTrue(shot.private)
            self.assertNotIn("驾驶员", str(shot.image))
            self.assertFalse(shot.rows)
            send = Mock()
            await d.act(shot, "T 140 250 选择", lambda: True, send)
            send.assert_not_called()
            await d.act(shot, "B", lambda: True, send)
            send.assert_called_once_with("返回")
            rows.append({"text": "安全验证"})
            with self.assertRaises(Handoff):
                await d.observe()

    async def test_refresh_tracks_a_new_frame_not_asr_ticks(self):
        from unittest.mock import patch

        from phonedive.native_android import Android, Observation

        a = Image.new("RGB", (100, 200), "white")
        b = Image.new("RGB", (100, 200), "black")
        v = Mock()
        v.latest.side_effect = [(1, 0, a), (2, 0, b), (3, 0, b)]
        d = Android(None, v)
        shot = Observation(Frame(1, 0, a, "app"), [], "app", (), {})
        with patch(
            "phonedive.native_android.time", Mock(monotonic=Mock(return_value=0.2))
        ):
            await d.refreshed(shot, 0)
        self.assertEqual(v.latest.call_count, 3)

    async def test_back_rechecks_window_without_requiring_ocr_anchors(self):
        from unittest.mock import AsyncMock

        from phonedive.native_android import Android, Observation

        a, b, c = [
            Frame(i, i, Image.new("RGB", (500, 1000), color), "app/page")
            for i, color in enumerate(("white", "blue", "black"))
        ]
        labels = [
            {"text": str(i) + "控件", "bounds": (x, y, x + 40, y + 30)}
            for i, (x, y) in enumerate([(40, 420), (410, 810), (200, 710)])
        ]
        left = [
            {**s, "bounds": (30, s["bounds"][1], 70, s["bounds"][3])} for s in labels
        ]
        for prior, now, win, op, applied in [
            (labels, labels, "app/page", "B", True),
            (labels, labels, "app/other", "B", False),
            (labels, labels, "app/page", "T 501 442 浏览", False),
            (labels, labels[:2], "app/page", "B", True),
            (left, left, "app/page", "B", True),
            (labels, labels + labels, "app/page", "B", True),
        ]:
            d = Android(None, None)
            d.capture = AsyncMock(side_effect=[b, c])
            d.inspect = Mock(return_value=now)
            d.window = Mock(return_value=win)
            d.touch = Mock(human=False)
            shot = Observation(a, prior, "app", (), {})
            send = Mock()
            await d.act(shot, op, lambda: True, send)
            self.assertEqual(send.called, applied)
            self.assertEqual(d.touch.key.called, applied)

    async def test_navigation_without_coordinates_ignores_video_but_not_handoff(self):
        from unittest.mock import AsyncMock

        from phonedive.native_android import Android, Handoff, Observation

        old = Frame(1, 1, Image.new("RGB", (500, 1000), "black"), "app/page")
        frame = Frame(2, 2, Image.new("RGB", (500, 1000), "white"), "app/page")
        shot = Observation(old, [], "app", (), {})
        for op in ("A 目标", "H", "R"):
            phone = Mock()
            phone.adb.return_value = b"com.example/.Main"
            d = Android(phone, None)
            d.names = {"com.example": "目标"}
            d.capture = AsyncMock(return_value=frame)
            d.window = Mock(return_value="app/page")
            d.inspect = Mock(return_value=[])
            d.touch = Mock(human=False)
            send = Mock()
            await d.act(shot, op, lambda: True, send)
            send.assert_called_once()
            if op.startswith("A"):
                self.assertIn("start", phone.adb.call_args.args)
            else:
                d.touch.key.assert_called_once()
            send.reset_mock()
            d.window.return_value = "other/page"
            await d.act(shot, op, lambda: True, send)
            d.window.return_value = "app/page"
            d.inspect.side_effect = lambda frame, d=d: setattr(d.touch, "human", True)
            await d.act(shot, op, lambda: True, send)
            d.touch.human = False
            d.inspect.side_effect = Handoff("验证")
            with self.assertRaises(Handoff):
                await d.act(shot, op, lambda: True, send)
            send.assert_not_called()

    async def test_fixed_control_uses_local_pixels_through_dispatch(self):
        from unittest.mock import AsyncMock

        from phonedive.native_android import Android, Observation

        page = Image.new("RGB", (500, 1000), "white")
        old = Frame(1, 1, page, "app/page")
        video = page.copy()
        ImageDraw.Draw(video).rectangle((0, 0, 500, 405), fill="black")
        changed = video.copy()
        ImageDraw.Draw(changed).rectangle((390, 780, 480, 850), fill="red")
        mid = Frame(2, 2, video, old.window)
        rows = [
            {"text": name, "bounds": (x, y, x + 70, y + 40)}
            for name, x, y in [
                ("筛选信息", 40, 530),
                ("查看详情", 400, 790),
                ("周末优惠", 240, 680),
            ]
        ]
        for end, labels, expected in [
            (video, rows, True),
            (changed, rows, False),
            (video, rows[:2], True),
        ]:
            d = Android(None, None)
            d.touch = Mock(human=False, gesture=AsyncMock(return_value=True))
            d.capture = AsyncMock(side_effect=[mid, Frame(3, 3, end, old.window)])
            d.inspect = Mock(return_value=labels)
            send = Mock()
            await d.act(
                Observation(old, rows, "app", (), {}),
                "T 870 810 查看详情",
                lambda: True,
                send,
            )
            self.assertEqual(send.called, expected)

    async def test_local_icon_ignores_ocr_count_but_rechecks_final_pixels(self):
        from unittest.mock import AsyncMock

        from phonedive.native_android import Android, Observation
        from phonedive.native_touch import static_control

        base = Image.new("RGB", (500, 1000), "white")
        ImageDraw.Draw(base).rectangle((236, 469, 262, 523), fill="blue")
        prior = [
            {"text": "示例标题", "bounds": (205, 500, 295, 524)},
            {"text": "其他栏目", "bounds": (15, 130, 85, 165)},
            {"text": "更多选项", "bounds": (410, 740, 488, 780)},
        ]
        changed = base.copy()
        ImageDraw.Draw(changed).rectangle((30, 350, 140, 620), fill="black")
        replacement = changed.copy()
        ImageDraw.Draw(replacement).rectangle((223, 486, 270, 525), fill="red")
        old = Frame(1, 1, base, "app/page")
        mid = Frame(2, 2, changed, old.window)
        self.assertFalse(static_control(old, mid, (250, 512), prior))
        for y, rows, end, window, expected in [
            (490, prior, changed, old.window, True),
            (512, prior, changed, old.window, True),
            (476, prior, changed, old.window, True),
            (490, prior[:1], changed, old.window, True),
            (
                490,
                prior + [dict(prior[0], bounds=(10, 800, 95, 825))],
                changed,
                old.window,
                True,
            ),
            (
                490,
                [dict(prior[0], text="替换标题"), *prior[1:]],
                changed,
                old.window,
                True,
            ),
            (512, prior, replacement, old.window, False),
            (490, prior, changed, "app/other", False),
        ]:
            with self.subTest(y=y, count=len(rows), window=window, expected=expected):
                d = Android(None, None)
                d.capture = AsyncMock(side_effect=[mid, Frame(3, 3, end, window)])
                d.inspect = Mock(return_value=rows)
                d.touch = Mock(human=False, gesture=AsyncMock(return_value=True))
                sent = Mock()
                await d.act(
                    Observation(old, prior, "app", (), {}, pixels=base.size),
                    f"T 250 {y} 示例标题",
                    lambda: True,
                    sent,
                )
                self.assertEqual(sent.called, expected)
                if expected:
                    self.assertEqual(
                        sent.call_args.kwargs["gesture"]["start"], (250, y)
                    )
                else:
                    d.touch.gesture.assert_not_awaited()


class SearchInputTests(unittest.IsolatedAsyncioTestCase):
    IME = b"""  mInputShown=false
  mActive=true mRestartOnNextWindowFocus=false
  mServedView=android.EditText{a01 V}
  mNextServedView=android.EditText{a01 V}
  mServedConnecting=false
  mCurrentEditorInfo:
    inputType=0x1 imeOptions=0x3 privateImeOptions=null
    packageName=sample.app
  mServedInputConnection=RemoteInputConnectionImpl{mDeactivateRequested=false mServedView=android.EditText{a01 V}}
"""

    def test_hidden_search_requires_live_editor_for_foreground_app(self):
        from phonedive.native_android import focused_search

        win = "abc u0 sample.app/.Page"
        self.assertTrue(focused_search(self.IME, win))
        self.assertIsNone(focused_search(self.IME, "other/.Page"))
        for old, new in [
            (b"inputType=0x1", b"inputType=0x81"),
            (b"imeOptions=0x3", b"imeOptions=0x4"),
            (b"mActive=true", b"mActive=false"),
            (b"mDeactivateRequested=false", b"mDeactivateRequested=true"),
            (b"mServedConnecting=false", b"mServedConnecting=true"),
            (
                b"mNextServedView=android.EditText{a01",
                b"mNextServedView=android.EditText{a02",
            ),
            (b"mCurrentEditorInfo:", b"history:"),
        ]:
            with self.subTest(old=old):
                self.assertIsNone(focused_search(self.IME.replace(old, new), win))
        self.assertIsNone(focused_search(self.IME * 2, win))

    async def test_hidden_editor_is_rechecked_after_clipboard(self):
        from unittest.mock import AsyncMock

        from phonedive.native_android import Android

        shot = SimpleNamespace(
            frame=Frame(1, 1, Image.new("RGB", (100, 200)), "sample.app/.Page"),
            rows=[],
            private=False,
        )
        for change in (False, True):
            phone = Mock()
            phone.adb.side_effect = [
                self.IME,
                self.IME.replace(b"a01", b"b02") if change else self.IME,
            ]
            d = Android(phone, Mock())
            d.capture = AsyncMock(return_value=shot.frame)
            sent = Mock()
            await d.act(shot, "I 1999", lambda: True, sent)
            self.assertEqual(sent.called, not change)
            self.assertEqual(d.last_rejection, "editor" if change else None)
            if change:
                d.v.edit_shortcut.assert_not_called()
            else:
                d.v.edit_shortcut.assert_called_once_with("paste")


class RowTests(unittest.IsolatedAsyncioTestCase):
    def test_wide_rows_skip_private_and_absent_pixels(self):
        from phonedive.native_android import wide_rows

        image = Image.new("RGB", (400, 800))
        rows = [
            {"text": "名称（另一版）", "bounds": (30, 50, 300, 90)},
            {"text": "账号12345678", "bounds": (30, 50, 300, 90)},
            {"text": "下方内容", "bounds": (50, 400, 300, 450)},
        ]
        self.assertEqual(wide_rows(image, rows), ((1, "名称（另一版）", 412, 88),))
        image.info["phonedive_hidden"] = True
        self.assertEqual(wide_rows(image, rows), ())

    async def test_reference_uses_same_tap_and_window_guard(self):
        from unittest.mock import AsyncMock

        from phonedive.native_android import Android, Observation, wide_rows

        image = Image.new("RGB", (400, 800))
        rows = [{"text": "查找想看的内容", "bounds": (40, 50, 320, 90)}]
        shot = Observation(
            Frame(1, 1, image, "a"),
            rows,
            "app",
            (),
            {},
            wide_rows=wide_rows(image, rows),
        )
        d = Android(None, None)
        d.capture = AsyncMock(return_value=Frame(2, 2, image, "b"))
        d.touch = SimpleNamespace(human=False, generation=0, gesture=AsyncMock(return_value=True))
        sent = Mock()
        for cmd in ["J 0", "J 2", "J 1\nB", "J 1 T", "J 1"]:
            await d.act(shot, cmd, lambda: True, sent)
        sent.assert_not_called()
        self.assertEqual(d.last_rejection, "window")
        d.capture.return_value = shot.frame
        await d.act(shot, "J 1", lambda: True, sent)
        sent.assert_called_once()
        self.assertEqual(d.touch.gesture.await_args.args[1], (180, 70))

    async def test_native_pixels_and_row_references_share_one_frame(self):
        from unittest.mock import AsyncMock

        from phonedive.native_android import Android, Observation, model_size

        self.assertEqual(model_size((1280, 576), 720), (720, 324))
        frame = Frame(1, 1, Image.new("RGB", (576, 1280)), "app/main")
        shot = Observation(
            frame,
            [{"text": "暗战", "bounds": (100, 1020, 400, 1190)}],
            "app",
            (),
            {},
            wide_rows=((1, "搜索", 500, 100),),
            pixels=(324, 720),
        )
        d = Android(None, None)
        d.capture = AsyncMock(return_value=frame)
        d.touch = SimpleNamespace(human=False, generation=0, gesture=AsyncMock(return_value=True))
        sent = Mock()
        for raw in ("T 324 30 名称", "S 0 0 323 720", "T -1 5 名称"):
            await d.act(shot, raw, lambda: True, sent)
        sent.assert_not_called()
        for raw, pos, end in [
            ("T 130 632 暗战", (231, 1124), None),
            ("S 0 0 323 719", (0, 0), (575, 1279)),
            ("J 1", (288, 128), None),
        ]:
            await d.act(shot, raw, lambda: True, sent)
            self.assertEqual(d.touch.gesture.await_args.args[1:], (pos, end))
            self.assertEqual(
                sent.call_args.kwargs["gesture"],
                {"size": (576, 1280), "start": pos, "end": end},
            )

    def test_downsampling_is_after_redaction_and_keeps_source(self):
        import base64
        import io

        from phonedive.speech_run import image_block

        image = Image.new("RGB", (576, 1280), "black")
        image.info["phonedive_hidden"] = [(0.7, 0.9)]
        data = image_block(
            Frame(1, 1, image, "app"),
            [{"text": "123456789", "bounds": (0, 0, 320, 320)}],
            size=(324, 720),
        )
        with Image.open(
            io.BytesIO(base64.b64decode(data["image_url"]["url"].split(",")[1]))
        ) as decoded:
            self.assertEqual(decoded.size, (324, 720))
            self.assertGreater(decoded.getpixel((100, 100))[0], 245)
            self.assertGreater(decoded.getpixel((100, 580))[0], 245)
            self.assertLess(decoded.getpixel((100, 360))[0], 10)
        self.assertEqual(image.getpixel((100, 100)), (0, 0, 0))

    async def test_small_change_at_tap_must_settle_after_dispatch(self):
        from unittest.mock import patch

        from phonedive.native_android import Android, Observation

        a = Image.new("RGB", (576, 1280), "white")
        b = a.copy()
        ImageDraw.Draw(b).rectangle((101, 101, 130, 130), fill="black")
        unrelated = a.copy()
        ImageDraw.Draw(unrelated).rectangle((401, 201, 430, 230), fill="black")
        v = Mock()
        v.latest.side_effect = [
            (2, 0.9, b),
            (3, 1.1, unrelated),
            (4, 1.2, unrelated),
            (5, 1.3, b),
            (6, 1.4, b),
        ]
        d = Android(None, v)
        d.tap_region = (90, 90, 160, 160)
        with patch(
            "phonedive.native_android.time", Mock(monotonic=Mock(return_value=1.41))
        ):
            await d.refreshed(Observation(Frame(1, 0, a, "app"), [], "app", (), {}), 1)
        self.assertEqual(v.latest.call_count, 5)
        self.assertIsNone(d.tap_region)

    async def test_replace_frame_during_audit_once_and_recheck_protection(self):
        from unittest.mock import AsyncMock

        from phonedive.native_android import Android, Handoff

        im = Image.new("RGB", (200, 400), "white")
        changed = Image.new("RGB", im.size, "black")
        delivered = Frame(2, 2, changed, "app/.New")
        video = Mock()
        video.latest.return_value = (2, 2, changed)
        d = Android(None, video, edge=720)
        d.tool = "test"
        old = Frame(1, 1, im, "app/.Old")
        d.capture = AsyncMock(side_effect=[old, delivered])
        d.inspect = Mock(side_effect=[[], []])
        shot = await d.observe()
        self.assertIs(shot.frame, delivered)
        self.assertEqual(d.inspect.call_count, 2)
        d.capture = AsyncMock(
            side_effect=[old, Frame(3, 3, changed, "com.android.systemui/.Lock")]
        )
        d.inspect = Mock(return_value=[])
        with self.assertRaises(Handoff):
            await d.observe()
        d.inspect.assert_called_once()

    async def test_replacement_after_a_second_sheet_move_is_checked_and_bounded(self):
        from unittest.mock import AsyncMock

        from phonedive.native_android import Android, Handoff, broad_motion

        page = Image.new("RGB", (360, 800), "white")
        for y in range(80, 730, 32):
            ImageDraw.Draw(page).rectangle((30, y, 240, y + 8), fill="black")
        banner = page.copy()
        ImageDraw.Draw(banner).rectangle((0, 160, 360, 280), fill="blue")
        self.assertFalse(broad_motion(page, banner))
        moved = page.copy()
        moved.paste(page, (0, 12))
        self.assertTrue(broad_motion(page, moved))
        for active, blocked in [(True, False), (True, True), (False, False)]:
            d = Android(None, Mock())
            d.tool = "test"
            frames = [
                Frame(1, 1, banner, "app"),
                Frame(2, 2, page, "app"),
                Frame(3, 3, moved, "app"),
            ]
            d.v.latest.return_value = (3, 3, moved)
            d.capture = AsyncMock(side_effect=frames)
            d.inspect = Mock(side_effect=[[], [], Handoff("权限") if blocked else []])
            d.loading_until = float("inf") if active else 0
            if blocked:
                with self.assertRaises(Handoff):
                    await d.observe()
                self.assertIsNone(d.audit)
            else:
                self.assertIs((await d.observe()).frame, frames[2 if active else 1])
            self.assertEqual(d.inspect.call_count, 3 if active else 2)

    async def test_sparse_skeleton_wait_is_bounded_and_skippable(self):
        import time
        from unittest.mock import AsyncMock, patch

        from phonedive.native_android import Android, sparse_loading

        im = Image.new("RGB", (144, 288), "white")
        self.assertTrue(sparse_loading(im))
        editor = im.copy()
        ImageDraw.Draw(editor).rectangle((10, 15, 65, 20), fill="black")
        self.assertFalse(sparse_loading(editor))
        for y in range(32, 256, 16):
            ImageDraw.Draw(im).rectangle((12, y, 105, y + 4), fill=(234, 234, 234))
        self.assertTrue(sparse_loading(im))
        populated = im.copy()
        ImageDraw.Draw(populated).rectangle((12, 40, 130, 90), fill="black")
        self.assertFalse(sparse_loading(populated))
        d = Android(None, Mock())
        d.tool = "test"
        old = Frame(1, 1, im, "app/.Old")
        d.capture = AsyncMock(return_value=old)
        d.inspect = Mock(return_value=[])
        d.v.latest.return_value = (2, 2, im)
        self.assertFalse(d.advanced(old))
        d.loading_until = time.monotonic() + 0.02
        shot = await asyncio.wait_for(d.observe(), 1)
        self.assertIs(shot.frame, old)
        self.assertEqual(d.loading_until, 0)
        d.loading_until = time.monotonic() + 1
        with patch(
            "phonedive.native_android.asyncio.sleep",
            side_effect=lambda _: setattr(d.touch, "human", True),
        ):
            self.assertIsNone(await d.observe())

    def test_middle_control_between_two_moving_panels(self):
        from phonedive.native_touch import static_control

        im = Image.new("RGB", (400, 800), "white")
        ImageDraw.Draw(im).rectangle((40, 375, 360, 425), fill="blue")
        old = Frame(1, 1, im, "app")
        now = im.copy()
        draw = ImageDraw.Draw(now)
        draw.rectangle((0, 0, 400, 220), fill="red")
        draw.rectangle((0, 520, 400, 800), fill="green")
        cur = Frame(2, 2, now, "app")
        rows = [{"text": "查询", "bounds": (176, 386, 224, 414)}]
        pos = (200, 400)
        self.assertFalse(on_target(old, cur, pos))
        self.assertTrue(static_control(old, cur, pos, rows, prior=rows))
        self.assertFalse(static_control(old, cur, pos, rows, prior=[]))
        self.assertFalse(
            static_control(old, cur, pos, [dict(rows[0], text="确认")], prior=rows)
        )
        self.assertFalse(static_control(old, cur, (240, 400), rows))
        self.assertFalse(static_control(old, Frame(2, 2, now, "other"), pos, rows))
        draw.rectangle((40, 330, 140, 365), fill="black")
        self.assertFalse(static_control(old, cur, pos, rows))

    async def test_loading_can_transition_twice_within_one_deadline(self):
        import time
        from unittest.mock import AsyncMock

        from phonedive.native_android import Android, sparse_loading

        blank = Image.new("RGB", (144, 288), "white")
        draw = ImageDraw.Draw(blank)
        draw.rectangle((0, 0, 143, 12), fill="black")
        draw.rectangle((0, 273, 143, 287), fill="black")
        self.assertTrue(sparse_loading(blank))
        d = Android(None, Mock())
        d.tool = "test"
        ready = Image.new("RGB", blank.size, "blue")
        frames = [
            Frame(i, i, pic, "app") for i, pic in enumerate((blank, blank, ready))
        ]
        d.capture = AsyncMock(side_effect=frames)
        d.inspect = Mock(return_value=[])
        d.advanced = Mock(side_effect=[True, True, False])
        d.loading_until = time.monotonic() + 0.5
        self.assertIs((await d.observe()).frame, frames[-1])
        d.inspect.assert_called_once_with(frames[-1])
        self.assertEqual(d.loading_until, 0)

    async def test_replacement_skeleton_does_not_skip_original_deadline(self):
        import time
        from unittest.mock import AsyncMock

        from phonedive.native_android import Android, sparse_loading

        first = Image.new("RGB", (144, 288), "blue")
        skeleton = Image.new("RGB", first.size, "white")
        draw = ImageDraw.Draw(skeleton)
        draw.rectangle((10, 26, 110, 37), fill="black")
        for y in range(90, 237, 16):
            draw.rectangle((12, y, 105, y + 4), fill=(234, 234, 234))
        self.assertTrue(sparse_loading(skeleton))
        ready = skeleton.copy()
        ImageDraw.Draw(ready).rectangle((55, 124, 98, 126), fill="black")
        self.assertFalse(sparse_loading(ready))
        frames = [Frame(i, i, p, "app") for i, p in enumerate((first, skeleton, ready))]
        for active in (True, False):
            d = Android(None, Mock())
            d.tool = "test"
            d.inspect = Mock(return_value=[])
            d.capture = AsyncMock(side_effect=frames)
            d.advanced = Mock(return_value=True)
            d.v.latest.return_value = (2, 2, ready)
            d.loading_until = time.monotonic() + (0.5 if active else -1)
            shot = await d.observe()
            self.assertIs(shot.frame, frames[2 if active else 1])
            self.assertEqual(d.inspect.call_count, 2)
            self.assertEqual(d.loading_until, 0)

    def test_stable_tab_above_repainting_list(self):
        from phonedive.native_touch import static_control

        a = Image.new("RGB", (400, 800), "white")
        ImageDraw.Draw(a).rectangle((91, 111, 118, 130), fill="blue")
        b = a.copy()
        ImageDraw.Draw(b).rectangle((0, 240, 399, 620), fill="gray")
        rows = [{"text": "分类", "bounds": (91, 111, 118, 130)}]
        old, now = Frame(1, 1, a, "app"), Frame(2, 2, b, "app")
        self.assertTrue(static_control(old, now, (103, 120), rows, prior=rows))
        ImageDraw.Draw(b).rectangle((80, 106, 138, 139), fill="red")
        self.assertFalse(static_control(old, now, (103, 120), rows, prior=rows))

    async def test_icon_strip_accepts_content_load_only_at_original_icon(self):
        from unittest.mock import AsyncMock

        from phonedive.native_android import Android, Handoff, Observation
        from phonedive.native_touch import static_control

        base = Image.new("RGB", (576, 1280), "white")
        draw = ImageDraw.Draw(base)
        labels = [
            {"text": name, "bounds": (x - 22, 1192, x + 22, 1208)}
            for x, name in [(56, "首页"), (172, "图书馆"), (286, "小组"), (402, "市集")]
        ]
        for row in labels:
            x = row["bounds"][0] + 22
            draw.ellipse((x - 14, 1156, x + 14, 1184), outline="blue", width=3)
            draw.rectangle(row["bounds"], fill="black")
        labels.extend(
            [
                {"text": "新闻中心", "bounds": (40, 190, 140, 220)},
                {"text": "近期活动", "bounds": (428, 280, 510, 310)},
                {"text": "事件说明", "bounds": (50, 815, 185, 850)},
            ]
        )
        now = base.copy()
        ImageDraw.Draw(now).rectangle((0, 870, 575, 1142), fill="gray")
        old = Frame(1, 1, base, "app/page")
        cur = Frame(2, 2, now, old.window)
        final = now.copy()
        ImageDraw.Draw(final).rectangle((155, 1157, 190, 1180), fill="red")
        self.assertFalse(static_control(old, cur, (172, 1170), labels))
        self.assertFalse(
            static_control(
                old,
                cur,
                (183, 1170),
                labels,
                local=True,
                prior=[
                    dict(row, text="不同") if row is labels[0] else row
                    for row in labels
                ],
            )
        )
        for current, last, expected in [
            (labels, now, True),
            (labels, final, False),
            (labels[2:], now, True),
            (labels + [dict(labels[1], bounds=(80, 850, 120, 870))], now, True),
            ([dict(labels[0], text="新栏目"), *labels[1:]], now, True),
            (labels[:4], now, True),
        ]:
            device = Android(None, None)
            device.touch = Mock(human=False, gesture=AsyncMock(return_value=True))
            device.capture = AsyncMock(side_effect=[cur, Frame(3, 3, last, old.window)])
            device.inspect = Mock(return_value=current)
            send = Mock()
            shot = Observation(old, labels, "app", (), {}, pixels=base.size)
            await device.act(shot, "T 172 1170 图书馆", lambda: True, send)
            self.assertEqual(send.called, expected)
            if expected:
                self.assertEqual(send.call_args.kwargs["gesture"]["start"], (172, 1170))
        device.capture = AsyncMock(return_value=cur)
        device.inspect = Mock(side_effect=AssertionError("unchanged pixels need no OCR"))
        send.reset_mock()
        await device.act(shot, "T 172 1170 图书馆", lambda: True, send)
        send.assert_called_once()
        device.inspect.assert_not_called()

    async def test_decoder_quiet_period_overlaps_existing_refresh_poll(self):
        from unittest.mock import patch

        from phonedive.native_android import Android, Observation

        old = Image.new("RGB", (100, 200), "white")
        new = Image.new("RGB", old.size, "black")
        later = Image.new("RGB", old.size, "red")
        shot = Observation(Frame(1, 0.5, old, "app"), [], "app", (), {})

        async def run(moving):
            now = 1.0

            async def tick(dt):
                nonlocal now
                now += dt

            def get():
                if now < 1.085:
                    return 1, 0.5, old
                if moving and now >= 1.14:
                    return 3, 1.14, later
                return 2, 1.085, new

            d = Android(None, Mock())
            d.v.latest.side_effect = get
            with (
                patch("phonedive.native_android.time", Mock(monotonic=lambda: now)),
                patch("phonedive.native_android.asyncio.sleep", tick),
            ):
                await d.refreshed(shot, 1)
            self.assertAlmostEqual(now, 1.20 if moving else 1.145)

        await run(False)
        await run(True)

    def test_centered_progress_and_faint_lines_are_not_search_editors(self):
        from phonedive.native_android import sparse_loading

        editor = Image.new("L", (144, 288), 250)
        ImageDraw.Draw(editor).rectangle((10, 16, 100, 22), fill=95)
        self.assertFalse(sparse_loading(editor))
        spinner = editor.copy()
        draw = ImageDraw.Draw(spinner)
        draw.ellipse((67, 132, 76, 141), outline=145)
        self.assertFalse(sparse_loading(spinner))
        draw.rectangle((56, 147, 86, 149), fill=160)
        self.assertTrue(sparse_loading(spinner))
        draw.rectangle((9, 93, 29, 101), fill=90)
        self.assertFalse(sparse_loading(spinner))

        sheet = Image.new("L", editor.size, 242)
        draw = ImageDraw.Draw(sheet)
        draw.rectangle((20, 33, 103, 48), fill=60)
        for y in range(86, 167, 12):
            draw.rectangle((12, y, 115, y + 2), fill=231)
        self.assertTrue(sparse_loading(sheet))
        draw.rectangle((20, 105, 78, 113), fill=105)
        self.assertFalse(sparse_loading(sheet))

    async def test_centered_load_rechecks_actual_focus_before_using_result(self):
        import time
        from unittest.mock import AsyncMock

        from phonedive.native_android import Android, Handoff

        d = Android(None, Mock())
        d.tool = "test"
        loading = Image.new("RGB", (144, 288), "white")
        draw = ImageDraw.Draw(loading)
        draw.ellipse((67, 132, 76, 141), outline="gray")
        draw.rectangle((56, 147, 86, 149), fill="gray")
        protected = Frame(
            2,
            2,
            Image.new("RGB", loading.size, "blue"),
            "com.android.permissioncontroller/.Dialog",
        )
        d.capture = AsyncMock(side_effect=[Frame(1, 1, loading, "app"), protected])
        d.inspect = Mock(return_value=[])
        d.loading_until = time.monotonic() + 0.9
        d.v.latest.return_value = (2, 2, protected.image)
        with self.assertRaises(Handoff):
            await d.observe()
        self.assertIsNone(d.audit)
        d.inspect.assert_not_called()
        self.assertEqual(d.capture.await_count, 2)
