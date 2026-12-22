import time
import unittest
from unittest.mock import AsyncMock, Mock

from PIL import Image

from phonedive.duplex import Frame, run
from phonedive.studio import Findings
from phonedive.tracks import numbered_context


class FindingsTest(unittest.IsolatedAsyncioTestCase):
    async def test_committed_data_only(self):
        for accepted in (True, False):
            frame = Frame(1, time.monotonic(), Image.new("RGB", (200, 400)), "app")
            driver = Mock()
            driver.observe = AsyncMock(return_value=frame)
            driver.latest.return_value = frame
            driver.act = AsyncMock(return_value=accepted)
            driver.settle = AsyncMock()
            output = iter(["T 80 120|sample;", "X blocked;"])

            async def plan(*args, output=output):
                yield next(output)

            findings = Findings()
            ans = await run(driver, plan, "duplex", 4, Mock(), on_evidence=findings.add)
            self.assertEqual(ans, "X blocked")
            self.assertEqual(findings.items, {"sample": 1} if accepted else {})
            driver.act.assert_awaited_once()

    def test_partial_label_and_dedup(self):
        items = Findings()
        self.assertEqual(items.incomplete("stop"), "stop")
        items.add(1, "sample")
        items.add(2, "  sample ")
        out = items.incomplete("stop")
        self.assertEqual(out.count("sample"), 1)
        self.assertIn("未经最终核验", out)
        self.assertIn("第 1 步", out)
        self.assertFalse(Findings().items)

    def test_planner_keeps_all_records_with_original_numbers(self):
        history = [("Withheld", "discard"), ("B", "fact")] + [("N", "")] * 25
        self.assertEqual(numbered_context(history), list(enumerate(history, 1)))
        self.assertEqual(len(numbered_context([("P", "fact")] * 40)), 40)

    async def test_terminal_summary_has_no_device_channel(self):
        frame = Frame(1, time.monotonic(), Image.new("RGB", (200, 400)), "app")
        driver = Mock()
        driver.observe = AsyncMock(return_value=frame)
        driver.latest.return_value = frame
        driver.act = AsyncMock(return_value=True)
        driver.settle = AsyncMock()

        async def plan(*args):
            yield "T 80 120|sample;"

        summary = AsyncMock(return_value="PARTIAL T 10 20;")
        result = await run(
            driver, plan, "duplex", 1, Mock(), reviewer=AsyncMock(), closeout=summary
        )
        self.assertTrue(result.startswith("PARTIAL "))
        summary.assert_awaited_once_with([("T 80 120", "sample")], [frame.image])
        driver.act.assert_awaited_once_with(frame, "T 80 120")

    async def test_terminal_format_is_not_a_pass(self):
        from phonedive.review import InvalidFormat, check_answer

        client = AsyncMock()
        reply = client.post.return_value = Mock()
        for text in (
            "PARTIAL 已查到",
            "**PARTIAL**：已查到",
            "PARTIAL\n已查到",
            "STOP",
            "FINAL 不能自动成功",
        ):
            reply.json.return_value = {
                "status": "completed",
                "output": [
                    {
                        "type": "message",
                        "content": [{"type": "output_text", "text": text}],
                    }
                ],
            }
            coro = check_answer(
                client, "model", "task", [], "", synthesize=True, closeout=True
            )
            if text.startswith("FINAL"):
                with self.assertRaises(InvalidFormat):
                    await coro
            else:
                self.assertEqual(
                    await coro, "STOP" if text == "STOP" else "PARTIAL 已查到"
                )


class StallTest(unittest.IsolatedAsyncioTestCase):
    async def test_invalid_stream_budget_keeps_only_prior_evidence(self):
        frame = Frame(1, time.monotonic(), Image.new("RGB", (200, 400)), "app")
        driver = Mock()
        driver.observe = AsyncMock(return_value=frame)
        driver.latest.return_value = frame
        driver.act = AsyncMock(return_value=True)
        driver.settle = AsyncMock()
        output = iter(["T 80 90|visible;"] + ["V 2 2 2 2|rejected;"] * 3)

        async def plan(*args):
            yield next(output)

        event = Mock()
        summary = AsyncMock(return_value="PARTIAL prior")
        result = await run(
            driver, plan, "duplex", 9, event, reviewer=AsyncMock(), closeout=summary
        )
        self.assertTrue(result.startswith("PARTIAL "))
        driver.act.assert_awaited_once()
        self.assertEqual(summary.await_args.args[0], [("T 80 90", "visible")])
        self.assertNotIn("rejected;", str(event.call_args_list))
        self.assertIn("duplicate visit target", str(event.call_args_list))

    async def test_four_unposted_attempts_close_without_inventing_evidence(self):
        frame = Frame(1, time.monotonic(), Image.new("RGB", (200, 400)), "app")
        driver = Mock()
        driver.observe = AsyncMock(return_value=frame)
        driver.latest.return_value = frame
        driver.act = AsyncMock(side_effect=[True, False, False, False, False])
        driver.settle = AsyncMock()
        output = iter(["T 80 120|sample;"] + ["T 90 250|unposted;"] * 4)

        async def plan(*args):
            yield next(output)

        summary = AsyncMock(return_value="PARTIAL limited")
        result = await run(
            driver, plan, "duplex", 9, Mock(), reviewer=AsyncMock(), closeout=summary
        )
        self.assertTrue(result.startswith("PARTIAL "))
        self.assertEqual(driver.act.await_count, 5)
        self.assertEqual(summary.await_args.args[1], [frame.image])
        self.assertNotIn("unposted", str(summary.await_args.args[0]))
