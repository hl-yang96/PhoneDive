"""Invariants of the Studio controller. No network or phone required."""

import asyncio
import time
import unittest
from dataclasses import replace
from types import SimpleNamespace

import httpx
from PIL import Image, ImageDraw

from phonedive.duplex import Frame, run
from phonedive.tracks import Strategy, Tracks, compatible


class TrackTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.events = []
        self.driver = SimpleNamespace(p=SimpleNamespace(package="allowed"))
        self.frame = Frame(
            1, time.monotonic(), Image.new("RGB", (300, 600), "white"), "list"
        )
        self.next = replace(self.frame, seq=2, window="detail")
        self.tr = Tracks(None, "model", "task", self.driver, self.log, slow=False)

    async def asyncTearDown(self):
        await self.tr.close()

    def log(self, kind, **fields):
        self.events.append((kind, fields))

    def prepare(self, frame, history):
        body = {
            "input": [
                {"content": [{}, {"type": "input_image", "image_url": "data:fake"}]}
            ]
        }
        turn = self.tr.request(frame, history)
        turn.prepare(body, "goal", history)
        self.tr.turn = turn
        return body["input"]

    async def test_lane_shutdown_overlaps_and_drains_on_failure(self):
        started = asyncio.Event()
        closed = asyncio.Event()

        async def planner_close():
            await started.wait()
            closed.set()

        async def actor_close():
            started.set()
            raise OSError("transport")

        tr = Tracks(
            None,
            "model",
            "task",
            self.driver,
            self.log,
            continuation=SimpleNamespace(close=actor_close),
            planner_continuation=SimpleNamespace(close=planner_close),
        )
        tr.journal.append("private")
        with self.assertRaises(OSError):
            await asyncio.wait_for(tr.close(), 1)
        self.assertTrue(closed.is_set())
        self.assertFalse(tr.journal)

    def test_explicit_legacy_window_only(self):
        self.tr.limit = 3
        history = []
        first = self.prepare(self.frame, [("Reserved", "temporary context")])
        history.append(("T 80 90", "a fact"))
        self.tr.commit(self.frame, history)
        second = self.prepare(self.next, history)
        self.assertEqual(second[:1], first)
        self.assertEqual(second[1]["content"], "T 80 90|a fact;")
        self.assertNotIn("a fact", second[-1]["content"][0]["text"])
        history.append(("W", ""))
        self.tr.commit(self.next, history)
        third = self.prepare(self.next, history)
        self.assertEqual(third[:3], second)
        self.assertEqual(len(third[-1]["content"]), 1)
        self.assertEqual(self.events[-1][1]["images"], 0)
        history.append(("B", "other"))
        self.tr.commit(self.next, history)
        short = self.prepare(self.frame, history)
        self.assertEqual(len(short), 1)
        self.assertIn("a fact", short[0]["content"][0]["text"])
        self.assertIn("goal", short[0]["content"][0]["text"])
        self.assertNotIn("Reserved", str(short))

    def test_idle_timeout_and_change(self):
        self.prepare(self.frame, [])
        self.tr.commit(self.frame, [("W", "")])
        self.assertTrue(self.tr.still_waiting(self.frame))
        self.assertTrue(self.tr.still_waiting(self.frame))
        self.assertFalse(self.tr.still_waiting(self.frame))
        self.assertFalse(self.tr.still_waiting(self.next))
        modified = self.frame.image.copy()
        modified.putpixel((70, 90), (0, 0, 0))
        self.assertFalse(self.tr.still_waiting(replace(self.frame, image=modified)))

    def test_uncommitted_is_not_history(self):
        self.prepare(self.frame, [])
        self.assertEqual(len(self.prepare(self.next, [])), 1)
        self.assertEqual(self.tr.journal, [])

    async def test_phase_delivery_after_evidence_and_boundaries(self):
        now = [0]
        response = [
            "DONE old\nNOW quote\nOPEN cost\nNEXT Compare totals then verify gaps"
        ]

        async def respond(request):
            return httpx.Response(
                200,
                json={
                    "status": "completed",
                    "output": [
                        {
                            "type": "message",
                            "content": [{"type": "output_text", "text": response[0]}],
                        }
                    ],
                },
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as c:
            s = self.tr.strategy = Strategy(
                c, "model", "task", self.log, lambda: now[0]
            )
            s.progress = "updated"
            s.advance()
            now[0] = 12
            await s.plan(0, 0, [], "allowed")
            self.assertEqual(s.progress, "updated")
            self.assertFalse(s.peek())
            self.assertFalse(s.phase("different")[0])
            s.stamp = now[0]
            body = self.prepare(self.frame, [])
            self.assertIn("Compare totals", body[-1]["content"][0]["text"])
            self.assertEqual(self.events[-1][1]["objective_id"], 1)
            s.advance()
            self.assertFalse(self.tr.expired())
            now[0] = 29
            self.assertTrue(s.phase("allowed")[0])
            now[0] = 31
            self.assertFalse(s.phase("allowed")[0])
            await s.plan(s.revision, 31, [], "allowed")
            for _ in range(3):
                s.advance()
            self.assertTrue(s.phase("allowed")[0])
            s.advance()
            self.assertFalse(s.phase("allowed")[0])
            rev = s.revision
            await s.plan(rev, 31, [], "allowed")
            s.advance(boundary=True)
            await s.plan(rev, 31, [], "allowed")
            self.assertFalse(s.phase("allowed")[0])
            self.assertEqual(self.events[-1][0], "strategy_stale")
            rev = s.revision
            s.advance()
            response[0] = "DONE old\nNOW quote\nOPEN cost\nNEXT REVIEW"
            await s.plan(rev, 31, [], "allowed")
            self.assertFalse(s.review or s.peek() or s.phase("allowed")[0])
            response[0] = "STOP"
            await s.plan(rev, 31, [], "allowed")
            self.assertTrue(s.halted)

    async def test_slow_suggestion(self):
        clock = [0]
        gate = asyncio.Event()
        content = ["Compare alternatives"]

        async def handler(request):
            await gate.wait()
            return httpx.Response(
                200,
                json={
                    "status": "completed",
                    "output": [
                        {
                            "type": "message",
                            "content": [{"type": "output_text", "text": content[0]}],
                        }
                    ],
                },
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            s = Strategy(c, "model", "task", self.log, lambda: clock[0])
            self.tr.strategy = s
            self.prepare(self.frame, [])
            await asyncio.sleep(0)
            self.assertFalse(s.job.done())
            self.tr.commit(self.frame, [("B", "evidence")])
            gate.set()
            await s.job
            self.assertEqual(s.peek(), "")
            self.assertEqual(self.events[-1][0], "strategy_stale")
            clock[0] = 9
            s.tick([], "allowed")
            await s.job
            self.prepare(self.frame, [])
            self.assertIn("Compare", self.tr.turn.hint)
            clock[0] = 20
            self.assertTrue(self.tr.expired())
            content[0] = "R 100 200;"
            s.tick([], "allowed")
            await s.job
            self.assertEqual(s.peek(), "")
            self.assertEqual(self.events[-1][0], "strategy_invalid")
            clock[0] = 40
            gate.clear()
            s.tick([], "allowed")
            await s.close()
            self.assertTrue(s.job.done())
            self.assertFalse(s.peek())

    async def test_skip_old_hint_without_replacing_active_advice(self):
        now = [4]
        strategy = Strategy(None, "model", "task", self.log, lambda: now[0])
        self.tr.strategy = strategy
        strategy.advice = (0, 0, "Compare the alternatives")
        strategy.stamp = 0
        self.prepare(self.frame, [])
        self.assertTrue(self.tr.turn.hint)
        now[0] = 9
        strategy.tick([], "allowed")
        self.assertIsNone(strategy.job)
        self.assertFalse(self.tr.expired())
        self.prepare(self.frame, [])
        self.assertFalse(self.tr.turn.hint)
        strategy.advance()
        self.assertFalse(strategy.peek())

    async def test_preview_fallback(self):
        async def preview(f):
            raise RuntimeError("window replaced")

        self.driver.preview = preview
        self.tr.prepare_next(reply, self.frame, "B", [("B", "")])
        await asyncio.sleep(0)
        await self.tr.consume(reply, self.frame, [], False)
        self.assertIn("preview_unavailable", [k for k, _ in self.events])

    async def test_three_misses_pause_only_the_same_app_gesture(self):
        from unittest.mock import AsyncMock

        self.driver.preview = AsyncMock(return_value=self.next)
        history = [("N", "")]
        for _ in range(3):
            self.tr.prepare_next(reply, self.frame, "N", list(history))
            await self.tr.scout
            await self.tr.consume(reply, self.frame, history, False)
        for _ in range(2):
            self.tr.prepare_next(reply, self.frame, "N", list(history))
            self.assertIsNone(self.tr.scout)
        self.assertEqual(self.driver.preview.await_count, 3)
        self.tr.prepare_next(reply, self.frame, "N", list(history))
        await self.tr.scout
        self.assertEqual(self.driver.preview.await_count, 4)
        self.tr.preview_failures[("allowed", "N")] = -2
        self.tr.discard_preview()
        self.tr.prepare_next(reply, self.frame, "B", [("B", "")])
        await self.tr.scout
        self.tr.discard_preview()
        self.driver.p.package = "other"
        self.tr.prepare_next(reply, self.frame, "N", list(history))
        await self.tr.scout
        self.assertEqual(self.driver.preview.await_count, 6)

    async def test_preview_hit_and_one_pixel_change(self):
        async def preview(f):
            return self.next

        self.driver.preview = preview
        history = [("T 100 200", "")]
        self.tr.prepare_next(reply, self.frame, "T 100 200", list(history))
        await self.tr.scout
        stream = await self.tr.consume(reply, self.next, history, False)
        self.assertEqual(await anext(stream), "!;")
        self.assertIn("preview_hit", [k for k, _ in self.events])
        self.tr.prepare_next(reply, self.frame, "T 100 200", list(history))
        await self.tr.scout
        modified = self.next.image.copy()
        modified.putpixel((50, 60), (0, 0, 0))
        changed = replace(self.next, image=modified)
        self.assertFalse(compatible(changed, self.next))
        await self.tr.consume(reply, changed, history, False)
        self.assertIn("preview_miss", [k for k, _ in self.events])
        self.assertEqual(self.tr.journal, [])

    async def test_reserved_visual_return(self):
        draw = ImageDraw.Draw(self.frame.image)
        for y in (40, 140, 240):
            draw.rectangle((40, y, 175, y + 50), fill="black")
        calls = []
        tr = self.tr
        tr.early = False
        d = self.driver
        d.latest = lambda: replace(
            self.frame,
            seq=len(calls) + 1,
            window="detail" if len(calls) % 2 else "list",
        )

        async def obs(_):
            return d.latest()

        async def act(f, cmd):
            calls.append(cmd)
            return True

        async def resume(f, reservation):
            self.assertTrue(reservation.matches(f))
            return await act(f, reservation.command)

        async def valid(*_):
            return True

        async def settle():
            pass

        async def plan(*args):
            yield {0: "V 130 90 130 190;", 1: "R 44 76|seen;", 3: "!;"}[len(calls)]

        async def review(*args):
            return "FINAL checked"

        d.observe, d.act, d.resume_checked, d.valid, d.settle = (
            obs,
            act,
            resume,
            valid,
            settle,
        )
        result = await run(
            d, plan, "duplex", 6, self.log, reviewer=review, resume=True, tracks=tr
        )
        self.assertEqual(result, "F checked")
        self.assertEqual(calls, ["T 130 90", "T 44 76", "T 130 190"])
        self.assertIn("visual_return", [k for k, _ in self.events])

    async def test_veto_while_observing_never_starts_actor(self):
        self.tr.strategy = Strategy(None, "model", "task", self.log)

        async def observe(*args):
            self.tr.strategy.halted = True
            return self.frame

        self.driver.observe = observe
        result = await run(
            self.driver, None, "duplex", 2, self.log, reviewer=True, tracks=self.tr
        )
        self.assertEqual(result, "X Planner stopped for safety")
        self.assertEqual(self.tr.serial, 0)
        self.assertIn("veto_before_request", [k for k, _ in self.events])

    async def test_veto_during_actor_cancels_stalled_stream(self):
        from unittest.mock import AsyncMock

        self.tr.strategy = Strategy(None, "model", "task", self.log)
        self.driver.observe = AsyncMock(return_value=self.frame)
        self.driver.latest = lambda: self.frame

        async def planner(*args):
            self.tr.strategy.halted = True
            await asyncio.Event().wait()
            yield "T 10 20;"

        result = await asyncio.wait_for(
            run(
                self.driver,
                planner,
                "duplex",
                2,
                self.log,
                reviewer=True,
                tracks=self.tr,
            ),
            1,
        )
        self.assertEqual(result, "X Planner stopped for safety")
        self.assertNotIn("applied", [k for k, _ in self.events])

    async def test_drift_during_audit_skips_inference(self):
        from unittest.mock import AsyncMock

        self.driver.latest = lambda: self.next
        self.driver.observe = AsyncMock(side_effect=[self.frame, self.next])
        self.driver.settle = AsyncMock()
        self.driver.valid = AsyncMock(return_value=True)
        sent = []

        async def planner(im, history, batch, req):
            sent.append(req.frame.seq)
            yield "!;"

        result = await run(
            self.driver,
            planner,
            "duplex",
            3,
            self.log,
            reviewer=AsyncMock(return_value="FINAL checked"),
            tracks=self.tr,
        )
        self.assertEqual(result, "F checked")
        self.assertEqual(sent, [self.next.seq])
        self.assertIn("drift_before_request", [k for k, _ in self.events])

    async def test_preview_during_unfinished_input(self):
        await self.check_input_overlap(False)

    async def test_review_only_cannot_tap(self):
        await self.check_input_overlap(True)

    async def check_input_overlap(self, changed):
        sent = asyncio.Event()
        calls = []
        d = self.driver

        async def preview(f):
            return self.next

        async def act(frame, cmd):
            self.assertEqual(cmd, "I query")
            d.on_motion()
            await asyncio.wait_for(sent.wait(), 2)
            self.assertEqual(calls, [])
            calls.append(cmd)
            return True

        async def plan(im, h, b, req):
            if not h:
                yield "I query;"
            else:
                sent.set()
                yield "T 50 70;" if changed and req.serial == 2 else "!;"

        async def review(*args):
            return "FINAL evidence"

        async def valid(*args):
            return True

        async def obs(base):
            return d.latest()

        async def settle():
            pass

        final = replace(self.next, image=self.next.image.copy())
        if changed:
            final.image.putpixel((50, 70), (0, 0, 0))
        d.latest = lambda: final if calls else self.frame
        d.preview, d.act, d.observe, d.valid, d.settle = (
            preview,
            act,
            obs,
            valid,
            settle,
        )
        result = await run(
            d, plan, "duplex", 3, self.log, reviewer=review, tracks=self.tr
        )
        self.assertEqual(result, "F evidence")
        names = [k for k, _ in self.events]
        self.assertLess(names.index("preview_start"), names.index("applied"))
        if changed:
            self.assertIn("preview_review_only", names)
            self.assertIn(
                ("discard", "preview_requires_review"),
                [(e, data.get("reason")) for e, data in self.events],
            )
        else:
            self.assertLess(names.index("applied"), names.index("preview_hit"))
        self.assertEqual(calls, ["I query"])

    async def test_preview_failure_verification_stops(self):
        async def preview(f):
            raise RuntimeError("verification required")

        self.driver.preview = preview
        self.tr.prepare_next(reply, self.frame, "T 1 1", [("T 1 1", "")])
        await asyncio.sleep(0)
        with self.assertRaisesRegex(RuntimeError, "verification required"):
            await self.tr.consume(reply, self.next, [], False)

    async def test_late_hint_after_completion(self):
        async def respond(request):
            await asyncio.sleep(0)
            return httpx.Response(
                200,
                json={
                    "status": "completed",
                    "output": [
                        {
                            "type": "message",
                            "content": [{"type": "output_text", "text": "old advice"}],
                        }
                    ],
                },
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as c:
            s = Strategy(c, "model", "task", self.log)
            rev = s.revision
            await s.close()
            await s.plan(rev, s.clock(), [], "allowed")
            self.assertEqual(s.peek(), "")
            self.assertEqual(self.events[-1][0], "strategy_stale")

    async def test_retired_request_can_only_deliver_usage(self):
        release = asyncio.Event()
        started = asyncio.Event()

        async def plan(im, history, batch, req):
            if req.serial == 1:
                started.set()
                await release.wait()
                yield "T 80 90;"
                self.log("usage", request=req.serial)
            else:
                yield "!;"

        self.tr.meter_retired = True
        req = self.tr.request(self.frame, [])
        stream, job = self.tr.pump(plan, req, [])
        await started.wait()
        await stream.aclose()
        self.tr.revoke(job)
        current = await self.tr.consume(plan, self.next, [], False)
        self.assertEqual(await anext(current), "!;")
        release.set()
        await job
        self.assertEqual(self.events[-1], ("usage", {"request": 1}))
        self.assertEqual(self.tr.turn.serial, 2)
        self.assertEqual(self.tr.journal, [])

    async def test_revoke_is_bounded_and_shutdown_cancels_readers(self):
        sleeper = asyncio.Event()
        jobs = [self.tr.launch(sleeper.wait()) for _ in range(4)]
        self.tr.revoke(jobs[0])
        self.tr.meter_retired = True
        self.tr.revoke(jobs[1])
        self.tr.revoke(jobs[2])
        self.tr.revoke(jobs[3])
        self.assertEqual(len(self.tr.retired), 2)
        self.tr.prepare_next(reply, self.frame, "B", [("B", "")])
        self.assertIsNone(self.tr.scout)
        await asyncio.sleep(0)
        self.assertEqual([j.cancelled() for j in jobs], [True, False, False, True])
        await self.tr.close()
        self.assertTrue(jobs[1].cancelled())
        self.assertTrue(jobs[2].cancelled())
        self.assertFalse(self.tr.retired)

    def test_preview_inherits_progress_but_never_initiates_a_plan(self):
        s = self.tr.strategy = Strategy(None, "model", "goal", self.log)
        s.progress = "checked first source"
        s.objective = (0, time.monotonic(), "allowed", "compare remaining options", 7)
        s.advice = (0, time.monotonic(), "NEXT check")
        req = self.tr.request(self.next, [("B", "seen")], speculative=True)
        self.assertEqual(req.progress, s.progress)
        self.assertEqual(req.objective_id, 7)
        self.assertEqual(req.hint, "")
        self.assertIsNone(s.job)
        s.advance(boundary=True)
        self.assertIsNone(self.tr.request(self.next, [], speculative=True).objective_id)

    def test_budget_tracks_speculation_without_modifying_history(self):
        self.tr.budget = (24, 35, time.monotonic() + 480)
        msg = self.prepare(self.frame, [])
        self.assertIn("24 actions, 35 observations", str(msg))
        req = self.tr.request(self.next, [("T 10 20", "")], speculative=True)
        self.assertIn("23 actions, 34 observations", req.budget)
        self.assertNotIn("24 actions", str(self.tr.journal))

    async def test_visual_strategy_uses_committed_frames_and_persists_progress(self):
        import json

        sent = []
        now = [0.0]

        async def respond(request):
            sent.append(json.loads(request.content)["input"][-1]["content"])
            now[0] += 4.4
            return httpx.Response(
                200,
                json={
                    "status": "completed",
                    "output": [
                        {
                            "type": "message",
                            "content": [
                                {
                                    "type": "output_text",
                                    "text": "DONE fact\nNOW public form\nOPEN price\nNEXT REVIEW",
                                }
                            ],
                        }
                    ],
                },
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as c:
            s = Strategy(c, "model", "task", self.log, lambda: now[0])
            self.tr.strategy = s
            for i in range(5):
                s.remember(
                    "prior",
                    replace(self.frame, seq=i, image=Image.new("RGB", (48, 96), i)),
                )
            s.tick([], "allowed", self.next, "15s left")
            await s.job
            parts = sent[0]
            self.assertIn("15s left", parts[0]["text"])
            self.assertEqual(
                [v["text"] for v in parts[1::2]],
                [
                    "PAST prior frame 0",
                    "PAST prior frame 1",
                    "PAST prior frame 2",
                    "PAST prior frame 3",
                    "PAST prior frame 4",
                    "CURRENT allowed frame 2",
                ],
            )
            self.assertEqual([v["type"] for v in parts[2::2]], ["input_image"] * 6)
            now[0] = 8
            self.assertEqual(s.peek(runway=5), "NEXT REVIEW")
            s.advance()
            self.assertFalse(s.review)
            self.assertFalse(s.peek())
            self.assertIn("DONE fact", s.progress)
            self.assertNotIn("REVIEW", s.progress)
            self.assertNotIn("NOW ", s.progress)
            self.assertIn("LAST OBSERVED in allowed (frame 2)", s.progress)
            req = self.tr.request(self.next, [])
            self.assertEqual(req.progress, s.progress)
            await s.job
            self.assertIn("DONE fact", sent[-1][0]["text"])
            await s.close()
            self.assertFalse(s.frames or s.progress)

    async def test_strategy_review_veto_is_read_only_and_uses_refreshed_screen(self):
        from unittest.mock import AsyncMock

        d = self.driver
        self.tr.early = False
        s = self.tr.strategy = Strategy(None, "model", "task", self.log)
        s.stamp = time.monotonic()
        refreshed = replace(
            self.next, seq=3, image=Image.new("RGB", (300, 600), "blue")
        )
        d.observe = AsyncMock(side_effect=[self.frame, self.next, refreshed])
        d.act = AsyncMock(return_value=True)
        d.settle = AsyncMock()
        d.latest = lambda: self.frame if not d.act.await_count else self.next
        d.valid = AsyncMock(return_value=False)
        review = AsyncMock(return_value="LOGIN")
        closeout = AsyncMock(return_value="PARTIAL limited")

        async def planner(im, history, batch, req):
            if history:
                s.advice = (s.revision, time.monotonic(), "NEXT REVIEW")
                s.review = True
                yield "T 60 90;"
            else:
                yield "B|public fact;"

        result = await run(
            d,
            planner,
            "duplex",
            4,
            self.log,
            reviewer=review,
            closeout=closeout,
            tracks=self.tr,
        )
        self.assertTrue(result.startswith("PARTIAL "))
        d.act.assert_awaited_once_with(self.frame, "B")
        review.assert_awaited_once_with(
            [("B", "public fact")], "ready", [self.frame.image, refreshed.image]
        )
        closeout.assert_awaited_once_with([("B", "public fact")], [self.frame.image])
        self.assertIn("strategy_review", [k for k, _ in self.events])

    async def test_queued_first_delta_must_have_arrived_by_deadline(self):
        from phonedive.tracks import ActorSilence

        async def planner(*args):
            yield ""
            await asyncio.sleep(0.05)
            yield "T 11 22;"

        self.tr.first_delta_timeout = 0.01
        stream, reader = self.tr.pump(planner, self.tr.request(self.frame, []), [])
        await reader  # the consumer was descheduled until the entire reply arrived
        with self.assertRaises(ActorSilence):
            await anext(stream)
        self.assertEqual([k for k, _ in self.events].count("actor_silent"), 1)

    async def test_timely_stop_survives_a_late_consumer(self):
        async def planner(*args):
            yield "X "
            await asyncio.sleep(0.07)
            yield "blocked;"

        self.tr.first_delta_timeout = 0.04
        stream, reader = self.tr.pump(planner, self.tr.request(self.frame, []), [])
        await reader
        self.assertEqual("".join([v async for v in stream]), "X blocked;")

    async def test_silent_actor_reobserves_without_dispatching_late_output(self):
        from unittest.mock import AsyncMock

        self.tr.first_delta_timeout = 0.04
        self.tr.meter_retired = True
        self.driver.latest = lambda: self.frame
        self.driver.observe = AsyncMock(return_value=self.frame)
        self.driver.act = AsyncMock()
        self.driver.valid = AsyncMock(return_value=True)

        async def planner(im, h, b, req):
            if req.serial == 1:
                await asyncio.sleep(0.055)
                yield "T 11 22;"
            else:
                yield "X "
                await asyncio.sleep(0.08)
                yield "blocked;"

        result = await asyncio.wait_for(
            run(
                self.driver,
                planner,
                "duplex",
                4,
                self.log,
                reviewer=True,
                tracks=self.tr,
            ),
            1,
        )
        self.assertEqual(result, "X blocked")
        self.assertEqual(self.driver.observe.await_count, 2)
        self.assertEqual([k for k, _ in self.events].count("actor_silent"), 1)
        self.driver.act.assert_not_awaited()

    async def test_exhausted_silence_preserves_evidence_without_extra_actions(self):
        from unittest.mock import AsyncMock

        self.tr.first_delta_timeout = 0.03
        self.tr.early = False
        d = self.driver
        d.observe = AsyncMock(side_effect=[self.frame, self.next, self.next, self.next])
        d.act = AsyncMock(return_value=True)
        d.settle = AsyncMock()
        d.latest = lambda: self.frame if not d.act.await_count else self.next
        closeout = AsyncMock(return_value="PARTIAL one fact")

        async def planner(im, h, b, req):
            if not h:
                yield "B|public fact;"
            else:
                await asyncio.sleep(1)
                yield "T 11 22;"

        result = await run(
            d,
            planner,
            "duplex",
            5,
            self.log,
            reviewer=True,
            tracks=self.tr,
            closeout=closeout,
        )
        self.assertTrue(result.startswith("PARTIAL "))
        d.act.assert_awaited_once_with(self.frame, "B")
        closeout.assert_awaited_once_with([("B", "public fact")], [self.frame.image])
        self.assertEqual([k for k, _ in self.events].count("actor_silent"), 3)


async def reply(*args):
    yield "!;"
