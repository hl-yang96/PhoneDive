import asyncio
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock

from phonedive import studio


class StudioTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.c = studio.Console(Mock(), Mock(), Mock(), "unused")

    def test_permission_sheet_stops_first_check_without_retrying_or_granting(self):
        from unittest.mock import patch

        phone = studio.Phone("test", "org.example.app")
        phone.adb = Mock(
            return_value=b"mCurrentFocus=Window{aa u0 com.lbe.security.miui/com.android.packageinstaller.permission.ui.GrantPermissionsActivity}"
        )
        video = Mock()
        video.latest.return_value = (1, 0, Mock(size=(576, 1280)))
        driver = studio.StudioDriver(phone, video, None, Mock())
        with patch("phonedive.studio.time.sleep") as delay:
            with self.assertRaises(studio.PermissionOverlay):
                driver.focus()
            delay.assert_not_called()
        phone.adb.assert_called_once_with("shell", "dumpsys", "window", "displays")
        self.assertIsNone(phone.window)

    async def test_final_speech_waits_for_the_actual_device_switch(self):
        from unittest.mock import patch

        c = self.c
        c.apps = ("com.douban.frodo", "com.sankuai.movie")
        c.p.package = c.apps[0]
        c.p.adb.return_value = b"com.douban.frodo/.Home\ncom.sankuai.movie/.Home"
        c.ready = True
        switching, done = asyncio.Event(), asyncio.Event()

        async def open_app(package):
            switching.set()
            await done.wait()

        c.open_app = open_app
        with (
            patch("phonedive.studio.api_key", return_value="test"),
            patch("phonedive.studio.httpx.AsyncClient") as cls,
        ):
            response = Mock()
            post = cls.return_value.post = AsyncMock()
            post.return_value = response
            response.json.return_value = {
                "status": "completed",
                "output": [{"content": [{"type": "output_text", "text": "A 1"}]}],
            }
            job = asyncio.create_task(
                c.propose_launch("查一下明天附近有哪些影院", "api")
            )
            await asyncio.wait_for(switching.wait(), 1)
            finishing = asyncio.create_task(c.finish_launch(job))
            await asyncio.sleep(0)
            self.assertFalse(finishing.done())
            done.set()
            self.assertTrue(await finishing)
            self.assertIsNone(c.switching)
            post.side_effect = studio.httpx.ReadTimeout("test")
            self.assertFalse(await c.propose_launch("打开猫眼", "api"))

    async def test_studio_voice_switch_requests_fresh_video_before_launch(self):
        from unittest.mock import patch

        c = self.c
        c.p.package = "com.miui.home"
        c.apps = (c.p.package, "org.example")
        c.ready = True
        with patch.object(studio, "StudioDriver") as cls:
            d = cls.return_value
            d.observe = AsyncMock(return_value=Mock())
            d.act = AsyncMock(return_value=False)
            d.stop_precheck = AsyncMock()
            d.audit = None
            with self.assertRaisesRegex(RuntimeError, "switch refused"):
                await c.open_app("org.example")
            self.assertIs(d.voice_launcher, True)
            d.act.assert_awaited_once_with(d.observe.return_value, "A 1")

    async def test_speech_can_interrupt_home_read_even_after_model_choice(self):
        from unittest.mock import patch

        c = self.c
        c.v = studio.Video("fake", "fake")
        c.p.package = "com.miui.home"
        c.apps = (c.p.package, "org.example")
        c.p.adb.return_value = b"org.example/.Home"
        c.ready = True
        c.flash_launch = False
        started, selected, cancelled = asyncio.Event(), asyncio.Event(), asyncio.Event()

        async def read():
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

        async def route(*args):
            await started.wait()
            selected.set()
            return "A 0"

        c._read_home = read
        c.terra_route = route
        c.open_app = AsyncMock()
        with patch.object(studio, "api_key", return_value="mock"):
            job = asyncio.create_task(c.propose_launch("查看附近影院", "api"))
            await asyncio.wait_for(selected.wait(), 1)
            self.assertFalse(await asyncio.wait_for(c.finish_launch(job), 1))
        c.open_app.assert_not_called()
        self.assertTrue(cancelled.is_set())
        self.assertIsNone(c.switching)

    async def test_home_read_preserves_final_check_and_falls_back_on_drift(self):
        import time
        from unittest.mock import patch

        from PIL import Image

        c = self.c
        c.p.package = "com.miui.home"
        c.apps = (c.p.package, "org.example")
        c.ready = True
        c.p.check.side_effect = lambda: setattr(c.p, "window", "home")
        im = studio.mask(Image.new("RGB", (100, 200)))
        f = studio.Frame(1, time.monotonic(), im, "home")
        rows = [{"text": "桌面", "bounds": [20, 60, 30, 80]}]
        for changed in (False, True):
            v = Image.new("RGB", im.size, "white") if changed else im.copy()
            v.putpixel((20, 60), (255, 255, 255))
            c.v.latest.return_value = (2, time.monotonic(), v)
            c.v.error = None
            c.p.adb.return_value = b"org.example/.Main"

            async def observe(dev, base):
                dev.audit = asyncio.get_running_loop().create_future()
                dev.audit.set_result(rows)
                return dev.latest()

            with (
                patch.object(
                    studio.StudioDriver, "observe", autospec=True, side_effect=observe
                ) as read,
                patch.object(
                    studio.StudioDriver, "recheck_switch", return_value=False
                ) as validate,
            ):
                with self.assertRaisesRegex(RuntimeError, "switch refused"):
                    await c.open_app(c.apps[1], prepared=(f, rows))
                self.assertEqual(read.await_count, int(changed))
                validate.assert_awaited_once()
                self.assertEqual(validate.await_args.args[0].seq, 2 if changed else 1)
        self.assertFalse(any("start" in call.args for call in c.p.adb.call_args_list))

    async def test_launch_wait_is_reported_once_per_switch(self):
        c = self.c
        c.switching = asyncio.current_task()
        c.event("dispatch", op="A")
        for _ in range(5):
            c.event("launch_wait")
        self.assertEqual(c.messages.qsize(), 2)
        self.assertIn("已派发", c.messages.get_nowait()["log"])
        self.assertIn("广告", c.messages.get_nowait()["log"])

    async def test_early_switch_requires_matching_model_output(self):
        from unittest.mock import patch

        c = self.c
        c.apps = ("com.douban.frodo", "com.sankuai.movie")
        c.p.package = c.apps[0]
        c.p.adb.return_value = b"com.douban.frodo/.Home\ncom.sankuai.movie/.Home"
        c.ready = True
        c.open_app = AsyncMock()
        with (
            patch("phonedive.studio.api_key", return_value="test"),
            patch("phonedive.studio.httpx.AsyncClient") as cls,
        ):
            response = Mock()
            post = cls.return_value.post = AsyncMock()
            post.return_value = response
            for raw in ("W", "A 2", "A 0", "A 1; T 100 120", "A 1"):
                response.json.return_value = {
                    "status": "completed",
                    "output": [{"content": [{"type": "output_text", "text": raw}]}],
                }
                self.assertIs(
                    await c.propose_launch("帮我打开猫眼", "api"),
                    None if raw == "W" else raw == "A 1",
                )
            c.open_app.assert_awaited_once_with(c.apps[1])
            self.assertFalse(await c.propose_launch("打开猫眼", "cli"))
            self.assertEqual(post.await_count, 5)
            cls.assert_called_once()
            self.assertNotIn("headers", cls.call_args.kwargs)
            self.assertEqual(
                post.await_args.kwargs["headers"]["Authorization"], "Bearer test"
            )

    async def test_flash_router_requires_opt_in_and_checks_the_model_choice(self):
        from unittest.mock import patch

        c = self.c
        c.apps = ("com.miui.home", "a.clock", "b.calendar", "c.uninstalled")
        c.p.package = c.apps[0]
        c.app_names = dict(zip(c.apps, ("桌面", "时钟", "日历", "私有应用")))
        c.p.adb.return_value = b"com.miui.home/.Home\na.clock/.Home\nb.calendar/.Main"
        c.ready = c.flash_launch = True
        c.open_app = AsyncMock()
        with (
            patch.dict("os.environ", DEEPSEEK_API_KEY=""),
            patch("phonedive.studio.Flash") as flash,
            patch.object(c, "terra_route", new_callable=AsyncMock) as terra,
        ):
            self.assertFalse(await c.propose_launch("打开日历", "api"))
            flash.assert_not_called()
            stub = flash.return_value.complete_messages = AsyncMock(
                side_effect=["W", "A 时钟", "A 日历; T 30 40", TimeoutError(), "A 日历"]
            )
            with patch.dict("os.environ", DEEPSEEK_API_KEY="test"):
                self.assertIsNone(await c.propose_launch("帮我查一下明早", "api"))
                for _ in range(3):
                    self.assertFalse(await c.propose_launch("打开日历", "api"))
                c.open_app.assert_not_called()
                self.assertTrue(await c.propose_launch("帮我看看国庆是星期几", "api"))
            c.open_app.assert_awaited_once_with("b.calendar")
            log = [c.messages.get_nowait()["log"] for _ in range(c.messages.qsize())]
            self.assertEqual(len(log), 3)
            self.assertIn("选择等待", log[0])
            self.assertIn("deepseek-flash 选中 日历", log[1])
            self.assertIn("已确认 日历 页面可用", log[2])
            terra.assert_not_awaited()
            flash.assert_called_once()
            messages = stub.await_args.args[0]
            self.assertEqual(
                messages[-1], {"role": "user", "content": "帮我看看国庆是星期几"}
            )
            self.assertIn("时钟、日历", messages[0]["content"])
            self.assertNotIn("私有应用", str(messages))

    async def test_flash_launch_grants_are_order_independent_and_unambiguous(self):
        from unittest.mock import patch

        c = self.c
        c.p.package = "com.miui.home"
        c.ready = c.flash_launch = True
        c.open_app = AsyncMock()
        c.app_names = {"a.first": "影院", "b.second": "书评"}
        c.p.adb.return_value = b"a.first/.Movie\nb.second/.Read"
        c.router = Mock()
        choose = c.router.complete_messages = AsyncMock(return_value="A 书评")
        with patch.dict("os.environ", DEEPSEEK_API_KEY="test"):
            for a, b in [("a.first", "b.second"), ("b.second", "a.first")]:
                c.apps = (c.p.package, a, b)
                self.assertTrue(await c.propose_launch("文学榜单有哪些书", "api"))
                c.open_app.assert_awaited_with("b.second")
            choose.return_value = "A 1"
            self.assertFalse(await c.propose_launch("文学榜单有哪些书", "api"))
            c.app_names["a.first"] = "书评"
            self.assertFalse(await c.propose_launch("文学榜单有哪些书", "api"))
            self.assertEqual(choose.await_count, 3)
            self.assertEqual(c.open_app.await_count, 2)

    async def test_early_model_chooses_by_capability_among_installed_grants(self):
        from unittest.mock import patch

        c = self.c
        c.apps = ("com.douban.frodo", "com.taobao.taobao", "com.sankuai.movie")
        c.p.package = c.apps[0]
        c.p.adb.return_value = (
            b"com.sankuai.movie/.Home\ncom.douban.frodo/.Home\nother.app/.Home"
        )
        c.ready = True
        c.open_app = AsyncMock()
        with (
            patch("phonedive.studio.api_key", return_value="test"),
            patch("phonedive.studio.httpx.AsyncClient") as cls,
        ):
            post = cls.return_value.post = AsyncMock()
            response = Mock()
            post.return_value = response
            for raw in ("W", "A 2", "A 0", "A 1"):
                response.json.return_value = {
                    "status": "completed",
                    "output": [{"content": [{"type": "output_text", "text": raw}]}],
                }
                self.assertIs(
                    await c.propose_launch("打开可以查看附近影城排片的软件", "api"),
                    None if raw == "W" else raw == "A 1",
                )
            prompt = post.await_args.kwargs["json"]["instructions"]
            self.assertIn("A 1 猫眼", prompt)
            self.assertNotIn("淘宝", prompt)
            self.assertNotIn("other.app", prompt)
            self.assertFalse(await c.propose_launch("打开淘宝", "api"))
            self.assertEqual(post.await_count, 4)
            c.open_app.assert_awaited_once_with(c.apps[2])

    def test_prompt_and_dispatch_share_installed_grants_in_original_order(self):
        phone = Mock(package="com.douban.frodo")
        phone.adb.return_value = b"com.sankuai.movie/.Cinema\nsecret.other/.Home"
        choices = studio.session_apps(
            phone, ("com.taobao.taobao", phone.package, "com.sankuai.movie")
        )
        self.assertEqual(choices, (phone.package, "com.sankuai.movie"))
        prompt = studio.navigation(choices, phone.package)
        self.assertIn("A 1; for com.sankuai.movie (猫眼)", prompt)
        self.assertNotIn("淘宝", prompt)
        self.assertNotIn("secret.other", prompt)

    async def test_dictation_sends_unmatched_description_to_visual_actor(self):
        c = self.c
        c.ready = True
        c.apps = ("com.douban.frodo", "com.sankuai.movie")
        c.execute = AsyncMock()
        c.open_app = AsyncMock()
        text = "打开查最近热映场次的应用"

        async def listen(*args):
            yield "final", text, 0

        c.voice = Mock(listen=listen)
        await c.dictate("api", False)
        c.execute.assert_awaited_once_with(text, "api", False)
        for text in ("打开淘宝", "打开", "打开猫眼，算了"):
            await c.dictate("api", False)
        self.assertEqual(c.execute.await_count, 1)
        c.open_app.assert_not_awaited()

    async def test_spinner_reaudits_once_loaded_but_never_forwards_a_blank(self):
        from unittest.mock import patch

        d = studio.StudioDriver.__new__(studio.StudioDriver)
        d.coalesce_fades, d.event = True, Mock()
        d._wait_blank_change = AsyncMock()
        frame = Mock(seq=3)

        async def acquire(driver, base):
            d.audit = asyncio.Future()
            d.audit.set_result(next(responses))
            return frame

        with (
            patch.object(studio.Android, "observe", acquire),
            patch.object(asyncio, "sleep", AsyncMock()),
        ):
            responses = iter([[], [{"text": "影片", "bounds": (1, 1, 3, 3)}]])
            self.assertIs(await d._launch_observation(False), frame)
            d.event.assert_called_once_with("blank_transition", seq=3, attempt=1)
            responses = iter([[], [], []])
            with self.assertRaisesRegex(RuntimeError, "unreadable"):
                await d._launch_observation(False)
            responses = iter([[], [{"text": "安全验证"}]])
            with self.assertRaisesRegex(RuntimeError, "verification"):
                await d._launch_observation(False)
            responses = iter([[]])
            with self.assertRaisesRegex(RuntimeError, "unreadable"):
                await d._launch_observation(True)

    async def test_loading_spinner_only_wakes_on_body_change(self):
        from PIL import Image

        d = studio.StudioDriver.__new__(studio.StudioDriver)
        d.v = Mock()
        f = studio.Frame(1, 0, Image.new("RGB", (144, 288), "white"), "one.app")
        jitter = f.image.copy()
        jitter.putpixel((54, 120), (0, 0, 0))
        d.latest = Mock(
            side_effect=[
                studio.Frame(2, 0, jitter, f.window),
                studio.Frame(3, 0, Image.new("RGB", jitter.size), f.window),
            ]
        )
        await d._wait_blank_change(f, 1.25)
        self.assertEqual([c.args[0] for c in d.v.wait.call_args_list], [1, 2])
        d.v.wait.return_value = False
        await d._wait_blank_change(f, 1.25)
        self.assertEqual(d.latest.call_count, 2)

    def test_display_size_checks_logical_override_and_rotation(self):
        phone = studio.Phone("device", "example.app")
        phone.png = Mock(return_value=Mock(size=(2400, 1080)))
        phone.adb = Mock(
            return_value=b"Physical size: 1440x3200\r\nOverride size: 1080x2400\r\n"
        )
        self.assertEqual(phone.screen_size((576, 1280)), (1080, 2400))
        phone.png.assert_not_called()
        for bad in [b"Physical size: 1440x3200", b"ambiguous", b"Physical size: 0x0"]:
            phone.adb.return_value = bad
            self.assertEqual(phone.screen_size((1280, 576)), (2400, 1080))
        self.assertEqual(phone.png.call_count, 3)

    async def test_no_mouse_path(self):
        for op in ("down", "move", "up", "wheel", "tap", "back"):
            await self.c.bridge(op, 0.5, 0.5, 99)
        self.c.p.adb.assert_not_called()
        self.c.v._control.sendall.assert_not_called()
        html = (
            Path(studio.__file__).with_name("studio.html").read_text(encoding="utf-8")
        )
        self.assertNotIn("onpointer", html)
        self.assertNotIn("onwheel", html)

    async def test_stop_and_single_executor(self):
        self.c.execute = AsyncMock(side_effect=self.dummy)
        await self.c.bridge("run", "a", "cli", False)
        self.c.execute.assert_not_called()
        self.c.ready = True
        await self.c.bridge("run", "a", "cli", False)
        await self.c.bridge("run", "b", "cli", False)
        await asyncio.sleep(0)
        self.c.execute.assert_awaited_once()
        await self.c.bridge("stop")
        await asyncio.gather(self.c.task, return_exceptions=True)
        self.assertTrue(self.c.task.cancelled())

    async def dummy(self, *args):
        await asyncio.Event().wait()

    def test_privacy(self):
        self.assertTrue(studio.public_window("app/MainActivity"))
        self.assertFalse(studio.public_window("app/SignInActivity"))
        self.assertFalse(studio.public_window("app/LoginActivity"))

    def test_search_parentheses(self):
        from phonedive.duplex import parse

        for cmd in ("I 影城（东店）", "I Cinema (East)"):
            self.assertEqual(parse(cmd), (cmd, ""))
        for cmd in ("I test;B", "I 店名\nA 0", "I $(cmd)"):
            with self.assertRaises(ValueError):
                parse(cmd)

    async def test_switch_rejects_foreign_component_and_stale_screen(self):
        driver = studio.StudioDriver.__new__(studio.StudioDriver)
        driver.p = Mock(package="example.one")
        driver.apps = ("example.one", "example.two")
        driver.audit = asyncio.Future()
        driver.audit.set_result([{"text": "公开信息"}])
        driver.valid = AsyncMock(return_value=False)
        driver.p.adb.return_value = b"other.pkg/.Main"
        with self.assertRaisesRegex(RuntimeError, "unavailable"):
            await driver.act(None, "A 1")
        driver.p.adb.return_value = b"example.two/.Main"
        self.assertFalse(await driver.act(None, "A 1"))
        self.assertEqual(driver.p.package, "example.one")
        self.assertEqual(driver.p.adb.call_count, 2)
        driver.apps = ("example.one",)
        with self.assertRaisesRegex(RuntimeError, "unauthorized"):
            await driver.act(None, "A 1")

    def test_two_rotating_banners(self):
        from PIL import Image, ImageDraw

        from phonedive.duplex import Frame, changed, interrupt

        a = Frame(1, 1, Image.new("RGB", (288, 576), "white"), "same")
        b = Frame(2, 2, a.image.copy(), "same")
        draw = ImageDraw.Draw(b.image)
        for y in (62, 354):
            draw.rectangle((0, y, 105, y + 66), "black")
        self.assertFalse(interrupt(a, b))
        self.assertTrue(changed(a, b, "T 42 82"))
        self.assertTrue(changed(a, b, "I abc"))
        self.assertTrue(changed(a, b, "B"))


class GalleryTest(unittest.IsolatedAsyncioTestCase):
    def test_launch_logo_above_footer_is_not_a_ready_app(self):
        from PIL import Image, ImageDraw

        frame = studio.Frame(
            1, 0, Image.new("RGB", (576, 1280), "white"), "app/SplashActivity"
        )
        footer = [{"text": "Logo", "bounds": (280, 1186, 362, 1208)}]
        self.assertTrue(studio.loading_app(frame, footer))
        ImageDraw.Draw(frame.image).rectangle((110, 290, 320, 350), fill="black")
        self.assertFalse(studio.loading_app(frame, footer))
        self.assertTrue(studio.loading_app(frame, footer + [{"text": "跳过 5"}]))

    def test_system_app_consent_pauses_like_other_permissions(self):
        phone = studio.Phone("test", "example.app")
        phone.adb = Mock(
            return_value=b"mCurrentFocus=Window{1 u0 com.miui.securitycenter/com.miui.permcenter.permissions.SystemAppPermissionDialogActivity}"
        )
        with self.assertRaises(studio.PermissionOverlay):
            phone.check()

    async def test_launch_waits_through_ad_and_keeps_verification_veto(self):
        import time
        from unittest.mock import patch

        from PIL import Image

        d = studio.StudioDriver.__new__(studio.StudioDriver)
        d.event = Mock()
        d.launch_until = time.monotonic() + 5
        f = studio.Frame(
            1,
            time.monotonic(),
            Image.new("RGB", (300, 600), "white"),
            "app/SplashActivity",
        )
        labels = iter(["2 跳过广告", "首页", "安全验证"])

        async def observe(base):
            d.audit = asyncio.Future()
            d.audit.set_result([{"text": next(labels)}])
            return f

        with patch.object(studio.Android, "observe", side_effect=observe):
            self.assertIs(await d._launch_observation(False), f)
            d.event.assert_called_once_with("launch_wait")
            self.assertIsNone(d.launch_until)
            d.launch_until = time.monotonic() + 5
            with self.assertRaisesRegex(RuntimeError, "verification required"):
                await d._launch_observation(False)

    async def test_switch_checks_fresh_window_and_risk_without_pixel_lock(self):
        import time
        from unittest.mock import patch

        from PIL import Image, ImageDraw

        driver = studio.StudioDriver.__new__(studio.StudioDriver)
        driver.tool = "unused"
        driver.event = Mock()
        driver.audit = asyncio.Future()
        rows = [{"text": "说点什么", "bounds": [40, 1161, 150, 1192]}]
        driver.audit.set_result(rows)
        im = Image.new("RGB", (576, 1280), "white")
        for y in (70, 1160):
            ImageDraw.Draw(im).rectangle((12, y, 180, y + 42), fill="black")
        f = studio.Frame(1, time.monotonic() - 2, im, "app/Detail")
        new = studio.Frame(2, f.stamp + 1, im.copy(), f.window)
        ImageDraw.Draw(new.image).rectangle((1, 300, 571, 920), fill="blue")
        driver.fresh = Mock(return_value=new)
        driver.focus = Mock(return_value=f.window)
        with patch.object(studio, "inspect_screen", return_value=rows) as audit:
            self.assertTrue(await driver.recheck_switch(f, "A 1"))
            driver.voice_launcher = True
            driver.v = Mock()
            driver.v.refresh.return_value = True
            self.assertTrue(await driver.recheck_switch(f, "A 1"))
            driver.fresh.assert_called_with(False)
            driver.v.refresh.return_value = False
            self.assertTrue(await driver.recheck_switch(f, "A 1"))
            driver.fresh.assert_called_with(True)
            self.assertFalse(await driver.recheck_switch(f, "T 12 100"))
            audit.return_value = [dict(rows[0], text="搜索结果")]
            self.assertTrue(await driver.recheck_switch(f, "A 1"))
            driver.focus.return_value = "app/Other"
            self.assertFalse(await driver.recheck_switch(f, "A 1"))
            driver.focus.return_value = f.window
            audit.return_value = rows + [dict(rows[0], text="安全验证")]
            with self.assertRaisesRegex(RuntimeError, "verification"):
                await driver.recheck_switch(f, "A 1")
            driver.fresh.return_value = studio.Frame(3, new.stamp, im, "app/Other")
            self.assertFalse(await driver.recheck_switch(f, "A 1"))

    async def test_catalog_can_exit_to_authorized_app_but_not_touch_or_leave_a_new_form(
        self,
    ):
        import time
        from unittest.mock import patch

        from PIL import Image

        d = studio.StudioDriver.__new__(studio.StudioDriver)
        d.tool, d.apps, d.event = "unused", ("one.app", "two.app"), Mock()
        d.p = Mock(package="one.app")
        d.p.adb.return_value = b"two.app/.Main"
        d.coalesce_fades = True
        f = studio.Frame(
            1, time.monotonic(), Image.new("RGB", (400, 800)), "one.app/.Home"
        )
        rows = [
            {"text": "证件要求", "bounds": (30, 590, 110, 620)},
            {"text": "去支付", "bounds": (280, 720, 400, 775)},
        ]
        d.audit = asyncio.Future()
        d.audit.set_result(d.audit_departure(f, rows))
        d.fresh = Mock(
            return_value=studio.Frame(2, time.monotonic(), f.image.copy(), f.window)
        )
        d.focus = Mock(side_effect=[f.window, "two.app/.Main"])
        with patch.object(studio, "inspect_screen") as audit:
            for title in ("订单填写", "安全验证"):
                audit.return_value = rows + [
                    {"text": title, "bounds": (10, 40, 120, 70)}
                ]
                with self.assertRaises(RuntimeError):
                    await d.act(f, "A 1")
                self.assertEqual(d.p.package, "one.app")
            with self.assertRaises(RuntimeError):
                await d.act(f, "A 2")
            self.assertEqual(d.p.adb.call_count, 2)
            audit.return_value = rows
            self.assertTrue(await d.act(f, "A 1"))
            self.assertIn("android.intent.action.MAIN", d.p.adb.call_args.args)
            self.assertEqual(d.p.adb.call_args.args[-1], "two.app/.Main")

    async def test_switch_dispatch_only_after_fresh_clean_audit(self):
        import time
        from unittest.mock import patch

        from PIL import Image

        driver = studio.StudioDriver.__new__(studio.StudioDriver)
        driver.tool = "unused"
        driver.event = Mock()
        driver.apps = ("test.one", "test.two")
        driver.p = Mock(package="test.one")
        driver.p.adb.return_value = b"test.two/.Home"
        driver.audit = asyncio.Future()
        driver.audit.set_result([{"text": "公开内容"}])
        f = studio.Frame(
            1,
            time.monotonic() - 0.5,
            Image.new("RGB", (288, 576), "red"),
            "test.one/.Home",
        )
        driver.fresh = Mock(
            return_value=studio.Frame(
                2, time.monotonic(), Image.new("RGB", (288, 576), "black"), f.window
            )
        )
        driver.focus = Mock(side_effect=[f.window, "test.two/.Home"])
        with patch.object(
            studio, "inspect_screen", return_value=[{"text": "安全验证"}]
        ) as audit:
            with self.assertRaisesRegex(RuntimeError, "verification"):
                await driver.act(f, "A 1")
            self.assertEqual(driver.p.adb.call_count, 1)
            self.assertEqual(driver.p.package, "test.one")
            audit.return_value = [{"text": "图集"}]
            self.assertTrue(await driver.act(f, "A 1"))
        self.assertEqual(driver.p.adb.call_count, 3)
        self.assertEqual(driver.window, "test.two/.Home")
        self.assertEqual(driver.p.adb.call_args.args[-1], "test.two/.Home")
