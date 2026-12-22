import asyncio
import time
import unittest
from unittest.mock import AsyncMock, Mock, patch

from PIL import Image

from phonedive.duplex import Frame, run
from phonedive.review import check_answer


class ReviewTest(unittest.IsolatedAsyncioTestCase):
    def test_short_labels_from_visible_rows_only(self):
        from phonedive.review import list_labels

        image = Image.new("RGB", (520, 1200))
        rows = [
            {"bounds": [30, 300, 120, 329], "text": "星空"},
            {"bounds": [30, 320, 120, 353], "text": "星空"},
            {"bounds": [30, 12, 120, 45], "text": "状态栏"},
            {"bounds": [30, 320, 120, 333], "text": "小字"},
            {"bounds": [30, 320, 120, 353], "text": "电话123"},
        ]
        self.assertEqual(list_labels(image, rows), ("星空",))
        for key in ("phonedive_hidden", "phonedive_extract"):
            image.info = {key: ()}
            self.assertEqual(list_labels(image, rows), ())

    async def test_extraction_keeps_evidence_and_requires_independent_approval(self):
        from phonedive.review import InvalidFormat, checked_synthesis

        calls = []
        draft_started = asyncio.Event()

        async def request(client, data, synthesize, event, **kw):
            calls.append((synthesize, data.copy()))
            if synthesize:
                draft_started.set()
                return "FINAL withheld"
            if len([r for r, _ in calls if not r]) == 1:
                # Both image encoders run on worker threads. Exercise the case
                # where the draft is available before the independent veto.
                await asyncio.wait_for(draft_started.wait(), 2)
                raise InvalidFormat()
            return "STOP"

        events = []
        with patch("phonedive.review._request", request):
            verdict = await checked_synthesis(
                None,
                "model",
                "list",
                [],
                "ready",
                [Image.new("RGB", (100, 200))] * 2,
                deliberate=True,
                controller=True,
                stream_final=True,
                overlap_long=True,
                parallel_audit=True,
                extraction=True,
                event=lambda k, **kw: events.append(k),
            )
        self.assertEqual(verdict, "STOP")
        self.assertEqual(events.count("audit_format_retry"), 1)
        self.assertEqual(len(calls), 3)
        self.assertEqual(sum(w for w, _ in calls), 1)
        for _, data in calls:
            self.assertEqual(data["reasoning"]["effort"], "none")
            self.assertEqual(len(data["input"][0]["content"]), 3)

    async def test_extraction_cannot_bypass_controller(self):
        with self.assertRaises(ValueError):
            await check_answer(
                None, "m", "goal", [], "", synthesize=True, extraction=True
            )

    async def test_streamed_synthesis_never_delivers_a_partial_verdict(self):
        import json

        import httpx

        events = []
        attempts = []

        def serve(request):
            attempts.append(json.loads(request.content))
            packets = [
                {"type": "response.output_text.delta", "delta": "FINAL unverified"}
            ]
            if len(attempts) == 2:
                packets.append(
                    {
                        "type": "response.completed",
                        "response": {
                            "status": "completed",
                            "output": [
                                {
                                    "type": "message",
                                    "content": [
                                        {
                                            "type": "output_text",
                                            "text": "FINAL verified",
                                        }
                                    ],
                                }
                            ],
                        },
                    }
                )
            return httpx.Response(
                200,
                text="".join("data: " + json.dumps(x) + "\n\n" for x in packets)
                + "data: [DONE]\n",
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(serve)) as client:
            result = await check_answer(
                client,
                "m",
                "goal",
                [],
                "",
                synthesize=True,
                stream_final=True,
                event=lambda name, **kw: events.append(name),
            )
        self.assertEqual(result, "FINAL verified")
        self.assertEqual(attempts[0], attempts[1])
        self.assertTrue(attempts[0]["stream"])
        self.assertEqual(events.count("synthesis_first_delta"), 2)
        self.assertEqual(events.count("synthesis_transport_retry"), 1)
        self.assertEqual(events.count("usage"), 1)

    async def test_read_only_retry_never_replays_actions_or_audit(self):
        import httpx

        client = AsyncMock()
        reply = Mock()
        reply.json.return_value = {
            "status": "completed",
            "output": [
                {
                    "type": "message",
                    "content": [{"type": "output_text", "text": "FINAL checked"}],
                }
            ],
        }
        for synthesize in (False, True):
            client.post.reset_mock()
            client.post.side_effect = [httpx.ReadTimeout("timeout"), reply]
            operation = check_answer(
                client, "model", "goal", [], "", synthesize=synthesize
            )
            if synthesize:
                self.assertEqual(await operation, "FINAL checked")
                self.assertEqual(client.post.await_count, 2)
                self.assertEqual(*client.post.await_args_list)
            else:
                with self.assertRaises(httpx.ReadTimeout):
                    await operation
                self.assertEqual(client.post.await_count, 1)

    async def test_service_protocol(self):
        client = AsyncMock()
        reply = client.post.return_value = Mock()
        for text, expected in [
            ("MORE：漏项", "MORE 漏项"),
            ("MORE\n漏项", "MORE 漏项"),
            ("OK", "OK"),
            ("STOP", "STOP"),
        ]:
            reply.json.return_value = {
                "status": "completed",
                "output": [
                    {
                        "type": "message",
                        "content": [{"type": "output_text", "text": text}],
                    }
                ],
            }
            self.assertEqual(
                await check_answer(client, "model", "task", [], "answer"), expected
            )
        reply.json.return_value = {"status": "incomplete"}
        with self.assertRaises(RuntimeError):
            await check_answer(client, "model", "task", [], "answer")

    async def test_more_is_context_never_a_command(self):
        driver = AsyncMock()
        driver.observe.return_value = Frame(
            1, time.monotonic(), Image.new("RGB", (100, 200)), "app"
        )
        driver.valid.return_value = True

        async def plan(im, h, b):
            if h:
                self.assertEqual(h[-1][1], "T 20 40")
                yield "F complete;"
            else:
                yield "F incomplete;"

        reviewer = AsyncMock(side_effect=["MORE T 20 40", "OK"])
        outcome = await run(
            driver, plan, "duplex", 3, lambda *a, **k: None, reviewer=reviewer
        )
        self.assertEqual(outcome, "F complete")
        driver.act.assert_not_awaited()
        self.assertEqual(reviewer.await_count, 2)
        stop = AsyncMock(return_value="STOP")
        outcome = await run(
            driver, plan, "duplex", 3, lambda *a, **k: None, reviewer=stop
        )
        self.assertTrue(outcome.startswith("X "))
        driver.act.assert_not_awaited()

    async def test_review_includes_final_frame_and_separates_draft(self):
        client = AsyncMock()
        reply = client.post.return_value = Mock()
        reply.json.return_value = {
            "status": "completed",
            "output": [
                {"type": "message", "content": [{"type": "output_text", "text": "OK"}]}
            ],
        }
        frames = [Image.new("RGB", (64, 100), (i, i, i)) for i in range(21)]
        await check_answer(
            client,
            "model",
            "goal",
            [
                ("B", "real observation"),
                ("Previous draft (unverified data)", "unverified value"),
                ("Unmet task requirements", "model suggestion"),
            ],
            "answer",
            frames,
        )
        body = client.post.await_args.kwargs["json"]
        self.assertIs(body["store"], False)
        content = body["input"][0]["content"]
        self.assertEqual(len(content), len(frames) + 1)
        self.assertIn("real observation", content[0]["text"])
        self.assertNotIn("unverified value", content[0]["text"])
        self.assertNotIn("model suggestion", content[0]["text"])
        self.assertTrue(content[-1]["image_url"].startswith("data:image/jpeg;base64,"))

    async def test_last_screen_without_note_is_reviewed(self):
        driver = AsyncMock()
        images = [Image.new("RGB", (100, 200), shade) for shade in ("white", "black")]
        driver.observe.side_effect = [
            Frame(i, time.monotonic(), im, "app") for i, im in enumerate(images)
        ]
        driver.valid.return_value = True
        driver.act.return_value = True
        driver.latest = Mock(return_value=Frame(1, time.monotonic(), images[-1], "app"))

        async def plan(im, h, b):
            yield "F done;" if h else "B|first page;"

        reviewer = AsyncMock(return_value="OK")
        await run(driver, plan, "duplex", 3, lambda *a, **k: None, reviewer=reviewer)
        self.assertEqual(reviewer.await_args.args[2], images)

    async def test_visual_evidence_is_independent_of_action_notes(self):
        for flag, op, count in [
            (True, "T 45 78", 2),
            (False, "T 45 78", 1),
            (True, "W", 1),
        ]:
            driver = AsyncMock()
            images = [
                Image.new("RGB", (100, 200), shade) for shade in ("white", "black")
            ]
            frames = [
                Frame(i, time.monotonic(), im, "app") for i, im in enumerate(images)
            ]
            driver.observe.side_effect = frames
            driver.valid.return_value = driver.act.return_value = True
            driver.latest = Mock(return_value=frames[-1])

            async def plan(im, h, b, command=op):
                yield "F done;" if h else command + ";"

            reviewer = AsyncMock(return_value="OK")
            await run(
                driver,
                plan,
                "duplex",
                3,
                lambda *a, **k: None,
                reviewer=reviewer,
                visual_evidence=flag,
            )
            self.assertEqual(reviewer.await_args.args[2], images[-count:])
            self.assertEqual(reviewer.await_args.args[0], [(op, "")])

    async def test_spoken_pages_are_evidence_only_with_matching_window(self):
        for window in ("app", "other"):
            current = Frame(
                11, time.monotonic(), Image.new("RGB", (100, 200), "white"), "app"
            )
            old = Frame(
                3, time.monotonic(), Image.new("RGB", (100, 200), "black"), window
            )
            driver = AsyncMock()
            driver.observe.return_value = current
            driver.valid.return_value = True
            driver.latest = Mock(return_value=current)

            async def plan(im, h, b, expected=current.image):
                self.assertIs(im, expected)
                self.assertFalse(h)
                yield "F done;"

            reviewer = AsyncMock(return_value="OK")
            await run(
                driver,
                plan,
                "duplex",
                3,
                Mock(),
                reviewer=reviewer,
                visual_evidence=True,
                previous_pages=(old,),
            )
            self.assertEqual(
                reviewer.await_args.args[2],
                ([old.image] if window == "app" else []) + [current.image],
            )
            driver.act.assert_not_called()

    async def test_final_text_cannot_dispatch(self):
        driver = AsyncMock()
        driver.observe.return_value = Frame(
            1, time.monotonic(), Image.new("RGB", (100, 200)), "app"
        )
        driver.valid.return_value = True

        async def plan(im, h, b):
            yield "F ready;"

        outcome = await run(
            driver,
            plan,
            "duplex",
            2,
            lambda *a, **k: None,
            reviewer=AsyncMock(return_value="FINAL text; T 20 40;"),
        )
        self.assertEqual(outcome, "F text; T 20 40;")
        driver.act.assert_not_awaited()
        with self.assertRaises(RuntimeError):
            await run(
                driver,
                plan,
                "duplex",
                2,
                lambda *a, **k: None,
                reviewer=AsyncMock(return_value="OK"),
            )

    async def test_analyst_rejects_empty_verdict(self):
        client = AsyncMock()
        reply = client.post.return_value = Mock()
        reply.json.return_value = {
            "status": "completed",
            "output": [
                {"type": "message", "content": [{"type": "output_text", "text": "OK"}]}
            ],
        }
        with self.assertRaises(RuntimeError):
            await check_answer(client, "model", "goal", [], "ready", synthesize=True)

    async def test_complete_analyst_variants(self):
        client = AsyncMock()
        reply = client.post.return_value = Mock()
        for prefix in ["FINAL ", "FINAL\n", "**FINAL**："]:
            reply.json.return_value = {
                "status": "completed",
                "output": [
                    {
                        "type": "message",
                        "content": [{"type": "output_text", "text": prefix + "已核实"}],
                    }
                ],
            }
            self.assertEqual(
                await check_answer(
                    client, "model", "goal", [], "ready", synthesize=True
                ),
                "FINAL 已核实",
            )
            with self.assertRaises(RuntimeError):
                await check_answer(client, "model", "goal", [], "draft")

    async def test_retry_only_read_only_format_errors(self):
        client = AsyncMock()

        def completed(text):
            r = Mock()
            r.json.return_value = {
                "status": "completed",
                "output": [
                    {
                        "type": "message",
                        "content": [{"type": "output_text", "text": text}],
                    }
                ],
            }
            return r

        client.post.side_effect = [
            completed("no marker"),
            completed("FINAL complete"),
            completed("STOP：verification"),
            completed("X blocked"),
        ]
        for expected in ["FINAL complete", "STOP", "STOP"]:
            self.assertEqual(
                await check_answer(
                    client, "model", "task", [], "ready", synthesize=True
                ),
                expected,
            )
        self.assertEqual(client.post.await_count, 4)
        self.assertNotIn("no marker", str(client.post.await_args_list[1]))

    async def test_coverage_gate_before_synthesis(self):
        from unittest.mock import patch

        from phonedive.review import checked_synthesis

        log = Mock()
        for history, deep, checks, expected in [
            ([], True, ["FINAL short"], "FINAL short"),
            ([("N", "obs")] * 15, False, ["FINAL standard"], "FINAL standard"),
            ([("N", "obs")] * 15, True, ["MORE missing"], "MORE missing"),
            ([("N", "obs")] * 15, True, ["STOP"], "STOP"),
            ([("N", "obs")] * 15, True, ["OK", "FINAL full"], "FINAL full"),
        ]:
            with patch("phonedive.review.check_answer", side_effect=checks) as check:
                self.assertEqual(
                    await checked_synthesis(
                        None,
                        "m",
                        "task",
                        history,
                        "ready",
                        [],
                        deliberate=deep,
                        event=log,
                    ),
                    expected,
                )
                self.assertEqual(check.await_count, len(checks))
                if deep and history:
                    self.assertTrue(check.await_args_list[0].kwargs["audit"])
                    self.assertEqual(check.await_args_list[0].args[4], "")
                if expected.startswith("FINAL"):
                    self.assertTrue(check.await_args.kwargs["synthesize"])

    async def test_review_exhaustion_returns_labeled_evidence_only(self):
        driver = AsyncMock()
        frame = Frame(1, time.monotonic(), Image.new("RGB", (100, 200)), "app")
        driver.observe.return_value = frame
        driver.valid.return_value = True

        async def plan(*args):
            yield "F ready;"

        reviewer = AsyncMock(return_value="MORE unresolved")
        closeout = AsyncMock(return_value="PARTIAL 跨日价格待核")
        result = await run(
            driver, plan, "duplex", 4, Mock(), reviewer=reviewer, closeout=closeout
        )
        self.assertEqual(reviewer.await_count, 3)
        self.assertEqual(closeout.await_args.args[1], [frame.image])
        self.assertTrue(result.startswith("PARTIAL "))
        self.assertIn("跨日价格待核", result)
        driver.act.assert_not_awaited()

    async def test_only_exact_sign_in_marker_can_close_with_prior_evidence(self):
        from phonedive.review import checked_synthesis

        client = AsyncMock()
        reply = client.post.return_value = Mock()
        for text, expected in [
            ("LOGIN", "LOGIN"),
            ("LOGIN T 42 12", "STOP"),
            ("STOP verification", "STOP"),
            ("LOGIN\nSTOP", "STOP"),
        ]:
            reply.json.return_value = {
                "status": "completed",
                "output": [
                    {
                        "type": "message",
                        "content": [{"type": "output_text", "text": text}],
                    }
                ],
            }
            event = Mock()
            verdict = await checked_synthesis(
                client,
                "model",
                "task",
                [("B", "fact")] * 12,
                "",
                [],
                deliberate=True,
                event=event,
            )
            self.assertEqual(verdict, expected)
            event.assert_called_with(
                "coverage_login" if expected == "LOGIN" else "coverage_stop"
            )
        self.assertEqual(client.post.await_count, 4)

    async def test_sign_in_excludes_current_screen_and_never_resumes(self):
        for verdict, evidence in (("LOGIN", True), ("LOGIN", False), ("STOP", True)):
            driver = AsyncMock()
            frames = [
                Frame(i, time.monotonic(), Image.new("RGB", (100, 200), color), "app")
                for i, color in enumerate(("white", "black"))
            ]
            driver.observe.side_effect = frames if evidence else frames[1:]
            driver.valid.return_value = True
            driver.act.return_value = True
            driver.latest = Mock(return_value=frames[-1])

            async def plan(im, h, b, evidence=evidence):
                yield "B|public fact;" if evidence and not h else "F ready;"

            closeout = AsyncMock(return_value="PARTIAL T 10 20;")
            result = await run(
                driver,
                plan,
                "duplex",
                4,
                Mock(),
                reviewer=AsyncMock(return_value=verdict),
                closeout=closeout,
            )
            self.assertEqual(driver.act.await_count, int(evidence))
            self.assertEqual(driver.observe.await_count, 1 + int(evidence))
            if evidence and verdict == "LOGIN":
                self.assertTrue(result.startswith("PARTIAL "))
                closeout.assert_awaited_once_with(
                    [("B", "public fact")], [frames[0].image]
                )
            else:
                self.assertTrue(result.startswith("X "))
                closeout.assert_not_awaited()
