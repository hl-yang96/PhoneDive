"""Regression tests for P0 continuation stability, diagnostics, and P1 light context."""

import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from PIL import Image

from phonedive.astra import AstraSession
from phonedive.duplex import Frame
from phonedive.native_android import Android, Observation, private_screen
from phonedive.native_memory import Journal, message
from phonedive.native_session import Conversation


class FakeVideo:
    def __init__(self, frame):
        self._frame = frame

    def latest(self):
        return (self._frame.seq, self._frame.stamp, self._frame.image)


class PrivateRuleStabilityTest(unittest.IsolatedAsyncioTestCase):
    async def test_android_private_observation_keeps_pixels_metadata_only(self):
        im = Image.new("RGB", (576, 1280), "white")
        frame = Frame(10, 1.0, im, "app/com.example.FormActivity")
        phone = SimpleNamespace(
            _focus_pipe=None,
            adb=lambda *a: b"mCurrentFocus=Window{app/com.example.FormActivity}",
        )
        dev = Android(phone, FakeVideo(frame), edge=720)
        dev.tool = object()
        dev.names = {"app": "测试应用"}
        dev.inspect = lambda f: None  # private form detected
        obs = await dev.prepare(frame, refresh=False)
        self.assertTrue(obs.private)
        self.assertEqual(obs.pixels, (324, 720))
        self.assertEqual(obs.anchors, ())
        self.assertEqual(obs.wide_rows, ())
        # Synthetic placeholder contains no real image pixels/size from the form.
        self.assertIn("data:image/jpeg;base64,", obs.image["image_url"]["url"])
        # Coordinate tap/swipe remain strictly blocked on private screens.
        sent = AsyncMock()
        res = await dev.act(obs, "T 100 200 提交", lambda: True, sent)
        self.assertIn("私人表单", res)
        sent.assert_not_called()

    async def test_normal_private_normal_keeps_actor_rules_and_continuation(self):
        events = []

        def emit(kind, **kw):
            events.append((kind, kw))

        normal_im = Image.new("RGB", (576, 1280), "black")
        priv_pic = private_screen()
        pub1 = Observation(
            Frame(1, 1.0, normal_im, "app/List"),
            [],
            "应用",
            (("筛选", 100, 100),),
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,pub1"}},
            private=False,
            pixels=(324, 720),
        )
        priv = Observation(
            Frame(2, 2.0, normal_im, "app/Form"),
            [],
            "应用",
            (),
            priv_pic,
            private=True,
            pixels=(324, 720),
        )
        pub2 = Observation(
            Frame(3, 3.0, normal_im, "app/List"),
            [],
            "应用",
            (("筛选", 100, 100),),
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,pub2"}},
            private=False,
            pixels=(324, 720),
        )
        dev = SimpleNamespace(
            apps="应用",
            edge=720,
            observe=AsyncMock(side_effect=[pub1, priv, pub2]),
            act=AsyncMock(return_value="已派发"),
            refreshed=AsyncMock(),
        )
        c = Conversation(dev, emit, None, engine="terra", delta=True)
        session = AstraSession("dummy", c.provider, engine="terra")
        actor_link = session.links["actor"]
        actor_link.socket = AsyncMock()
        planner_link = session.links["planner"] = AsyncMock()
        c.client = session
        sent_packets = []

        def make_reply(serial, text):
            return [
                {"type": "response.output_text.delta", "delta": text},
                {
                    "type": "response.completed",
                    "response": {
                        "id": f"resp-secret-{serial}",
                        "status": "completed",
                        "usage": {"input_tokens": 1000 + serial, "output_tokens": 5},
                    },
                },
            ]

        orig_send = actor_link.send

        async def send_actor(packet, lane, serial):
            sent_packets.append((serial, lane, packet))
            text = "T 100 100 详情;" if len(sent_packets) == 1 else "B;"
            actor_link.receive = AsyncMock(side_effect=make_reply(serial, text))
            return await orig_send(packet, lane, serial)

        actor_link.send = send_actor
        planner_link.receive.side_effect = make_reply(99, "计划")
        c.last_plan = asyncio.get_running_loop().time() + 100  # isolate actor

        try:
            c.update("查看列表", True)
            await c.step()
            await c.step()
            self.assertIsNone(c.before_action)
            await c.step()
            self.assertEqual(len(sent_packets), 3)
            # All 3 actor turns share identical instructions and chain previous_response_id.
            self.assertEqual(
                sent_packets[0][2]["instructions"], sent_packets[1][2]["instructions"]
            )
            self.assertEqual(
                sent_packets[1][2]["instructions"], sent_packets[2][2]["instructions"]
            )
            self.assertNotIn("previous_response_id", sent_packets[0][2])
            self.assertEqual(
                sent_packets[1][2]["previous_response_id"], "resp-secret-1"
            )
            self.assertEqual(
                sent_packets[2][2]["previous_response_id"], "resp-secret-2"
            )
            # Prompt on private turn still warns model it is a synthetic private form.
            priv_text = sent_packets[1][2]["input"][-1]["content"][0]["text"]
            self.assertIn("私人表单", priv_text)
            # Frame diagnostics are attached to observed and actor send only.
            obs_evs = [kw for k, kw in events if k == "observed"]
            send_evs = [kw for k, kw in events if k == "send" and kw["lane"] == "actor"]
            self.assertEqual([e["frame_seq"] for e in obs_evs], [1, 2, 3])
            self.assertEqual(
                [e.get("private", False) for e in obs_evs], [False, True, False]
            )
            self.assertEqual([e["frame_seq"] for e in send_evs], [1, 2, 3])
            self.assertEqual(
                [e["frame_reused"] for e in send_evs], [False, False, False]
            )
            self.assertEqual(
                [e["frame_private"] for e in send_evs], [False, True, False]
            )
            # No raw response id, key, or text leaked in diagnostic events.
            diag_dump = str(
                [
                    (k, kw)
                    for k, kw in events
                    if k in ("observed", "send", "api_socket_request")
                ]
            )
            self.assertNotIn("resp-secret-", diag_dump)
            self.assertNotIn("dummy", diag_dump)
            self.assertNotIn("查看列表", diag_dump)
        finally:
            await c.close()

    async def test_private_obs_without_pixels_falls_back_in_conversation(self):
        """Stub/alternate devices omitting pixels on private shots stay stable."""
        im = Image.new("RGB", (576, 1280), "black")
        pub = Observation(
            Frame(1, 1.0, im, "app/List"),
            [],
            "应用",
            (),
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,pub"}},
            pixels=(324, 720),
        )
        # Deliberately omit pixels (None) on private shot.
        priv = Observation(
            Frame(2, 2.0, im, "app/Form"),
            [],
            "应用",
            (),
            private_screen(),
            private=True,
            pixels=None,
        )
        dev = SimpleNamespace(
            apps="应用",
            observe=AsyncMock(side_effect=[pub, priv]),
            act=AsyncMock(return_value="已派发"),
            refreshed=AsyncMock(),
        )
        c = Conversation(dev, lambda *a, **k: None, None, engine="terra", delta=True)
        c.client = AsyncMock()
        c.last_plan = asyncio.get_running_loop().time() + 100
        seen = []

        async def fake_req(msgs, lane):
            seen.append(msgs[0]["content"])
            return "B;"

        c.request = fake_req
        c.update("查一下", True)
        await c.step()
        await c.step()
        self.assertEqual(seen[0], seen[1])
        self.assertIn("323,719", seen[1])
        # Real rotation on next normal observation updates bounds.
        rot = Observation(
            Frame(3, 3.0, im, "app/List"),
            [],
            "应用",
            (),
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,rot"}},
            pixels=(720, 324),
        )
        dev.observe.side_effect = [rot]
        await c.step()
        self.assertIn("719,323", seen[2])
        self.assertNotEqual(seen[1], seen[2])
        await c.close()

    async def test_private_obs_real_rotation_updates_pixels_via_device_edge(self):
        land_im = Image.new("RGB", (1280, 576), "black")
        port_im = Image.new("RGB", (576, 1280), "black")
        pub = Observation(
            Frame(1, 1.0, port_im, "app/List"),
            [],
            "应用",
            (),
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,pub"}},
            pixels=(324, 720),
        )
        priv_rot = Observation(
            Frame(2, 2.0, land_im, "app/Form"),
            [],
            "应用",
            (),
            private_screen(),
            private=True,
            pixels=None,
        )
        dev = SimpleNamespace(
            apps="应用",
            edge=720,
            observe=AsyncMock(side_effect=[pub, priv_rot]),
            act=AsyncMock(return_value="已派发"),
            refreshed=AsyncMock(),
        )
        c = Conversation(dev, lambda *a, **k: None, None, engine="terra", delta=True)
        c.client = AsyncMock()
        c.last_plan = asyncio.get_running_loop().time() + 100
        seen = []
        c.request = AsyncMock(
            side_effect=lambda msgs, lane: (seen.append(msgs[0]["content"]), "B;")[1]
        )
        c.update("查一下", True)
        await c.step()
        await c.step()
        self.assertIn("323,719", seen[0])
        self.assertIn("719,323", seen[1])
        await c.close()


class ContinuationDiagnosticsTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.events = []
        self.c = AstraSession(
            "secret-key",
            lambda kind, **kw: self.events.append((kind, kw)),
            engine="terra",
        )
        self.addAsyncCleanup(self.c.close)
        self.actor = self.c.links["actor"]
        self.actor.socket = AsyncMock()
        self.actor.receive = AsyncMock()
        self.actor.reset = AsyncMock()
        self.planner = self.c.links["planner"]
        self.planner.socket = AsyncMock()
        self.planner.receive = AsyncMock()
        self.planner.reset = AsyncMock()
        self.initial = [{"role": "system", "content": "rules"}, message("s0")]

    async def _call(self, history, serial, lane="actor", delta="W;"):
        channel = (
            "planner" if lane == "review" and "planner" not in self.c.busy else lane
        )
        link = self.c.links[channel]
        link.receive.side_effect = [
            {"type": "response.output_text.delta", "delta": delta},
            {
                "type": "response.completed",
                "response": {"id": f"resp-{serial}", "status": "completed"},
            },
        ]
        # Avoid leaving early-drain task pending in this unit test.
        self.c.early = False
        return await self.c.complete_lane(history, serial, lane, 350)

    def _last_diag(self):
        for kind, kw in reversed(self.events):
            if kind == "api_socket_request":
                return kw
        raise AssertionError("no api_socket_request emitted")

    async def test_distinguishes_invalidation_reasons_without_leaking_ids(self):
        # 1. Initial call: no parent.
        await self._call(self.initial, 1)
        d = self._last_diag()
        self.assertFalse(d["continued"])
        self.assertEqual(d["continuation_reason"], "initial")
        self.assertEqual((d["offset"], d["history_len"], d["prefix_len"]), (0, 1, 0))

        # 2. Normal append: continued.
        await self._call(self.initial + [message("s1")], 2)
        d = self._last_diag()
        self.assertTrue(d["continued"])
        self.assertEqual(d["continuation_reason"], "continued")
        self.assertEqual((d["offset"], d["history_len"], d["prefix_len"]), (1, 2, 1))

        # 3. Rules change (e.g. genuine orientation/bounds change).
        await self._call(
            [{"role": "system", "content": "rules-rotated"}]
            + self.initial[1:]
            + [message("s1"), message("s2")],
            3,
        )
        d = self._last_diag()
        self.assertFalse(d["continued"])
        self.assertEqual(d["continuation_reason"], "rules_changed")

        # 4. History rewritten / compaction epoch swap.
        await self._call(
            [{"role": "system", "content": "rules-rotated"}, message("summary")], 4
        )
        d = self._last_diag()
        self.assertFalse(d["continued"])
        self.assertEqual(d["continuation_reason"], "prefix_mismatch")

        # 5. Cancelled request clears parent and records reason.
        cancel_ev = asyncio.Event()

        async def wait_forever():
            cancel_ev.set()
            await asyncio.Event().wait()

        self.actor.receive.side_effect = wait_forever
        task = asyncio.create_task(
            self.c.complete_lane(
                [
                    {"role": "system", "content": "rules-rotated"},
                    message("summary"),
                    message("s3"),
                ],
                5,
                "actor",
                350,
            )
        )
        await cancel_ev.wait()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        await self._call(
            [
                {"role": "system", "content": "rules-rotated"},
                message("summary"),
                message("s3"),
            ],
            6,
        )
        d = self._last_diag()
        self.assertFalse(d["continued"])
        self.assertEqual(d["continuation_reason"], "cancelled")

        # Ensure zero sensitive fields leaked.
        serialized = str(self.events)
        self.assertNotIn("secret-key", serialized)
        self.assertNotIn("resp-", serialized)
        self.assertNotIn("summary", serialized)
        self.assertNotIn("rules-rotated", serialized)


class ActorLightContextTest(unittest.IsolatedAsyncioTestCase):
    def _img_count(self, messages):
        return sum(
            1
            for m in messages[1:]
            for b in m["content"]
            if b.get("type") == "image_url"
        )

    def test_parse_actor_image_window_validation(self):
        from phonedive.native_memory import parse_actor_image_window

        self.assertIsNone(parse_actor_image_window(None))
        self.assertIsNone(parse_actor_image_window(""))
        self.assertIsNone(parse_actor_image_window("bad"))
        self.assertIsNone(parse_actor_image_window("²:1"))
        self.assertIsNone(parse_actor_image_window("١:1"))
        self.assertIsNone(parse_actor_image_window("9" * 10000 + ":1"))
        self.assertIsNone(parse_actor_image_window("6:" + "9" * 10000))
        self.assertIsNone(parse_actor_image_window("3:3"))
        self.assertIsNone(parse_actor_image_window("1:0"))
        self.assertIsNone(parse_actor_image_window("99:5"))
        self.assertEqual(parse_actor_image_window("6:3"), (6, 3))
        self.assertEqual(parse_actor_image_window(" 64:1 "), (64, 1))

    def test_default_disabled_keeps_identical_actor_and_planner_views(self):
        j = Journal()
        for n in range(10):
            j.add(f"obs {n}", {"type": "image_url", "n": n})
        self.assertEqual(self._img_count(j.wire("r", True)), 10)
        self.assertEqual(self._img_count(j.wire("r", False)), 10)

    def test_hysteresis_keeps_prefix_stable_and_preserves_text_and_planner_images(self):
        j = Journal(actor_image_window=(6, 3))
        j.add("用户第1句定稿 查携程和去哪儿", {"type": "image_url", "n": 0})
        prev_wire = j.wire("r", True)
        trims = 0
        for n in range(1, 14):
            if n == 2:
                j.add("用户第2句定稿 改只要自动燃油SUV")
                j.receipt("已派发 点击筛选", 2, 2)
            j.add(f"obs {n}", {"type": "image_url", "n": n})
            cur_wire = j.wire("r", True)
            if cur_wire[: len(prev_wire)] != prev_wire:
                trims += 1
                self.assertEqual(self._img_count(cur_wire), 3)
            else:
                self.assertLessEqual(self._img_count(cur_wire), 6)
            # All text (goals, corrections, receipts) stays intact.
            text_blob = "\n".join(m["content"][0]["text"] for m in cur_wire[1:])
            self.assertIn("查携程和去哪儿", text_blob)
            if n >= 2:
                self.assertIn("改只要自动燃油SUV", text_blob)
                self.assertIn("已派发 点击筛选", text_blob)
            # Planner / review always retain EVERY image.
            planner_wire = j.wire("r", False)
            self.assertEqual(self._img_count(planner_wire), n + 1)
            prev_wire = cur_wire
        # 14 images with (high=6, keep=3): trims at img #7 (3 left), #11 (3 left) -> only 2 trims!
        self.assertEqual(trims, 2)

    async def test_compaction_with_light_context_keeps_latest_image_and_anchor_for_review(
        self,
    ):
        j = Journal(actor_image_window=(4, 2), actor_keep_anchor=False)
        for n in range(16):
            j.add(f"obs {n}", {"type": "image_url", "n": n})
            j.wire("r", True)
        j.usage(0, 26000)
        j.maintain(AsyncMock(return_value="保留关键价格信息"))
        await j.job
        actor_wire = j.wire("r", True)
        planner_wire = j.wire("r", False)
        # Newest frame survives in both lanes.
        self.assertIn(15, [b["n"] for m in actor_wire[1:] for b in m["content"][1:]])
        self.assertIn(15, [b["n"] for m in planner_wire[1:] for b in m["content"][1:]])
        # Anchor image survives for planner/review, dropped (text kept) for actor.
        self.assertEqual(len(planner_wire[1]["content"]), 2)
        self.assertEqual(len(actor_wire[1]["content"]), 1)

    def test_actor_keep_anchor_consistent_before_and_after_cut(self):
        j = Journal(actor_image_window=(4, 2), actor_keep_anchor=True)
        for n in range(1, 6):
            j.add(f"obs {n}", {"type": "image_url", "n": n})
        before = [b["n"] for m in j.wire("r", True)[1:] for b in m["content"][1:]]
        self.assertEqual(before, [1, 4, 5])
        j._cut(3)
        after = [b["n"] for m in j.wire("r", True)[1:] for b in m["content"][1:]]
        self.assertEqual(after, [1, 4, 5])

    def test_duplicate_frame_long_text_keeps_last_image_and_shared_measured_max(self):
        j = Journal(actor_image_window=(4, 2))
        j.add("obs 1", {"type": "image_url", "n": 1})
        j.add("obs 2", {"type": "image_url", "n": 2})
        # Many duplicate-frame text-only updates do not trigger image eviction.
        for i in range(40):
            j.add(f"repeat {i} " + "字" * 200)
        imgs = [b["n"] for m in j.wire("r", True)[1:] for b in m["content"][1:]]
        self.assertEqual(imgs, [1, 2])
        # Shared measured tracks max(actor, planner) so planner's larger input drives compaction.
        j.usage(0, 9000)  # short actor
        j.usage(0, 25000)  # full planner
        self.assertEqual(j.measured, 25000)
        j.usage(0, 8000)  # subsequent shorter actor does not lower measured
        self.assertEqual(j.measured, 25000)
        # Compaction keeps both anchor (since window never trimmed) and latest image after long text-only tail.
        j._cut(len(j.log) - 1)
        imgs_after = [b["n"] for m in j.wire("r", True)[1:] for b in m["content"][1:]]
        self.assertEqual(imgs_after, [1, 2])
        # Once the window HAS trimmed past anchor (e.g. 5 images with 4:2), compaction keeps only latest image for actor.
        j2 = Journal(actor_image_window=(4, 2), actor_keep_anchor=False)
        for n in range(1, 6):
            j2.add(f"obs {n}", {"type": "image_url", "n": n})
        j2.wire("r", True)
        for i in range(20):
            j2.add(f"repeat {i} " + "字" * 200)
        j2._cut(len(j2.log) - 1)
        self.assertEqual(
            [b["n"] for m in j2.wire("r", True)[1:] for b in m["content"][1:]], [5]
        )
        self.assertEqual(
            [b["n"] for m in j2.wire("r", False)[1:] for b in m["content"][1:]], [1, 5]
        )

    async def test_frame_diag_not_stolen_by_concurrent_planner(self):
        events = []
        im = Image.new("RGB", (576, 1280), "black")
        shot = Observation(
            Frame(7, 1.0, im, "app/List"),
            [],
            "应用",
            (),
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,pub"}},
            pixels=(324, 720),
        )
        dev = SimpleNamespace(
            apps="应用",
            edge=720,
            observe=AsyncMock(return_value=shot),
            act=AsyncMock(return_value="已派发"),
            refreshed=AsyncMock(),
        )
        c = Conversation(dev, lambda k, **kw: events.append((k, kw)), None)
        c.client = AsyncMock()
        c.request = AsyncMock(wraps=c.request)
        # Mock client completion path while keeping Conversation.request intact.
        c.client.complete_messages = AsyncMock(return_value="W")
        c.update("查一下", True)
        await c.step()
        if c.plan:
            await c.plan
        actor_sends = [kw for k, kw in events if k == "send" and kw["lane"] == "actor"]
        planner_sends = [
            kw for k, kw in events if k == "send" and kw["lane"] == "planner"
        ]
        self.assertEqual(actor_sends[0]["frame_seq"], 7)
        self.assertNotIn("frame_seq", planner_sends[0])
        await c.close()

    async def test_env_flag_enables_light_context_and_invalid_env_falls_back(self):
        with patch.dict("os.environ", {"PHONEDIVE_ACTOR_IMG_WINDOW": "5:2"}):
            c = Conversation(None, lambda *a, **k: None, None)
            self.assertEqual(c.mem.actor_image_window, (5, 2))
            await c.close()
        with patch.dict("os.environ", {"PHONEDIVE_ACTOR_IMG_WINDOW": "invalid"}):
            c = Conversation(None, lambda *a, **k: None, None)
            self.assertIsNone(c.mem.actor_image_window)
            await c.close()
        with patch.dict("os.environ", {}, clear=True):
            c = Conversation(None, lambda *a, **k: None, None)
            self.assertIsNone(c.mem.actor_image_window)
            await c.close()

    async def test_light_context_reports_prefix_mismatch_only_on_block_trim(self):
        events = []
        session = AstraSession(
            "dummy", lambda k, **kw: events.append((k, kw)), engine="terra"
        )
        self.addAsyncCleanup(session.close)
        link = session.links["actor"]
        link.socket = AsyncMock()
        link.reset = AsyncMock()
        session.early = False
        j = Journal(actor_image_window=(4, 2))
        for n in range(1, 8):
            j.add(f"obs {n}", {"type": "image_url", "image_url": {"url": f"img{n}"}})
            link.receive = AsyncMock(
                side_effect=[
                    {"type": "response.output_text.delta", "delta": "W;"},
                    {
                        "type": "response.completed",
                        "response": {"id": f"r{n}", "status": "completed"},
                    },
                ]
            )
            await session.complete_lane(j.wire("rules", True), n, "actor", 350)
        diags = [kw for k, kw in events if k == "api_socket_request"]
        self.assertEqual(
            [d["continuation_reason"] for d in diags],
            [
                "initial",
                "continued",
                "continued",
                "continued",
                "prefix_mismatch",
                "continued",
                "continued",
            ],
        )
        # Only the reset on image #5 uploads >1 image, and it uploads exactly keep=2 images.
        self.assertEqual([d["images"] for d in diags], [1, 1, 1, 1, 2, 1, 1])
