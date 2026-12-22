import asyncio
import runpy
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from PIL import Image, ImageDraw

from phonedive.duplex import Frame, RepeatGuard, run, search_cycle
from phonedive.studio import Console, loading_app
from phonedive.tracks import Tracks
from phonedive.voice import target


def screen(window="demo.app/Main"):
    return Frame(1, time.monotonic(), Image.new("RGB", (300, 600), "white"), window)


class GuardTest(unittest.IsolatedAsyncioTestCase):
    def test_empty_search_cycle(self):
        one = [
            ("I 重复 词", ""),
            ("T 112 215", ""),
            ("B", ""),
            ("W", ""),
            ("T 81 56", ""),
        ]
        self.assertFalse(search_cycle(one, "I 重复词"))
        self.assertTrue(search_cycle(one + one, "I 重复词"))
        self.assertFalse(search_cycle(one + one, "I 重复"))
        self.assertFalse(search_cycle(one + [("A 1", "")] + one, "I 重复词"))
        self.assertFalse(search_cycle(one + one + [("B", "new info")], "I 重复词"))
        self.assertFalse(search_cycle(one + one, "T 112 215"))

    def test_stale_tap_and_real_page_change(self):
        g = RepeatGuard()
        g.commit(screen(), "T 90 120")
        g.commit(screen(), "W")
        self.assertTrue(g.blocks(screen(), "T 91 124"))
        self.assertFalse(g.blocks(screen(), "T 50 50"))
        self.assertFalse(g.blocks(screen("demo.app/Details"), "T 90 120"))
        f = screen()
        ImageDraw.Draw(f.image).rectangle((0, 400, 299, 423), "red")
        self.assertTrue(g.blocks(f, "T 90 120"))
        ImageDraw.Draw(f.image).rectangle((0, 0, 299, 488), "black")
        self.assertFalse(g.blocks(f, "T 90 120"))

    async def test_repeated_contact_never_reaches_phone(self):
        for op in ("T 90 120", "N", "P", "B", "I 电影院", "A 1"):
            dev = Mock()
            dev.observe = AsyncMock(side_effect=lambda _: screen())
            dev.latest = screen
            dev.settle = AsyncMock()
            dev.act = AsyncMock(return_value=True)

            async def plan(*args, op=op):
                yield op + ";"

            events = []
            res = await run(
                dev,
                plan,
                "duplex",
                6,
                lambda name, events=events, **kw: events.append(name),
            )
            self.assertTrue(res.startswith("X "))
            self.assertEqual(events.count("repeat_block"), 2)
            dev.act.assert_awaited_once()

    def test_planner_only_override(self):
        t = Tracks(None, "fast", "task", None, None, planner_model="slow")
        self.assertEqual(t.strategy.model, "slow")
        self.assertEqual(
            Tracks(None, "fast", "task", None, None).strategy.model, "fast"
        )

    def test_launch_ad(self):
        self.assertTrue(
            loading_app(screen("app/HotLauchAdActivity"), [{"text": "影片"}])
        )
        self.assertTrue(loading_app(screen(), [{"text": "4 秒跳过"}]))


class VoiceTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.c = Console(
            Mock(package="com.douban.frodo"), None, None, None, "com.sankuai.movie"
        )
        self.c.ready = True
        self.c.voice = Mock()
        self.c.execute = AsyncMock()
        self.record = []

        async def switch(pkg):
            self.record.append("open")
            self.c.p.package = pkg

        self.c.open_app = AsyncMock(side_effect=switch)

        async def choose(text, mode):
            await self.c.open_app("com.sankuai.movie")
            return True

        self.c.propose_launch = AsyncMock(side_effect=choose)

    def test_scope(self):
        for s in (
            "不要打开猫眼",
            "打开美团",
            "打开猫眼石",
            "先不要打开豆瓣",
            "打开猫眼然后取消",
        ):
            self.assertIsNone(target(s, self.c.apps))

    async def play(self, words, held=False, early=True):
        async def stream(*args):
            for n, w in enumerate(words):
                self.record.append(w)
                yield ("final" if n == len(words) - 1 else "partial", w, n)
                await asyncio.sleep(0)

        self.c.voice.listen = stream
        await self.c.bridge("voice", "api", True, held, early)
        await self.c.task

    async def test_only_open_then_execute_final_once(self):
        await self.play(["打开猫眼", "打开猫眼查", "打开猫眼查电影"])
        self.assertEqual(
            self.record, ["打开猫眼", "打开猫眼查", "open", "打开猫眼查电影"]
        )
        self.c.open_app.assert_awaited_once()
        self.c.execute.assert_awaited_once_with("打开猫眼查电影", "api", True)

    async def test_dictation_descriptive_route_without_literal_name(self):
        await self.play(
            [
                "打开能查附近",
                "打开能查附近影讯的软件",
                "打开能查附近影讯的软件，查一下排片",
            ]
        )
        self.c.propose_launch.assert_awaited_once_with("打开能查附近影讯的软件", "api")
        self.c.execute.assert_awaited_once_with(
            "打开能查附近影讯的软件，查一下排片", "api", True
        )

    async def test_purpose_only_query_routes_through_model_on_stable_prefix(self):
        await self.play(
            ["查一下明天下午", "查一下明天下午的电影", "查一下明天下午的电影票价"]
        )
        self.c.propose_launch.assert_awaited_once_with("查一下明天下午的电影", "api")
        self.c.execute.assert_awaited_once_with("查一下明天下午的电影票价", "api", True)

    async def test_dictation_no_verb_gate_and_only_one_retry_after_wait(self):
        self.c.propose_launch.side_effect = [None, None]
        await self.play(
            [
                "明早从北京出发",
                "明早从北京出发到上海",
                "明早从北京出发到上海的",
                "明早从北京出发到上海的高铁",
                "明早从北京出发到上海的高铁还有票吗",
                "明早从北京出发到上海的高铁还有票吗？",
            ]
        )
        self.assertEqual(
            [c.args[0] for c in self.c.propose_launch.await_args_list],
            ["明早从北京出发到上海", "明早从北京出发到上海的高铁"],
        )
        self.c.open_app.assert_not_called()
        self.c.execute.assert_awaited_once()

    async def test_release_and_no_early(self):
        await self.play(["打开猫眼", "打开猫眼", "打开猫眼"], held=True)
        self.c.open_app.assert_not_called()
        self.c.execute.assert_awaited_once_with("打开猫眼", "api", True)

    async def test_opt_out(self):
        await self.play(["打开猫眼", "打开猫眼查", "打开猫眼查电影"], early=False)
        self.c.open_app.assert_not_called()
        self.c.execute.assert_awaited_once_with("打开猫眼查电影", "api", True)

    async def test_correction(self):
        await self.play(["打开猫眼", "打开猫眼查", "打开豆瓣查电影"])
        self.c.execute.assert_awaited_once_with("打开豆瓣查电影", "api", True)
        self.c.open_app.assert_awaited_once()

    async def test_stop_cancels_without_query(self):
        await self.play(["帮我", "停止", "帮我打开猫眼"])
        self.c.execute.assert_not_called()
        self.c.open_app.assert_not_called()

    async def test_wait_through_focus_gap_and_ad(self):
        from phonedive.device import NoFocus

        self.c.p.png.return_value.size = (300, 600)
        dev = Mock()
        dev.stop_precheck = AsyncMock()
        dev.audit = asyncio.Future()
        dev.audit.set_result([{"text": "电影"}])
        dev.observe = AsyncMock(
            side_effect=[NoFocus(), screen("app/HotLauchAdActivity"), screen()]
        )
        dev.valid = AsyncMock(return_value=True)
        with (
            patch("phonedive.studio.StudioDriver", return_value=dev),
            patch("phonedive.studio.placeholders", return_value=False),
        ):
            await Console.open_app(self.c, self.c.p.package)
        self.assertEqual(dev.observe.await_count, 3)
        dev.valid.assert_awaited_once()
        dev.act.assert_not_called()

    async def test_escape_while_listening(self):
        async def listen(*args):
            yield ("partial", "打开猫眼", 0)
            await asyncio.Event().wait()

        self.c.voice.listen = listen
        await self.c.bridge("voice", "api", True, False, True)
        await asyncio.sleep(0)
        await self.c.bridge("stop")
        self.c.open_app.assert_not_called()
        self.c.execute.assert_not_called()


class MeterTest(unittest.TestCase):
    def test_incomplete_receipts(self):
        summarize = runpy.run_path(
            str(Path(__file__).parents[1] / "bench/live/phone-compare/cost.py")
        )["summarize"]
        req = {"event": "http_request", "bytes": 20}
        receipt = {
            "event": "usage",
            "tokens": 1000,
            "cached": 400,
            "writes": 200,
            "output": 20,
        }
        self.assertEqual(summarize([])["status"], "unmetered")
        self.assertIsNone(summarize([req])["reported_usd_estimate"])
        self.assertEqual(summarize([req, req, receipt])["status"], "partial")
        self.assertEqual(summarize([req, receipt])["reported_usd_estimate"], 0.00077)


class AdapterTest(unittest.TestCase):
    def test_local_vision_transport(self):
        from phonedive.codex_stream import inputs, receipt

        self.assertEqual(inputs({"input": "a"})[-1]["text"], "a")
        body = {
            "input": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "input_image",
                            "image_url": "https://example.com/other.jpg",
                        }
                    ],
                }
            ]
        }
        with self.assertRaises(ValueError):
            inputs(body)
        self.assertEqual(
            receipt({"inputTokens": 200, "cachedInputTokens": 80, "outputTokens": 12})[
                "input_tokens_details"
            ]["cached_tokens"],
            80,
        )

    def test_device_auto_and_multi(self):
        from phonedive.device import foreground
        from phonedive.studio import packages

        self.assertEqual(packages("a.one", ["b.two", "c.three"])[2], "c.three")
        with self.assertRaises(ValueError):
            packages("a.one", ["a.one"])
        with (
            patch(
                "subprocess.check_output",
                return_value="mCurrentFocus=Window{1 u0 com.android.systemui/.Lock}",
            ),
            self.assertRaises(RuntimeError),
        ):
            foreground("a")
        with patch(
            "subprocess.check_output",
            return_value="mCurrentFocus=Window{1 u0 org.app/.Main}",
        ):
            self.assertEqual(foreground("a"), "org.app")
