import asyncio
import json
import unittest
from unittest.mock import AsyncMock, Mock

from PIL import Image

from phonedive.bailian import Flash
from phonedive.duplex import Frame
from phonedive.voice_delta import LiveDelta, SpeechPrefix, resolve

ROWS = [
    {"text": "电影标题5 IMAX", "bounds": [15, 100, 110, 120]},
    {"text": "购票", "bounds": [180, 130, 210, 150]},
    {"text": "今天32家影院放映", "bounds": [15, 170, 170, 180]},
]
TEXT = "帮我点开电影标题五的购票页"


class VoiceDeltaTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.actor = Mock(spec=Flash)
        self.actor.complete_messages = AsyncMock(return_value="W;")
        self.frame = Frame(1, 0, Image.new("RGB", (300, 600)), "app/view")
        self.prefix = SpeechPrefix(self.actor)

    def test_identity_and_scope(self):
        self.assertEqual(resolve(TEXT, ROWS, "L"), "T 195 140")
        for rows in [ROWS[:2], ROWS + ROWS[:1], ROWS + ROWS[1:2]]:
            self.assertIsNone(resolve(TEXT, rows, "L"))
        self.assertIsNone(resolve(TEXT, ROWS, "H"))
        self.assertIsNone(resolve(TEXT.replace("五", "六"), ROWS, "L"))
        self.assertIsNone(resolve(TEXT.replace("购票", "付款"), ROWS, "L"))
        self.assertEqual(resolve("帮我点开电影标题五看看评分", ROWS, "H"), "T 62 110")

    async def test_append_and_raw_eos(self):
        self.actor.complete_messages.side_effect = ["W", "L;", "W;"]
        await self.prefix.propose(TEXT[:-3], self.frame, False, -1, ROWS)
        await self.prefix.propose(TEXT, self.frame, False, -2, ROWS)
        await self.prefix.propose(
            TEXT + "看看",
            Frame(2, 0, Image.new("RGB", (300, 600), 1), "app/view"),
            True,
            -3,
            ROWS,
        )
        a, b, c = [
            call.args[0] for call in self.actor.complete_messages.await_args_list
        ]
        self.assertEqual(a, b[: len(a)])
        self.assertEqual(b, c[: len(b)])
        self.assertEqual(b[-2]["content"], "W")
        self.assertEqual(len(b[-1]["content"]), 1)
        self.assertEqual(len(c[-1]["content"]), 2)
        self.assertEqual(json.loads(b[-1]["content"][0]["text"])["新增"], "购票页")
        with self.assertRaises(ValueError):
            await self.prefix.propose("另一个目标", self.frame, False, -4, ROWS)

    async def test_reject_chains_and_coordinates(self):
        for bad in ["L;H;", "T 180 131;", "L; 解释", ""]:
            self.actor.complete_messages.return_value = bad
            with self.assertRaises(ValueError):
                await self.prefix.propose(TEXT, self.frame, False, -1, ROWS)
            self.assertFalse(self.prefix.text)

    def worker(self):
        session = Mock(closed=False, interrupt=asyncio.Event())
        c = session.c
        c.task = None
        c.ready = True
        c.focus_pending = False
        c.stop = asyncio.Event()
        c.apps = (c.p.package,)
        c.make_actor.return_value = self.actor
        dev = c.driver_class.return_value
        dev.scroll_only = dev.supervised_cart = False
        dev.observe = AsyncMock(return_value=self.frame)
        dev.audit = asyncio.get_running_loop().create_future()
        dev.audit.set_result(ROWS)
        dev.settle = AsyncMock()
        dev.act = AsyncMock(return_value=True)
        w = LiveDelta(session)
        w.interval = 0
        return w, dev

    async def test_correction_while_checking_vetoes_old_tap(self):
        w, dev = self.worker()
        done = asyncio.Event()
        self.actor.complete_messages.return_value = "L;"

        async def check(*_):
            self.assertFalse(dev.dispatch_veto())
            w.update(TEXT + "不对换成另一个")
            self.assertTrue(dev.dispatch_veto())
            done.set()
            return False

        dev.act.side_effect = check
        w.update(TEXT)
        await asyncio.wait_for(done.wait(), 1)
        self.assertIsNone(await w.finish(TEXT + "不对换成另一个"))
        self.assertFalse(w.tapped)

    async def test_corrected_final_retains_observation_without_old_tap(self):
        w, dev = self.worker()
        confirmed = asyncio.Event()
        updated = TEXT.replace("五", "六")
        self.actor.complete_messages.return_value = "L;"

        async def verify(*_):
            w.update(updated)
            self.assertTrue(dev.dispatch_veto())
            confirmed.set()
            return False

        dev.act.side_effect = verify
        w.update(TEXT)
        await asyncio.wait_for(confirmed.wait(), 1)
        actor = await w.finish(updated)
        self.assertIs(actor, self.actor)
        self.assertFalse(w.tapped)
        self.assertEqual(len(actor.voice_history), 3)
        self.assertIn("电影标题五", str(actor.voice_history[1]))

    async def test_one_writer_and_single_early_action(self):
        w, dev = self.worker()
        receipt = asyncio.Queue()

        async def respond(messages, serial):
            receipt.put_nowait(serial)
            return "L;"

        self.actor.complete_messages.side_effect = respond
        w.update(TEXT)
        await asyncio.wait_for(receipt.get(), 1)
        w.update(TEXT + "看三家")
        await asyncio.wait_for(receipt.get(), 1)
        actor = await w.finish(TEXT + "看三家影院")
        self.assertIs(actor, self.actor)
        self.assertTrue(w.tapped)
        dev.act.assert_awaited_once()
        self.assertEqual(len(actor.voice_history), 5)

    async def test_no_dispatch_after_final_or_retraction(self):
        for retract in (True, False):
            w, dev = self.worker()
            started = asyncio.Event()

            async def infer(*args, flag=started):
                flag.set()
                await asyncio.sleep(10)
                return "L;"

            self.actor.complete_messages.side_effect = infer
            w.update(TEXT)
            await asyncio.wait_for(started.wait(), 1)
            if retract:
                w.update(TEXT.replace("五", "六"))
                self.assertTrue(w.inactive())
            self.assertIsNone(await w.finish(TEXT))
            dev.act.assert_not_awaited()

    async def test_missing_material_evidence_discards_single_frame_draft(self):
        from unittest.mock import patch

        from phonedive.review import checked_synthesis

        async def check(*args, **kw):
            if kw.get("audit"):
                await asyncio.sleep(0)
                return "MORE 无法核对距离"
            return "FINAL premature"

        with patch("phonedive.review.check_answer", side_effect=check) as reviewer:
            verdict = await checked_synthesis(
                None,
                "model",
                "查距离",
                [],
                "ready",
                [self.frame.image],
                deliberate=True,
                controller=True,
                readout=True,
                stream_final=True,
                event=Mock(),
            )
        self.assertEqual(reviewer.await_count, 2)
        self.assertEqual(verdict, "MORE 无法核对距离")
