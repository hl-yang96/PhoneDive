"""Tests for fast-track v2 instructions, static whitelist, stateless HTTP mode, and guard details."""

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from PIL import Image, ImageDraw

from phonedive.astra import AstraSession
from phonedive.duplex import Frame
from phonedive.guard import compare, compare_detail
from phonedive.native_android import Android, Observation
from phonedive.native_memory import Journal, message, parse_bounded_int
from phonedive.native_session import (
    PIXEL_ACTOR,
    PIXEL_ACTOR_V2,
    Conversation,
    fast_app_whitelist,
)


def _page_with_anchors(size=(576, 1280), banner_color="white"):
    im = Image.new("RGB", size, "white")
    draw = ImageDraw.Draw(im)
    # Small animated banner strip in the middle-right (unrelated to page anchors)
    draw.rectangle((400, 50, 570, 180), fill=banner_color)
    rows = [
        {"text": "伊宁机场取车", "bounds": (20, 200, 220, 240)},
        {"text": "乌鲁木齐还车", "bounds": (350, 300, 550, 340)},
        {"text": "筛选自动燃油", "bounds": (30, 800, 230, 840)},
    ]
    return im, rows


class FastTrackV2PromptAndWhitelistTest(unittest.TestCase):
    def test_v2_prompt_removes_djk_keeps_nps_and_clarifies_fqw(self):
        self.assertLess(len(PIXEL_ACTOR_V2.encode()), len(PIXEL_ACTOR.encode()))
        for removed in ("双击", "J ", "K ", "跳过广告", "宽行"):
            self.assertNotIn(removed, PIXEL_ACTOR_V2)
        for kept in ("T x y", "S x1 y1 x2 y2", "N;", "P;", "B;", "I ", "A ", "V;"):
            self.assertIn(kept, PIXEL_ACTOR_V2)
        self.assertIn("不结束会话", PIXEL_ACTOR_V2)
        self.assertIn("去桌面查看并点击启动", PIXEL_ACTOR_V2)

    def test_static_app_whitelist_intersects_installed_and_supports_override(self):
        names = {
            "ctrip.android.view": "携程",
            "com.Qunar": "去哪儿",
            "com.random.tool": "无关工具",
        }
        res = fast_app_whitelist(names)
        self.assertEqual(res, "携程、去哪儿")
        self.assertNotIn("无关工具", res)
        self.assertEqual(fast_app_whitelist(names, "美团,携程,携程"), "携程")
        self.assertEqual(fast_app_whitelist({}, "携程,去哪儿"), "携程、去哪儿")

    def test_parse_bounded_int_rejects_unicode_and_huge_strings(self):
        self.assertIsNone(parse_bounded_int(None, 1, 16))
        self.assertIsNone(parse_bounded_int("²", 1, 16))
        self.assertIsNone(parse_bounded_int("١", 1, 16))
        self.assertIsNone(parse_bounded_int("9" * 10000, 1, 16))
        self.assertIsNone(parse_bounded_int("0", 1, 16))
        self.assertIsNone(parse_bounded_int("17", 1, 16))
        self.assertEqual(parse_bounded_int(" 8 ", 1, 16), 8)


class FastTrackV2SessionSemanticsTest(unittest.IsolatedAsyncioTestCase):
    def _shot(self):
        im = Image.new("RGB", (576, 1280), "white")
        return Observation(
            Frame(1, 1.0, im, "app/Main"),
            [],
            "携程",
            (("筛选", 100, 100),),
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,a"}},
            wide_rows=((1, "顶部横幅", 500, 100),),
            pixels=(324, 720),
        )

    async def test_disabled_ops_djk_and_omitted_wide_rows(self):
        events = []
        shot = self._shot()
        dev = SimpleNamespace(
            apps="携程、无关应用",
            names={"ctrip.android.view": "携程", "com.other": "无关应用"},
            edge=720,
            observe=AsyncMock(return_value=shot),
            act=AsyncMock(),
        )
        c = Conversation(
            dev, lambda k, **kw: events.append((k, kw)), None, fast_track_v2=True
        )
        c.client = AsyncMock()
        c.last_plan = 1e12
        seen = []
        replies = iter(["D 10 20 foo;", "J 1;", "K;"])
        c.request = AsyncMock(
            side_effect=lambda msgs, lane: (seen.append(str(msgs)), next(replies))[1]
        )
        c.wait = AsyncMock()
        c.update("查租车", True)
        for _ in range(3):
            await c.step()
        dev.act.assert_not_awaited()
        self.assertNotIn("顶部宽行", seen[0])
        self.assertNotIn("无关应用", seen[0])
        self.assertIn("常用白名单应用", seen[0])
        rejs = [kw["rejection"] for k, kw in events if k == "receipt"]
        self.assertEqual(rejs, ["disabled_op", "disabled_op", "disabled_op"])
        self.assertFalse(c.idle)
        await c.close()

    async def test_w_and_q_never_stop_and_only_review_stops_on_f(self):
        events = []
        shot = self._shot()
        dev = SimpleNamespace(
            apps="携程",
            names={"ctrip.android.view": "携程"},
            edge=720,
            observe=AsyncMock(return_value=shot),
            act=AsyncMock(),
        )
        c = Conversation(
            dev, lambda k, **kw: events.append((k, kw)), None, fast_track_v2=True
        )
        c.client = AsyncMock()
        c.last_plan = 1e12
        c.wait = AsyncMock()
        seq = iter(
            ["W;", "Q 需要确认日期;", "F;", "+ 继续查去哪儿", "F;", "= 完成答复"]
        )
        c.request = AsyncMock(side_effect=lambda msgs, lane: next(seq))
        c.update("查携程和去哪儿", True)

        # W -> noop, stays alive, no review call
        await c.step()
        self.assertFalse(c.idle)
        self.assertEqual(sum(1 for k, _ in events if k == "actor_noop"), 1)

        # Q -> emits actor_question, records hint for slow track, stays alive
        await c.step()
        self.assertFalse(c.idle)
        self.assertEqual(sum(1 for k, _ in events if k == "actor_question"), 1)
        self.assertIn("需要确认日期", str(c.mem.log))

        # F -> review returns + continue -> stays alive
        await c.step()
        self.assertFalse(c.idle)
        self.assertEqual(sum(1 for k, _ in events if k == "actor_done_signal"), 1)

        # F -> review returns = final -> stops with stopped_by=planner_review
        await c.step()
        self.assertTrue(c.idle)
        answers = [kw for k, kw in events if k == "answer"]
        self.assertEqual(len(answers), 1)
        self.assertEqual(answers[0]["stopped_by"], "planner_review")
        dev.act.assert_not_awaited()
        await c.close()


class StatelessActorAndContextTest(unittest.IsolatedAsyncioTestCase):
    async def test_journal_stateless_caps_only_actor_and_keeps_slow_track_full(self):
        j = Journal(actor_max_images=2, actor_max_text=4)
        j.add("用户第1句定稿 查携程和去哪儿", {"type": "image_url", "n": 1})
        for n in range(2, 9):
            j.add(f"obs {n}", {"type": "image_url", "n": n})
        j._cut(3)  # moves user sentence into dialogue & anchor outside log
        actor_wire = j.wire("r", True)
        planner_wire = j.wire("r", False)
        actor_imgs = [b["n"] for m in actor_wire[1:] for b in m["content"][1:]]
        planner_imgs = [b["n"] for m in planner_wire[1:] for b in m["content"][1:]]
        self.assertEqual(actor_imgs, [7, 8])
        self.assertIn(1, planner_imgs)
        self.assertIn(8, planner_imgs)
        self.assertIn("查携程和去哪儿", str(actor_wire))

    async def test_astra_actor_stateless_uses_http_while_planner_uses_ws(self):
        events = []
        session = AstraSession(
            "dummy",
            lambda k, **kw: events.append((k, kw)),
            engine="terra",
            actor_stateless=True,
        )
        self.addAsyncCleanup(session.close)
        session.complete_messages = AsyncMock(return_value="T 10 20 按钮;")
        planner_link = session.links["planner"] = AsyncMock()
        planner_link.receive.side_effect = [
            {"type": "response.output_text.delta", "delta": "规划"},
            {
                "type": "response.completed",
                "response": {"id": "p1", "status": "completed"},
            },
        ]
        actor_link = session.links["actor"] = AsyncMock()
        msgs = [
            {"role": "system", "content": "r"},
            message("obs", {"type": "image_url"}),
        ]
        self.assertEqual(
            await session.complete_lane(msgs, 1, "actor", 350), "T 10 20 按钮;"
        )
        session.complete_messages.assert_awaited_once()
        actor_link.send.assert_not_awaited()
        self.assertTrue(any(k == "api_http_fast_request" for k, _ in events))
        self.assertEqual(await session.complete_lane(msgs, 2, "planner", 700), "规划")
        planner_link.send.assert_awaited_once()

    async def test_env_switches_enable_stateless_caps(self):
        with patch.dict(
            "os.environ",
            {
                "PHONEDIVE_FAST_TRACK_V2": "1",
                "PHONEDIVE_ACTOR_MAX_IMAGES": "1",
                "PHONEDIVE_ACTOR_MAX_TEXT": "6",
            },
        ):
            c = Conversation(None, lambda *a, **k: None, None)
        self.assertTrue(c.fast_track_v2)
        self.assertEqual(c.mem.actor_max_images, 1)
        self.assertEqual(c.mem.actor_max_text, 6)
        await c.close()


class VisualGuardDetailAndSwipeTest(unittest.IsolatedAsyncioTestCase):
    def test_compare_detail_categories(self):
        a = Image.new("RGB", (200, 400), "white")
        b_full = Image.new("RGB", (200, 400), "black")
        self.assertEqual(compare_detail(a, b_full)[1], "screen_changed")
        self.assertEqual(compare(a, b_full), "screen changed since observation")

        # Small local tile change (<2.5% total, >=25% in one 1/96 tile).
        b_tile = a.copy()
        ImageDraw.Draw(b_tile).rectangle((0, 0, 24, 30), fill="black")
        self.assertEqual(compare_detail(a, b_tile)[1], "tile_changed")

        # Tiny change only inside target area.
        b_target = a.copy()
        ImageDraw.Draw(b_target).rectangle((98, 198, 102, 202), fill="black")
        self.assertEqual(compare_detail(a, b_target, (100, 200))[1], "target_area")

        self.assertEqual(
            compare_detail(a, Image.new("RGB", (100, 200)))[1], "resolution"
        )

    async def test_swipe_allows_unrelated_banner_change_on_stable_page(self):
        im1, rows = _page_with_anchors(banner_color="white")
        im2, _ = _page_with_anchors(banner_color="black")
        f1 = Frame(1, 1.0, im1, "app/List")
        f2 = Frame(2, 1.2, im2, "app/List")
        shot = Observation(f1, rows, "携程", (), None, pixels=(324, 720))

        class FakeTouch:
            generation = 0
            human = False

            async def gesture(self, *a, **kw):
                return True

        dev = Android(
            SimpleNamespace(_focus_pipe=None, adb=lambda *a: b""),
            SimpleNamespace(latest=lambda: (f2.seq, f2.stamp, f2.image)),
            edge=720,
        )
        dev.touch = FakeTouch()
        dev.capture = AsyncMock(return_value=f2)
        dev.inspect = lambda f: rows
        dev.window = lambda: "app/List"
        from unittest.mock import Mock

        sent = Mock()
        res = await dev.act(shot, "S 160 550 160 250", lambda: True, sent)
        self.assertTrue(res.startswith("已派发"))
        sent.assert_called_once()

    async def test_swipe_ignores_remote_change_and_changed_tap_records_detail(self):
        from unittest.mock import Mock

        im1, rows1 = _page_with_anchors(banner_color="white")
        im2, _ = _page_with_anchors(banner_color="black")
        rows_changed = [{"text": "完全不同的新页面", "bounds": (20, 400, 300, 440)}]
        f1 = Frame(1, 1.0, im1, "app/List")
        f2 = Frame(2, 1.2, im2, "app/List")
        shot = Observation(f1, rows1, "携程", (), None, pixels=(324, 720))
        dev = Android(
            SimpleNamespace(_focus_pipe=None, adb=lambda *a: b""),
            SimpleNamespace(latest=lambda: (f2.seq, f2.stamp, f2.image)),
            edge=720,
        )
        dev.touch = Mock(human=False, page_bounds=(850, 150), gesture=AsyncMock(return_value=True))
        dev.capture = AsyncMock(return_value=f2)
        dev.inspect = lambda f: rows_changed
        sent = Mock()
        res = await dev.act(shot, "S 160 550 160 250", lambda: True, sent)
        self.assertIsNone(dev.last_rejection)
        self.assertTrue(res.startswith("已派发"))
        sent.assert_called_once()
        sent.reset_mock()

        # A tap whose own patch changed still requests a fresh observation.
        res_t = await dev.act(shot, "T 270 60 图标", lambda: True, sent)
        self.assertEqual(dev.last_rejection, "visual")
        self.assertIn(dev.last_rejection_detail, ("flat_target_changed", "weak_or_ambiguous_match", "match_context_changed"))
        self.assertFalse(res_t.startswith("已派发"))
