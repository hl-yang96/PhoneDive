import asyncio
import time
import unittest
from types import SimpleNamespace

from PIL import Image

from phonedive.agent import Android
from phonedive.duplex import Frame


class StaleTapTest(unittest.IsolatedAsyncioTestCase):
    async def test_pre_dispatch_only(self):
        img = Image.new("RGB", (300, 600), "white")
        f = Frame(1, time.monotonic(), img, "app")
        events = []
        driver = Android(
            None,
            SimpleNamespace(latest=lambda: (1, f.stamp, img)),
            None,
            lambda k, **kw: events.append(k),
        )
        driver.fresh = lambda: Frame(2, time.monotonic(), img, "other")
        driver.audit = asyncio.create_task(
            asyncio.sleep(0, result=[dict(text="路线", bounds=[4, 4, 90, 44])])
        )
        self.assertFalse(await driver.act(f, "T 70 140"))
        self.assertTrue(driver.stale_before_dispatch)
        self.assertEqual(events, ["stale_target"])
        self.assertFalse(await driver.act(f, "B"))
        self.assertFalse(driver.stale_before_dispatch)
        self.assertNotIn("dispatch", events)


class BridgeTest(unittest.IsolatedAsyncioTestCase):
    async def decode(self, item, logs):
        from unittest.mock import AsyncMock

        from phonedive.codex_stream import Agent

        a = Agent(None, lambda k, **kw: logs.append((k, kw)))
        a.process = True
        a.call = AsyncMock(return_value={"thread": {"id": "sample"}})

        def notification(method, **payload):
            return dict(method=method, params=dict(threadId="sample", **payload))

        a.read = AsyncMock(
            side_effect=[
                notification("item/started", item={"type": item, "text": "T 123 321;"}),
                notification("item/agentMessage/delta", delta="W;"),
                notification("turn/completed", turn={"status": "completed"}),
            ]
        )
        return [v async for v in a.events(dict(model="test", input="a"))]

    async def test_no_metadata_reaches_executor(self):
        for kind in ("plan", "contextCompaction"):
            parts = await self.decode(kind, [])
            self.assertEqual(parts[0]["delta"], "W;")
            self.assertEqual(len(parts), 2)

    async def test_refuse_unknown_and_active_tool(self):
        for kind in (
            "commandExecution",
            "imageView",
            "mcpToolCall",
            "unknown private text",
        ):
            logs = []
            with self.assertRaisesRegex(RuntimeError, "Unexpected tool"):
                await self.decode(kind, logs)
            self.assertNotIn("private", str(logs))
            self.assertNotIn("123", str(logs))


class MediaTest(unittest.IsolatedAsyncioTestCase):
    async def test_animated_post_can_back_but_not_tap(self):
        from unittest.mock import patch

        from PIL import ImageDraw

        from phonedive.duplex import stable_chrome

        start = time.monotonic() - 1

        def frame(i, colour):
            img = Image.new("RGB", (288, 576), "white")
            draw = ImageDraw.Draw(img)
            draw.rectangle((20, 35, 80, 50), fill="black")
            draw.rectangle((20, 524, 80, 532), fill="black")
            draw.rectangle((0, 80, 287, 510), fill=colour)
            return Frame(i, start + i * 0.1, img, "detail")

        old, new, last = frame(1, "red"), frame(2, "white"), frame(3, "white")
        self.assertTrue(stable_chrome(old, new))
        self.assertTrue(stable_chrome(new, last))
        self.assertFalse(stable_chrome(new, old))
        driver = Android(
            None,
            SimpleNamespace(latest=lambda: (1, old.stamp, old.image)),
            None,
            lambda *a, **kw: None,
        )
        driver.fresh = lambda: new
        self.assertFalse(await driver.valid(old, "T 45 41"))
        self.assertFalse(await driver.valid(old, "I test"))
        rows = [dict(text="说点什么…", bounds=[36, 523, 86, 534])]
        driver.audit = asyncio.create_task(asyncio.sleep(0, result=rows))
        seq = iter([new, last])
        driver.fresh = lambda: next(seq)
        with patch("phonedive.agent.inspect_screen", return_value=rows):
            self.assertTrue(await driver.valid(old, "B"))
        driver.fresh = lambda: new
        with patch(
            "phonedive.agent.inspect_screen", return_value=[dict(text="安全验证")]
        ):
            with self.assertRaisesRegex(RuntimeError, "verification"):
                await driver.valid(old, "B")
        ImageDraw.Draw(new.image).rectangle((20, 35, 80, 50), fill="white")
        self.assertFalse(stable_chrome(old, new))


class HeaderTest(unittest.IsolatedAsyncioTestCase):
    async def test_revalidate_only_isolated_headers(self):
        from unittest.mock import patch

        from PIL import ImageDraw

        from phonedive.agent import isolated_banner

        def frame(i, shade, window="form"):
            im = Image.new("RGB", (288, 576), "white")
            draw = ImageDraw.Draw(im)
            draw.rectangle((0, 30, 287, 112), fill=shade)
            draw.rectangle((28, 219, 249, 280), fill="blue")
            return Frame(i, time.monotonic() - 1 + i / 10, im, window)

        a, b, c = frame(1, "black"), frame(2, "white"), frame(3, "white")
        cmd = "T 60 240"
        self.assertTrue(isolated_banner(a, b, cmd))
        # The complete 72px-high inspection box must clear the header.
        self.assertTrue(isolated_banner(a, b, "T 60 180"))
        self.assertFalse(isolated_banner(a, b, "T 60 179"))
        self.assertFalse(isolated_banner(a, b, "T 60 50"))
        self.assertFalse(isolated_banner(a, b, "N"))
        self.assertFalse(isolated_banner(a, frame(3, "white", "other"), cmd))
        driver = Android(
            None,
            SimpleNamespace(latest=lambda: (1, a.stamp, a.image)),
            None,
            lambda *args, **kw: None,
        )
        for changed_body in (False, True):
            if changed_body:
                ImageDraw.Draw(c.image).rectangle((60, 239, 90, 262), fill="red")
            frames = iter([b, c])
            driver.fresh = lambda: next(frames)
            with patch(
                "phonedive.agent.inspect_screen",
                return_value=[dict(text="城市", bounds=[10, 200, 180, 270])],
            ):
                self.assertEqual(await driver.valid(a, cmd), not changed_body)
        driver.fresh = lambda: b
        with patch(
            "phonedive.agent.inspect_screen", return_value=[dict(text="安全验证")]
        ):
            with self.assertRaisesRegex(RuntimeError, "verification"):
                await driver.valid(a, cmd)
        driver.supervised_cart = True
        self.assertFalse(await driver.valid(a, cmd))

    async def test_dual_banners_require_matching_label_and_fresh_stationary_frame(self):
        from unittest.mock import patch

        from PIL import ImageDraw

        from phonedive.agent import isolated_banner

        def make(seq, color):
            im = Image.new("RGB", (288, 576), "white")
            d = ImageDraw.Draw(im)
            d.rectangle((0, 28, 287, 82), fill=color)
            d.rectangle((0, 454, 220, 498), fill=color)
            d.rectangle((44, 180, 120, 223), fill="black")
            return Frame(seq, time.monotonic() - 1 + seq / 10, im, "form")

        a, b, c = make(1, "black"), make(2, "white"), make(3, "white")
        cmd = "T 80 195"
        self.assertFalse(isolated_banner(a, b, cmd))
        self.assertTrue(isolated_banner(a, b, cmd, dual=True))
        self.assertFalse(isolated_banner(a, b, "T 80 454", dual=True))
        driver = Android(
            None,
            SimpleNamespace(latest=lambda: (1, a.stamp, a.image)),
            None,
            lambda *args, **kw: None,
        )
        rows = [dict(text="城市", bounds=[44, 183, 120, 213])]
        driver.audit = asyncio.create_task(asyncio.sleep(0, result=rows))
        for label, expected in [("日期", False), ("城市", True)]:
            frames = iter([b, c])
            driver.fresh = lambda: next(frames)
            with patch(
                "phonedive.agent.inspect_screen",
                return_value=[dict(rows[0], text=label)],
            ):
                self.assertEqual(await driver.valid(a, cmd), expected)
        ImageDraw.Draw(c.image).rectangle((40, 530, 100, 544), fill="red")
        self.assertFalse(isolated_banner(a, c, cmd, dual=True))


class FormTest(unittest.TestCase):
    def test_animated_edges_keep_only_static_form_taps(self):
        from PIL import ImageDraw

        from phonedive.agent import stable_form

        def frame(index, shade, window="rent"):
            im = Image.new("RGB", (576, 1280), "white")
            draw = ImageDraw.Draw(im)
            draw.rectangle((0, 60, 575, 175), fill=shade)
            draw.rectangle((0, 950, 575, 1050), fill=shade)
            draw.rectangle((20, 300, 510, 345), fill="black")
            return Frame(index, index, im, window)

        a, b = frame(1, "black"), frame(2, "white")
        cmd = "T 500 315"
        self.assertTrue(stable_form(a, b, cmd))
        self.assertFalse(stable_form(b, a, cmd))
        self.assertFalse(stable_form(a, frame(3, "white", "other"), cmd))
        self.assertFalse(stable_form(a, b, "N"))
        self.assertFalse(stable_form(a, b, "T 500 100"))
        ImageDraw.Draw(b.image).point((502, 318), fill="red")
        self.assertFalse(stable_form(a, b, cmd))

    def test_page_needs_static_populated_body(self):
        from PIL import ImageDraw

        from phonedive.duplex import changed, interrupt, stable_page_body

        a = Image.new("RGB", (288, 576), "white")
        ImageDraw.Draw(a).rectangle((10, 260, 200, 305), fill="black")
        b = a.copy()
        ImageDraw.Draw(b).rectangle((0, 32, 287, 162), fill="black")
        old = Frame(1, 1, a, "detail")
        self.assertTrue(stable_page_body(old, Frame(2, 2, b, "detail")))
        self.assertFalse(stable_page_body(old, Frame(2, 2, b, "modal")))
        ImageDraw.Draw(b).rectangle((42, 422, 76, 432), fill="red")
        self.assertFalse(stable_page_body(old, Frame(2, 2, b, "detail")))
        b = a.copy()
        ImageDraw.Draw(b).rectangle((0, 287, 287, 316), fill="red")
        self.assertTrue(stable_page_body(old, Frame(2, 2, b, "detail")))
        ImageDraw.Draw(b).rectangle((0, 32, 287, 162), fill="black")
        live = Frame(2, 2, b, "detail")
        self.assertFalse(interrupt(old, live))
        self.assertTrue(changed(old, live, "T 112 101"))
        self.assertTrue(interrupt(old, Frame(2, 2, b, "other")))
        ImageDraw.Draw(b).rectangle((121, 424, 140, 442), fill="red")
        self.assertFalse(stable_page_body(old, Frame(2, 2, b, "detail")))


class LabelTest(unittest.IsolatedAsyncioTestCase):
    async def test_label_audit_on_animated_detail(self):
        from unittest.mock import patch

        from PIL import ImageDraw

        from phonedive.agent import static_label_target

        now = time.monotonic()

        def frame(i, color):
            im = Image.new("RGB", (576, 1280), "white")
            draw = ImageDraw.Draw(im)
            draw.rectangle((0, 20, 575, 359), fill=color)
            draw.rectangle((50, 507, 535, 575), fill="black")
            return Frame(i, now - 1 + i / 10, im, "detail")

        a, b, c = frame(1, "black"), frame(2, "white"), frame(3, "white")
        cmd = "T 500 550"
        self.assertTrue(static_label_target(a, b, cmd))
        self.assertFalse(static_label_target(a, b, "T 200 200"))
        driver = Android(
            None,
            SimpleNamespace(latest=lambda: (1, a.stamp, a.image)),
            None,
            lambda *args, **kw: None,
        )
        rows = [dict(text="配置", bounds=[480, 535, 520, 565])]
        driver.audit = asyncio.create_task(asyncio.sleep(0, result=rows))
        for text in ("配置", "返回"):
            frames = iter([b, c])
            driver.fresh = lambda: next(frames)
            with patch(
                "phonedive.agent.inspect_screen",
                return_value=[dict(rows[0], text=text)],
            ):
                self.assertEqual(await driver.valid(a, cmd), text == "配置")
        ImageDraw.Draw(b.image).rectangle((501, 550, 504, 554), fill="white")
        self.assertFalse(static_label_target(a, b, cmd))


class HeaderBackTest(unittest.IsolatedAsyncioTestCase):
    async def test_header_reaudit_back_only(self):
        from unittest.mock import patch

        from PIL import ImageDraw

        def sample(i, color, window="detail"):
            im = Image.new("RGB", (288, 576), "white")
            draw = ImageDraw.Draw(im)
            draw.rectangle((10, 260, 200, 305), fill="black")
            draw.rectangle((0, 32, 287, 162), fill=color)
            return Frame(i, time.monotonic() - 1 + i * 0.1, im, window)

        old = sample(1, "white")
        new = sample(2, "black")
        last = sample(3, "red")
        events = []
        d = Android(
            None,
            SimpleNamespace(latest=lambda: (1, old.stamp, old.image)),
            None,
            lambda kind, **kw: events.append(kind),
        )
        d.audit = asyncio.Future()
        d.audit.set_result([{"text": "OK"}])
        with patch(
            "phonedive.agent.inspect_screen",
            return_value=[{"text": "OK", "bounds": [0, 0, 10, 10]}],
        ) as audit:
            for end in (last, sample(3, "red", "modal"), sample(3, "red")):
                if end is not last and end.window == "detail":
                    ImageDraw.Draw(end.image).rectangle(
                        (8, 388, 267, 469), fill="black"
                    )
                d.fresh = iter((new, end)).__next__
                self.assertEqual(await d.valid(old, "B"), end is last)
            d.fresh = lambda: new
            self.assertFalse(await d.valid(old, "T 80 90"))
            audit.return_value = [{"text": "安全验证"}]
            with self.assertRaisesRegex(RuntimeError, "verification required"):
                await d.valid(old, "B")
        self.assertEqual(events.count("header_back"), 1)
