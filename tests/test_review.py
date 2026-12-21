import time
import unittest
from unittest.mock import AsyncMock, Mock

from PIL import Image

from phonedive.duplex import Frame, run
from phonedive.review import check_answer


class ReviewTest(unittest.IsolatedAsyncioTestCase):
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
        self.assertEqual(len(content), 17)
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
