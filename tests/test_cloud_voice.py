import asyncio
import json
import os
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from phonedive.cloud_voice import BailianVoice, Transcript
from phonedive.voice import configured_voice, target


class ASRTest(unittest.IsolatedAsyncioTestCase):
    def test_revisions(self):
        t = Transcript()
        self.assertTrue(t.apply({"sentence_id": 1, "text": "甲"}))
        self.assertFalse(t.apply({"sentence_id": 1, "text": "甲", "stash": "乙"}))
        self.assertTrue(t.apply({"sentence_id": 1, "text": "乙", "sentence_end": True}))
        self.assertFalse(t.apply({"sentence_id": 1, "text": "甲"}))
        self.assertTrue(t.apply({"sentence_id": 2, "text": "丙"}))
        with self.assertRaises(RuntimeError):
            t.final()
        t.apply({"sentence_id": 2, "text": "丙", "sentence_end": True})
        self.assertEqual(t.final(), "乙丙")

    def test_config(self):
        with (
            patch.dict(os.environ, PHONEDIVE_ASR="bailian", DASHSCOPE_API_KEY=""),
            self.assertRaises(RuntimeError),
        ):
            configured_voice()
        apps = ["com.sankuai.movie"]
        self.assertEqual(target("哎，帮我打开猫眼，看看", apps), apps[0])
        self.assertIsNone(target("不要打开猫眼。", apps))

    async def test_one_clip_several_sentences(self):
        await self.run_clip(False)

    async def test_live_session_allows_silence_between_commands(self):
        await self.run_clip(True)

    async def run_clip(self, live):
        q = asyncio.Queue()

        class Socket:
            def emit(self, kind, **fields):
                q.put_nowait(
                    json.dumps(
                        {
                            "header": {"event": kind, "task_id": self.ident},
                            "payload": {"output": {"sentence": fields}},
                        }
                    )
                )

            async def send(self, data):
                if isinstance(data, bytes):
                    self.audio = data
                    self.emit("result-generated", sentence_id=1, text="开启")
                    self.emit(
                        "result-generated",
                        sentence_id=1,
                        text="打开",
                        sentence_end=True,
                    )
                else:
                    msg = json.loads(data)
                    if msg["header"]["action"] == "run-task":
                        self.ident = msg["header"]["task_id"]
                        self.emit("task-started")
                    else:
                        self.emit(
                            "result-generated",
                            sentence_id=2,
                            text="相册",
                            sentence_end=True,
                        )
                        self.emit("task-finished")

            async def recv(self):
                return await q.get()

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(os.environ, DASHSCOPE_API_KEY="test"),
        ):
            path = Path(tmp) / "voice.wav"
            buf = b"\x01\x00" * 160
            with wave.open(str(path), "wb") as f:
                f.setparams((1, 2, 16000, 0, "NONE", "NONE"))
                f.writeframes(buf)
            socket = Socket()
            wait = asyncio.wait
            waits = []

            async def monitor(*args, **kwargs):
                waits.append(kwargs["timeout"])
                return await wait(*args, **kwargs)

            self.enterContext(patch("phonedive.cloud_voice.asyncio.wait", monitor))
            events = [
                (k, v)
                async for k, v, _ in BailianVoice().events(
                    socket, asyncio.Event(), False, live, path
                )
            ]
            self.assertEqual(socket.audio, buf)
            self.assertTrue(waits)
            if live:
                self.assertEqual(set(waits), {None})
                self.assertEqual(
                    [v for k, v in events if k == "final" and v], ["打开", "相册"]
                )
                return
            self.assertEqual(set(waits), {15})
            self.assertEqual(events[-1], ("final", "打开相册"))
            self.assertEqual(sum(k == "final" for k, _ in events), 1)
