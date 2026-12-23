import asyncio
import json
import unittest
from unittest.mock import Mock, patch

import numpy as np

from phonedive.gpt_live import LiveVoice, convert, pcm24
from phonedive.native_session import message


class GPTLiveTests(unittest.IsolatedAsyncioTestCase):
    def test_audio_and_image_wire(self):
        self.assertEqual(len(pcm24(np.zeros(640))), 1920)
        msgs = [
            {"role": "system", "content": "abc"},
            message("current", {"type": "image_url", "image_url": {"url": "data:img"}}),
        ]
        self.assertEqual(
            convert(msgs)[0]["content"][1],
            {"type": "input_image", "image_url": "data:img"},
        )

    async def test_inline_input_only_and_terminal_usage(self):
        q = asyncio.Queue()

        class WS:
            close_code = None

            async def recv(self):
                return json.dumps(await q.get())

            async def send(self, raw):
                if json.loads(raw)["type"] == "session.close":
                    await q.put({"type": "session.closed", "usage": {"time": 1}})
                else:
                    for x in ("打开", "应用"):
                        await q.put(
                            {"type": "session.input_transcript.delta", "delta": x}
                        )
                    await q.put(
                        {"type": "session.output_transcript.delta", "delta": "忽略"}
                    )
                    await q.put({"type": "session.delegation.created", "offset_ms": 7})

        outcomes = []
        meter = Mock()
        voice = LiveVoice("test", lambda k, **v: outcomes.append(k), meter=meter)

        def source(_):
            yield np.zeros(640)

        with patch("phonedive.gpt_live.wav_blocks", source):
            result = [
                (k, t)
                async for k, t, _ in voice.events(WS(), asyncio.Event(), "sample")
            ]
        self.assertEqual(
            result,
            [
                ("ready", ""),
                ("partial", "打开"),
                ("partial", "打开应用"),
                ("final", "打开应用"),
            ],
        )
        self.assertEqual(outcomes, ["live_delegation", "live_usage"])
        meter.push.assert_called_once()
        np.testing.assert_array_equal(meter.push.call_args.args[0], np.zeros(640))
        meter.close.assert_called_once()

    async def test_key_does_not_cross_providers(self):
        from phonedive.native_bridge import Bridge

        with patch.dict(
            "os.environ",
            PHONEDIVE_ENGINE="gpt-live",
            OPENAI_API_KEY="test-openai",
            DEEPSEEK_API_KEY="test-legacy",
        ):
            b = Bridge()
            await b.command({"kind": "setup", "key": "test-other"})
            self.assertEqual((b.key, b.audio_key), ("test-openai", "test-openai"))

    async def test_astra_separates_asr_and_dispatches_with_explicit_fast_tier(self):
        import httpx

        from phonedive.native_bridge import Bridge
        from phonedive.native_session import Conversation

        with patch.dict(
            "os.environ",
            PHONEDIVE_ENGINE="astra",
            OPENAI_API_KEY="test-openai",
            DASHSCOPE_API_KEY="test-asr",
            DEEPSEEK_API_KEY="test-legacy",
        ):
            b = Bridge()
            await b.command({"kind": "setup", "key": "test-other"})
            self.assertEqual((b.key, b.audio_key), ("test-openai", "test-asr"))
            self.assertFalse(b.gpt_live)
            events = []
            c = Conversation(
                None,
                lambda k, **e: events.append((k, e)),
                b.key,
                engine=b.engine,
                fast=True,
            )
        await c.client.close()

        def serve(req):
            body = json.loads(req.content)
            self.assertEqual(body["model"], "gpt-6.3-astra")
            self.assertEqual(body["reasoning"], {"effort": "low"})
            self.assertEqual(body["service_tier"], "fast")
            self.assertFalse(body["store"])
            resp = {
                "status": "completed",
                "service_tier": "default",
                "usage": {
                    "input_tokens": 1200,
                    "input_tokens_details": {
                        "cached_tokens": 900,
                        "cache_write_tokens": 150,
                    },
                },
            }
            stream = [
                {"type": "response.output_text.delta", "delta": "W"},
                {"type": "response.completed", "response": resp},
            ]
            return httpx.Response(
                200, text="".join("data: " + json.dumps(e) + "\n\n" for e in stream)
            )

        c.client.client = httpx.AsyncClient(transport=httpx.MockTransport(serve))
        try:
            for lane in ["actor", "planner", "review", "memory"]:
                self.assertEqual(
                    await c.request(
                        [{"role": "system", "content": "test"}, message("ok")], lane
                    ),
                    "W",
                )
                self.assertEqual(events[-1][1]["tier"], "default")
                self.assertEqual(events[-1][1]["written"], 150)
        finally:
            await c.close()

    async def test_partial_action_never_executes_or_leaks_in_error(self):
        import httpx

        from phonedive.gpt_live import LiveController

        events = []
        c = LiveController("test", lambda k, **e: events.append((k, e)))
        await c.close()
        for final, reason, code in [
            (None, "stream_eof", None),
            (
                {
                    "type": "response.incomplete",
                    "response": {"incomplete_details": {"reason": "max_output_tokens"}},
                },
                "response.incomplete",
                "max_output_tokens",
            ),
            (
                {"type": "error", "message": "secret", "code": "secret secret"},
                "error",
                None,
            ),
            (
                {
                    "type": "response.failed",
                    "response": {
                        "error": {"code": "server_error", "message": "secret"}
                    },
                },
                "response.failed",
                "server_error",
            ),
        ]:
            stream = [{"type": "response.output_text.delta", "delta": "T 10 50 secret"}]
            if final:
                stream.append(final)
            payload = "".join("data: " + json.dumps(e) + "\n\n" for e in stream)

            def serve(req, body=payload):
                return httpx.Response(200, text=body)

            c.client = httpx.AsyncClient(transport=httpx.MockTransport(serve))
            try:
                with self.assertRaises(RuntimeError):
                    await c.complete_messages(
                        [{"role": "system", "content": "prompt"}], 2
                    )
                self.assertEqual(
                    events[-1],
                    (
                        "openai_interrupted",
                        {
                            "request": 2,
                            "terminal": reason,
                            "code": code,
                            "has_delta": True,
                        },
                    ),
                )
                self.assertNotIn("secret", str(events))
            finally:
                await c.close()
