import asyncio
import time
import unittest

from PIL import Image, ImageDraw

from phonedive.agent import protect
from phonedive.duplex import Frame, changed, parse, run


class Driver:
    def __init__(self):
        self.seq = 0
        self.tick = 0
        self.sent = []
        self.applied = asyncio.Event()

    def latest(self):
        return Frame(
            self.seq + self.tick,
            time.monotonic(),
            Image.new("RGB", (300, 600), "black" if self.seq else "white"),
            "app",
        )

    async def observe(self, base):
        return self.latest()

    async def settle(self):
        await asyncio.sleep(0.001)

    async def valid(self, f, cmd):
        return not changed(f, self.latest(), cmd)

    async def act(self, f, cmd):
        if not await self.valid(f, cmd):
            return False
        self.tick += 1
        self.sent.append(cmd)
        self.applied.set()
        return True


class TestAgent(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.d = Driver()
        self.events = []

    async def execute(self, plan, mode="duplex"):
        return await asyncio.wait_for(
            run(self.d, plan, mode, 4, lambda name, **kw: self.events.append(name)), 2
        )

    async def test_first_action_before_last_chunk(self):
        async def plan(im, h, b):
            if h:
                yield "F done;"
                return
            yield "T 2"
            self.assertFalse(self.d.sent)
            yield "0 70;"
            await self.d.applied.wait()
            yield "T 80 80;T 80 80;"

        self.assertEqual(await self.execute(plan), "F done")
        self.assertEqual(self.d.sent, ["T 20 70", "T 80 80"])
        self.assertIn("discard", self.events)

    async def test_interrupt_before_command(self):
        closed = asyncio.Event()

        async def plan(im, h, b):
            if self.d.seq:
                yield "F new;"
                return
            try:
                self.d.seq = 1
                yield "T 20"
                await asyncio.sleep(1)
                yield " 70;"
            finally:
                closed.set()

        self.assertEqual(await self.execute(plan), "F new")
        self.assertTrue(closed.is_set())
        self.assertIn("cancel", self.events)
        self.assertFalse(self.d.sent)

    async def test_discard_already_queued_tap(self):
        async def settle():
            self.d.seq = 1

        self.d.settle = settle

        async def plan(im, h, b):
            yield "F confirmed;" if h else "T 10 100;T 50 120;"

        await self.execute(plan)
        self.assertEqual(self.d.sent, ["T 10 100"])

    async def test_no_incomplete_execution(self):
        async def plan(im, h, b):
            yield "T 20 70"

        with self.assertRaises(ValueError):
            await self.execute(plan)
        self.assertFalse(self.d.sent)

    async def test_baseline_checks_final_answer(self):
        async def plan(im, h, b):
            if self.d.seq:
                yield "F new;"
                return
            self.d.seq = 1
            yield "F old;"

        self.assertEqual(await self.execute(plan, "base"), "F new")

    def test_local_drift(self):
        a, b = self.d.latest(), self.d.latest()
        ImageDraw.Draw(b.image).rectangle((40, 90, 60, 110), fill="black")
        self.assertFalse(changed(a, b))
        self.assertTrue(changed(a, b, "T 50 100"))

    def test_remote_animation_cannot_authorize_a_changed_target(self):
        from phonedive.duplex import interrupt

        a, b = self.d.latest(), self.d.latest()
        draw = ImageDraw.Draw(b.image)
        draw.rectangle((0, 400, 299, 459), fill="black")
        self.assertFalse(interrupt(a, b))
        self.assertFalse(changed(a, b, "T 80 90"))
        self.assertTrue(changed(a, b, "T 80 430"))
        self.assertTrue(changed(a, b, "I text"))
        self.assertTrue(changed(a, b, "B"))
        draw.rectangle((0, 126, 240, 149), fill="black")
        self.assertTrue(changed(a, b, "T 80 90"))
        draw.rectangle((0, 0, 299, 200), fill="black")
        self.assertTrue(interrupt(a, b))

    def test_guard(self):
        for bad in ("E", "T -1 10", "I a\nb", "exec", "N N", "F"):
            with self.assertRaises(ValueError):
                parse(bad)
        for txt in ("订", "购", "立即支付", "发送", "登录", "安全验证", "Buy now"):
            with self.assertRaises(RuntimeError):
                protect([{"text": txt, "bounds": (20, 80, 90, 120)}], "T 50 100")

    async def test_fullwidth_final_only(self):
        async def answer(im, h, b):
            yield "F 价格；余票；"

        self.assertEqual(await self.execute(answer), "F 价格；余票")

        async def action(im, h, b):
            yield "T 20 80；"

        with self.assertRaises(ValueError):
            await self.execute(action)
        self.assertFalse(self.d.sent)

    async def test_note_can_finish_after_back(self):
        async def plan(im, h, b):
            if h:
                self.assertEqual(h, [("B", "verified")])
                yield "F yes;"
                return
            yield "B|"
            await asyncio.wait_for(self.d.applied.wait(), 0.5)
            yield "verified;"

        self.assertEqual(await self.execute(plan), "F yes")
        self.assertEqual(self.d.sent, ["B"])
        self.assertIn("evidence_join", self.events)

    async def test_commit_note_on_clean_completion(self):
        async def plan(im, h, b):
            if h:
                self.assertEqual(h, [("N", "已核验")])
                yield "F ok;"
                return
            yield "N|已核验；"

        self.assertEqual(await self.execute(plan), "F ok")
        self.assertEqual(self.d.sent, ["N"])

    async def test_broken_note_does_not_reissue(self):
        async def plan(im, h, b):
            yield "B|partial"
            await self.d.applied.wait()
            raise ConnectionError("gone")

        with self.assertRaisesRegex(RuntimeError, "interrupted"):
            await self.execute(plan)
        self.assertEqual(self.d.sent, ["B"])

    async def test_revisit_reminds_without_executing(self):
        async def plan(im, h, b):
            if not h:
                yield "B|info;"
            elif len(h) == 1:
                yield "W;"
            else:
                self.assertIn("Visual match", h[-1][0])
                self.assertEqual(h[-1][1], "info")
                yield "F reviewed;"

        self.assertEqual(await self.execute(plan), "F reviewed")
        self.assertEqual(self.d.sent, ["B", "W"])
        self.assertIn("revisit", self.events)

    async def test_observation_and_action_caps(self):
        async def plan(im, h, b):
            yield "T 20 70;T 60 80;"

        with self.assertRaisesRegex(RuntimeError, "step limit"):
            await run(self.d, plan, "duplex", 1, lambda *a, **k: None)
        self.assertEqual(self.d.sent, ["T 20 70"])

    def test_count_still_rejected_and_never_hides_risk(self):
        from phonedive.agent import MetricOverlap

        row = {"text": "3.2万收藏", "bounds": (10, 50, 140, 100)}
        with self.assertRaises(MetricOverlap):
            protect([row], "T 50 88")
        with self.assertRaisesRegex(RuntimeError, "verification"):
            protect([row, dict(row, text="安全验证")], "T 50 88")
        with self.assertRaisesRegex(RuntimeError, "protected action$"):
            protect([row, dict(row, text="收藏")], "T 50 88")

    async def test_capture_transition_only_retries_observation(self):
        from unittest.mock import AsyncMock, Mock, patch

        from phonedive.agent import Android, CaptureTransition

        driver = Mock()
        driver.audit = None
        driver.stop_precheck = AsyncMock()
        driver.settle = AsyncMock()
        driver.fresh.side_effect = [CaptureTransition(), self.d.latest()]
        with patch("phonedive.agent.inspect_screen", return_value=[]):
            result = await Android.observe(driver, True)
            await driver.audit
        self.assertEqual(result.window, "app")
        driver.settle.assert_awaited_once()
        driver.act.assert_not_called()
        driver.fresh.side_effect = RuntimeError("unexpected app")
        with self.assertRaisesRegex(RuntimeError, "unexpected app"):
            await Android.observe(driver, True)

    async def test_expired_generation_observes_again(self):
        from dataclasses import replace

        observe = self.d.observe

        async def first_old(base):
            self.d.observe = observe
            return replace(await observe(base), stamp=time.monotonic() - 25)

        self.d.observe = first_old

        async def plan(im, h, b):
            yield "F new;"

        self.assertEqual(await self.execute(plan), "F new")
        self.assertIn("reobserve", self.events)
        self.assertFalse(self.d.sent)

    async def test_retries_reset_only_after_progress(self):
        turns = iter(["bad;", "T 20 70;", "bad;", "bad;", "F done;"])

        async def plan(im, h, b):
            yield next(turns)

        self.assertEqual(await self.execute(plan), "F done")
        self.assertEqual(self.events.count("reobserve"), 3)
        self.assertEqual(self.d.sent, ["T 20 70"])

    async def test_bad_commands_still_stop(self):
        async def plan(im, h, b):
            yield "bad;"

        with self.assertRaises(ValueError):
            await self.execute(plan)
        self.assertEqual(self.events.count("reobserve"), 2)
        self.assertFalse(self.d.sent)

    async def test_animated_back_only(self):
        from unittest.mock import Mock, patch

        from phonedive.agent import Android

        driver = Mock(prefetch=None)
        driver.audit_departure = Android.audit_departure.__get__(driver, Android)
        a, b, c = self.d.latest(), self.d.latest(), self.d.latest()
        from dataclasses import replace

        b = replace(b, seq=2)
        c = replace(c, seq=3)
        ImageDraw.Draw(b.image).rectangle((0, 310, 299, 409), fill="black")
        ImageDraw.Draw(c.image).rectangle((0, 310, 299, 409), fill="grey")
        driver.fresh.return_value = b
        driver.latest.return_value = c
        driver.focus.return_value = "app"
        with patch("phonedive.agent.inspect_screen", return_value=[{"text": "image"}]):
            self.assertTrue(await Android.valid(driver, a, "B"))
            self.assertFalse(await Android.valid(driver, a, "T 200 340"))
            self.assertFalse(await Android.valid(driver, a, "N"))
            driver.focus.return_value = "other"
            self.assertFalse(await Android.valid(driver, a, "B"))
            driver.focus.return_value = "app"
            driver.latest.return_value = b
            self.assertFalse(await Android.valid(driver, a, "B"))
        with (
            patch("phonedive.agent.inspect_screen", return_value=[{"text": "验证码"}]),
            self.assertRaisesRegex(RuntimeError, "verification"),
        ):
            await Android.valid(driver, a, "B")

    async def test_stop_is_not_dropped_on_drift(self):
        async def plan(im, h, b):
            self.d.seq = 1
            yield "X blocked;"

        self.assertEqual(await self.execute(plan), "X blocked")
        self.assertFalse(self.d.sent)

    async def test_streaming_stop_latches_even_if_connection_lost(self):
        async def plan(im, h, b):
            yield "X verification"
            self.d.seq = 1
            await asyncio.sleep(0.075)
            raise ConnectionError("broken")

        self.assertTrue((await self.execute(plan)).startswith("X "))
        self.assertNotIn("cancel", self.events)
        self.assertNotIn("reobserve", self.events)
        self.assertFalse(self.d.sent)

    async def test_stop_after_tap_blocks_batch(self):
        async def plan(im, h, b):
            yield "T 20 70;X verification;"

        self.assertTrue((await self.execute(plan)).startswith("X "))
        self.assertFalse(self.d.sent)

    async def test_stop_while_tap_settles(self):
        async def plan(im, h, b):
            yield "T 20 70;"
            await self.d.applied.wait()
            self.d.seq = 1
            yield "X blocked;"

        self.assertTrue((await self.execute(plan)).startswith("X "))
        self.assertEqual(self.d.sent, ["T 20 70"])

    async def test_no_tap_on_pipe(self):
        async def plan(im, h, b):
            yield "T 12 62|unfinished"

        with self.assertRaises(ValueError):
            await self.execute(plan)
        self.assertFalse(self.d.sent)

    def test_no_focus_during_transition(self):
        from unittest.mock import Mock, patch

        from phonedive.agent import Android
        from phonedive.device import NoFocus

        p = Mock()
        p.check.side_effect = [NoFocus(), None]
        with patch("phonedive.agent.time.sleep") as sleep:
            Android.focus(type("Session", (), {"p": p})())
            sleep.assert_called_once()
        p.check.side_effect = RuntimeError("overlay")
        with self.assertRaisesRegex(RuntimeError, "overlay"):
            Android.focus(type("Session", (), {"p": p})())
        self.assertEqual(p.check.call_count, 3)

    async def test_answer_is_not_an_action_sequence(self):
        async def plan(im, h, b):
            yield "F first; second | 3"
            yield " facts"

        self.assertEqual(await self.execute(plan), "F first; second | 3 facts")
        self.assertFalse(self.d.sent)

    async def test_broken_finish_requires_new_observation(self):
        calls = []

        async def plan(im, h, b):
            calls.append(1)
            if len(calls) == 1:
                yield "F first;"
                raise ConnectionError("lost")
            yield "F confirmed"

        self.assertEqual(await self.execute(plan), "F confirmed")
        self.assertEqual(len(calls), 2)
        self.assertFalse(self.d.sent)

    async def test_precheck_rechecks_window_and_sequence(self):
        from unittest.mock import Mock

        from phonedive.agent import Android

        s = Mock()
        im = Image.new("RGB", (60, 120), "white")
        a = Frame(4, time.monotonic(), im, "app")
        s.pending_resume = None
        s.prefetch = asyncio.get_running_loop().create_future()
        s.prefetch.set_result(a)
        s.latest.return_value = a
        s.focus.return_value = "overlay"
        self.assertFalse(await Android.valid(s, a, "B"))
        s.focus.return_value = "app"
        self.assertTrue(await Android.valid(s, a, "B"))
        s.fresh.assert_not_called()
        b = Frame(5, time.monotonic(), Image.new("RGB", (60, 120), "black"), "app")
        s.latest.side_effect = [a, b]
        s.fresh.return_value = b
        self.assertFalse(await Android.valid(s, a, "B"))
        s.fresh.assert_called_once()

    async def test_calculation_no_device_command(self):
        async def plan(im, h, b):
            if h:
                self.assertEqual(h[0][1], "result=5")
                yield "F confirmed;"
            else:
                yield "C median 2 8;"

        self.assertEqual(await self.execute(plan), "F confirmed")
        self.assertEqual(self.d.sent, [])

    async def test_guarded_two_level_back(self):
        class Stack(Driver):
            def latest(self):
                level = sum(1 if c.startswith("T ") else -1 for c in self.sent)
                color = [10, 130, 250][level]
                if self.seq and len(self.sent) == 3:
                    color = 200
                return Frame(
                    self.tick,
                    time.monotonic(),
                    Image.new("L", (144, 288), color),
                    f"app/{level}",
                )

        for mismatch in (False, True):
            driver = Stack()
            driver.seq = int(mismatch)

            async def plan(im, h, b):
                yield ["T 20 70;", "T 70 80;", "B2|facts;", "F ok;", "F ok;"][len(h)]

            result = await run(
                driver, plan, "duplex", 6, lambda name, **kw: self.events.append(name)
            )
            self.assertEqual(result, "F ok")
            self.assertEqual(driver.sent.count("B"), 1 if mismatch else 2)
        self.assertIn("parent_mismatch", self.events)
        self.assertIn("parent_verified", self.events)

    def test_parent_must_match_content_and_window(self):
        from phonedive.duplex import returned_to_parent

        old = Image.new("L", (144, 288), 230)
        ImageDraw.Draw(old).rectangle((0, 25, 143, 85), fill=80)
        new = old.copy()
        ImageDraw.Draw(new).rectangle((0, 240, 143, 255), fill=0)
        parent = Frame(1, 0, old, "a")
        self.assertTrue(returned_to_parent(parent, Frame(2, 1, new, "a")))
        self.assertFalse(returned_to_parent(parent, Frame(2, 1, new, "b")))
        ImageDraw.Draw(new).rectangle((5, 60, 55, 80), fill=255)
        self.assertFalse(returned_to_parent(parent, Frame(2, 1, new, "a")))
        blank = Image.new("L", (144, 288), 230)
        footer = blank.copy()
        ImageDraw.Draw(footer).rectangle((0, 240, 143, 255), fill=0)
        self.assertFalse(
            returned_to_parent(Frame(1, 0, blank, "a"), Frame(2, 1, footer, "a"))
        )
