import asyncio
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from PIL import Image, ImageDraw

from phonedive.duplex import Frame, changed
from phonedive.motion_guard import remote_band, same_skip, skip_control
from phonedive.studio import StudioDriver


def sample(i, color="white", window="app"):
    im = Image.new("RGB", (400, 800), "white")
    d = ImageDraw.Draw(im)
    d.rectangle((0, 315, 399, 472), fill=color)
    d.rectangle((25, 570, 115, 605), fill="black")
    d.rectangle((292, 60, 366, 88), fill="black")
    return Frame(i, time.monotonic(), im, window)


def label(text="跳过 4s", bounds=(292, 60, 366, 88)):
    return [{"text": text, "bounds": bounds}]


class MotionChecks(unittest.IsolatedAsyncioTestCase):
    def test_countdown(self):
        a, b = sample(1), sample(2, "gray")
        for i in range(4, 1, -1):
            self.assertTrue(
                same_skip(a, b, label(f"跳过 {i}s"), label(f"{i - 1} 秒跳过"), 329, 75)
            )
        for rows in (
            label("点击广告"),
            label("跳过登录"),
            label("跳过 5s"),
            label("跳过3", (100, 55, 145, 76)),
            label() + label(),
        ):
            self.assertFalse(same_skip(a, b, label(), rows, 329, 75))
        self.assertIsNone(skip_control(a, label("跳过")))
        self.assertFalse(
            same_skip(a, sample(3, window="other"), label(), label(), 329, 75)
        )

    def test_splash_footer_requires_live_countdown_and_clear_bounds(self):
        a = sample(1, window="pkg/.HotLauchAdActivity")
        b = sample(2, window=a.window)
        box = (329, 705, 374, 719)
        prior = label("3秒跳过", box)
        after = label("2秒跳过", box)
        self.assertTrue(same_skip(a, b, prior, after, 351, 712))
        for other in (
            label("1秒跳过", box),
            label("跳过", box),
            label("2秒跳过登录", box),
            label("跳过3", (325, 743, 369, 769)),
            label("2秒跳过", (300, 691, 338, 706)),
            label("2秒跳过", box) + label("点击详情", (310, 714, 399, 729)),
            label("2秒跳过", box) + label(),
        ):
            self.assertFalse(same_skip(a, b, prior, other, 351, 712))
        self.assertIsNone(skip_control(sample(3, window="pkg/.Tutorial"), prior))
        self.assertIsNone(
            skip_control(sample(4, window="pkg.launchad/.Details"), prior)
        )

    def test_remote_carousel_vs_popover_or_moved_list(self):
        a, b = sample(1), sample(2, "black")
        self.assertTrue(changed(a, b, "T 70 580"))
        self.assertTrue(remote_band(a, b, "T 70 580"))
        self.assertFalse(remote_band(a, b, "T 70 420"))
        self.assertFalse(remote_band(a, b, "N"))
        self.assertFalse(remote_band(a, sample(3, window="other"), "T 70 580"))
        ImageDraw.Draw(b.image).rectangle((60, 570, 95, 600), fill="yellow")
        self.assertFalse(remote_band(a, b, "T 70 580"))
        self.assertTrue(changed(a, b, "T 70 580"))
        for box in [(0, 0, 399, 10), (195, 590, 198, 612), (174, 220, 185, 230)]:
            c = sample(3)
            ImageDraw.Draw(c.image).rectangle(box, fill="black")
            self.assertFalse(changed(a, c, "T 70 580"))

    async def test_early_launch_requires_two_ad_reads_then_a_real_app_screen(self):
        for case in ("valid", "timer_low", "ad_gone", "stopped", "disabled", "bare"):
            with self.subTest(case=case):
                a, b, actual = sample(1), sample(2, "black"), sample(3)
                ad = label("广告", (26, 565, 87, 599)) + label(
                    "跳转详情页面或第三方应用", (56, 621, 322, 655)
                )
                old = label() + ([] if case == "bare" else ad)
                new = label("跳过1" if case == "timer_low" else "跳过3")
                if case != "ad_gone":
                    new += ad
                video = Mock()
                video.latest.return_value = (1, a.stamp, a.image)
                d = StudioDriver(Mock(package="pkg"), video, None, Mock())
                d.launch_until = time.monotonic() + 5
                d.dismiss_launch_ad = case != "disabled"
                d.dispatch_veto = Mock(return_value=case == "stopped")
                d.fresh = Mock(return_value=b)
                d.inspect_frame = AsyncMock(return_value=new)
                d.focus = Mock(return_value="app")
                d.latest = Mock(return_value=b)
                d._wait_blank_change = AsyncMock()
                frames = iter([(a, old), (a, old), (actual, label("欢迎"))])

                async def observe(_, d=d, frames=frames):
                    frame, rows = next(frames)
                    d.audit = asyncio.Future()
                    d.audit.set_result(rows)
                    return frame

                with (
                    patch("phonedive.studio.Android.observe", side_effect=observe),
                    patch("phonedive.studio.asyncio.sleep", new=AsyncMock()),
                ):
                    self.assertIs(await d._launch_observation(False), actual)
                self.assertEqual(
                    video._control.sendall.call_count, int(case == "valid")
                )
                self.assertLessEqual(d.inspect_frame.await_count, 1)
                self.assertIsNone(getattr(d, "skip_source", None))

    async def test_late_ad_after_launcher_already_cleared(self):
        f = sample(1)
        rows = label("跳过") + label("跳转至详情页或第三方应用", (32, 96, 366, 121))
        dev = StudioDriver(
            None, SimpleNamespace(latest=lambda: (1, f.stamp, f.image)), None, Mock()
        )
        dev.voice_browse = True
        dev.audit = asyncio.Future()
        dev.audit.set_result(rows)
        dev.launch_until = None
        with patch("phonedive.studio.Android.observe", AsyncMock(return_value=f)):
            await dev._launch_observation(False)
        self.assertIs(dev.skip_source, f)

    async def test_actual_pre_dispatch_checks(self):
        a, b, c = sample(1), sample(2, "black"), sample(3, "purple")
        events = []
        dev = StudioDriver(
            None,
            SimpleNamespace(latest=lambda: (1, a.stamp, a.image)),
            None,
            lambda k, **kw: events.append(k),
        )
        dev.voice_browse = True
        dev.skip_source = a
        dev.audit = asyncio.Future()
        dev.audit.set_result(label())
        dev.fresh = lambda: b
        dev.inspect_frame = AsyncMock(return_value=label("跳过3"))
        dev.focus = Mock(return_value="app")
        dev.latest = lambda: c
        self.assertTrue(await dev.valid(a, "T 329 74"))
        self.assertIn("skip_revalidated", events)
        dev.inspect_frame.return_value = label("去下载")
        self.assertFalse(await dev.valid(a, "T 329 74"))
        dev.skip_source = None
        dev.audit = asyncio.Future()
        dev.audit.set_result(label("查看更多", (25, 570, 115, 605)))
        for target in ("查看更多", "其他内容"):
            frames = iter([b, c])
            dev.fresh = lambda frames=frames: next(frames)
            with patch(
                "phonedive.agent.inspect_screen",
                return_value=label(target, (25, 570, 115, 605)),
            ):
                self.assertEqual(await dev.valid(a, "T 70 580"), target == "查看更多")
        self.assertIn("remote_band_revalidated", events)
