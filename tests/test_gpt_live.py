import asyncio
import json
import unittest
from unittest.mock import patch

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
        voice = LiveVoice("test", lambda k, **v: outcomes.append(k))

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
