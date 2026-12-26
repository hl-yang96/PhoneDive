"""Opt-in DashScope streaming ASR. No retries or submission of unfinished audio."""

import asyncio
import contextlib
import json
import os
import threading
import time
import uuid

import numpy as np
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

from .voice import RATE, mic_blocks, wav_blocks
from .audio_meter import meter_scope

URL = "wss://dashscope.aliyuncs.com/api-ws/v1/inference"
MODEL = "qwen-audio-3.0-asr-flash-streaming"


class Transcript:
    def __init__(self):
        self.parts = {}
        self.sealed = set()
        self.text = ""

    def apply(self, sentence):
        if sentence.get("heartbeat") or "sentence_id" not in sentence:
            return False
        n = int(sentence["sentence_id"])
        if n in self.sealed:
            return False
        if sentence.get("sentence_end"):
            self.sealed.add(n)
        if sentence.get("sentence_begin") and not sentence.get("text"):
            return False
        self.parts[n] = sentence.get("text", "").strip()
        before = self.text
        self.text = "".join(self.parts[k] for k in sorted(self.parts))
        return self.text != before

    def final(self):
        if self.parts.keys() - self.sealed:
            raise RuntimeError("ASR ended with an unfinished sentence")
        return self.text


class BailianVoice:
    def __init__(self, *, key=None, meter=None, blocks=None):
        self.meter = meter
        self.block_source = blocks
        self.key = (key or os.environ.get("DASHSCOPE_API_KEY", "")).strip()
        if not self.key:
            raise RuntimeError("Set DASHSCOPE_API_KEY to enable cloud transcription")

    async def listen(self, finish, held=False, *, live=False, wav=None):
        try:
            async with (
                meter_scope(self.meter),
                connect(
                    URL,
                    additional_headers={"Authorization": "Bearer " + self.key},
                    compression=None,
                    open_timeout=8,
                    close_timeout=1,
                ) as ws,
                contextlib.aclosing(self.events(ws, finish, held, live, wav)) as source,
            ):
                async for event in source:
                    yield event
        except (
            OSError,
            WebSocketException,
            KeyError,
            ValueError,
            asyncio.TimeoutError,
        ):
            raise RuntimeError("Bailian audio session interrupted") from None

    async def events(self, ws, finish, held, live, wav):
        task_id = uuid.uuid4().hex

        def message(action, **payload):
            return json.dumps(
                {
                    "header": {
                        "action": action,
                        "task_id": task_id,
                        "streaming": "duplex",
                    },
                    "payload": dict(input={}, **payload),
                }
            )

        async def receive():
            msg = json.loads(await ws.recv())
            hdr = msg["header"]
            if hdr.get("task_id") != task_id or hdr["event"] == "task-failed":
                raise RuntimeError("Bailian rejected audio session")
            return hdr["event"], msg["payload"]

        await ws.send(
            message(
                "run-task",
                task_group="audio",
                task="asr",
                function="recognition",
                model=MODEL,
                parameters={"format": "pcm", "sample_rate": RATE},
            )
        )
        if (await asyncio.wait_for(receive(), 8))[0] != "task-started":
            raise RuntimeError("ASR session failed to start")
        cancel = threading.Event()
        stop = asyncio.Event()
        start = time.monotonic()

        async def upload():
            blocks = wav_blocks(wav) if wav else (self.block_source or mic_blocks)(cancel, finish)
            samples = 0
            try:
                while not (stop.is_set() or finish.is_set()):
                    data = (
                        next(blocks, None)
                        if wav
                        else await asyncio.to_thread(next, blocks, None)
                    )
                    if data is None:
                        break
                    samples += len(data)
                    if wav:
                        await asyncio.sleep(
                            max(0, start + samples / RATE - time.monotonic())
                        )
                    if stop.is_set() or finish.is_set():
                        break
                    if self.meter is not None:
                        self.meter.push(data)
                    await ws.send(
                        np.clip(data * 32768, -32768, 32767).astype("<i2").tobytes()
                    )
                    if not live and not wav and samples >= RATE * 60:
                        raise RuntimeError("voice input too long")
                await ws.send(message("finish-task"))
            finally:
                cancel.set()
                if self.meter is not None:
                    self.meter.close()
                if not blocks.gi_running:
                    blocks.close()

        worker = asyncio.create_task(upload())
        reader = None
        sentence = Transcript()
        active = False
        draining = False
        try:
            yield "ready", "", 0
            while True:
                reader = asyncio.create_task(receive())
                if not draining:
                    done, _ = await asyncio.wait(
                        [reader, worker],
                        # Silence is normal between requests. WebSocket ping
                        # and the upload worker still detect a broken transport.
                        timeout=None if live else 15,
                        return_when=asyncio.FIRST_COMPLETED,
                    )
                    if not done:
                        raise RuntimeError("ASR timeout")
                    if worker in done:
                        worker.result()
                        draining = True
                kind, payload = await asyncio.wait_for(reader, 6)
                elapsed = time.monotonic() - start
                if kind == "task-finished":
                    if not worker.done() or worker.cancelled() or worker.exception():
                        raise RuntimeError("ASR ended early")
                    yield "final", sentence.final(), elapsed
                    return
                if kind != "result-generated":
                    continue
                item = payload["output"].get("sentence", {})
                if sentence.apply(item):
                    if not active and sentence.text:
                        active = True
                        yield "start", "", elapsed
                    yield "partial", sentence.text, elapsed
                if (
                    item.get("sentence_end")
                    and not item.get("heartbeat")
                    and active
                    and not held
                    and (live or not wav)
                ):
                    if live:
                        yield "final", sentence.final(), elapsed
                        active = False
                        sentence = Transcript()
                    else:
                        stop.set()
        finally:
            cancel.set()
            for job in (worker, reader):
                if job is not None:
                    job.cancel()
                    await asyncio.gather(job, return_exceptions=True)
