"""GPT-Live microphone stream and a separate OpenAI visual controller."""

import asyncio
import base64
import json
import os
import re
import threading
import time
from contextlib import aclosing, suppress
from pathlib import Path

import httpx
import numpy as np
from websockets.asyncio.client import connect

from .voice import RATE, mic_blocks, wav_blocks

LIVE_URL = "wss://api.openai.com/v1/live/sessions"
LIVE_MODEL = "gpt-live-1.2"
VISION = "gpt-6.1-terra"
ASTRA = "gpt-6.3-astra"
MODELS = {"astra": ASTRA, "terra": VISION, "sol": "gpt-6.2-sol"}


def api_key():
    key = os.getenv("OPENAI_API_KEY", "").strip()
    if not key:
        try:
            key = (Path.home() / ".config/phonedive/openai.key").read_text().strip()
        except OSError:
            pass
    return key


def pcm24(block):
    # The mic and replay sources use 16 kHz in 40 ms blocks.
    sample = np.arange((len(block) * 3 + 1) // 2) * (2 / 3)
    converted = np.interp(sample, np.arange(len(block)), block)
    return np.clip(converted * 32768, -32768, 32767).astype("<i2").tobytes()


class LiveVoice:
    def __init__(self, key, emit, *, meter=None):
        self.key, self.emit = key, emit
        self.meter = meter

    async def listen(self, finish, *, live=True, wav=None):
        from .audio_meter import meter_scope

        async with meter_scope(self.meter), connect(
            LIVE_URL,
            additional_headers={"Authorization": "Bearer " + self.key},
            compression=None,
            open_timeout=12,
            close_timeout=2,
        ) as ws:
            await ws.send(
                json.dumps(
                    {
                        "type": "session.start",
                        "session": {
                            "model": LIVE_MODEL,
                            "instructions": "用户正在用中文指挥手机。听到要求可立即委派给后台，不必等待整句话。操作和答复由后台完成。不要主动说话。",
                            "audio": {
                                "format": {"type": "audio/pcm", "rate": 24000},
                                "output": {"voice": "marin"},
                            },
                            "delegation": {"type": "client"},
                        },
                    }
                )
            )
            started = json.loads(await asyncio.wait_for(ws.recv(), 15))
            if started["type"] != "session.started":
                raise RuntimeError("GPT-Live unavailable")
            async with aclosing(self.events(ws, finish, wav)) as events:
                async for event in events:
                    yield event

    async def events(self, ws, finish, wav):
        cancel = threading.Event()
        started = time.monotonic()

        async def upload():
            blocks = wav_blocks(wav) if wav else mic_blocks(cancel, finish)
            n = 0
            try:
                while not finish.is_set():
                    x = (
                        next(blocks, None)
                        if wav
                        else await asyncio.to_thread(next, blocks, None)
                    )
                    if x is None:
                        break
                    n += len(x)
                    if wav:
                        await asyncio.sleep(
                            max(0, started + n / RATE - time.monotonic())
                        )
                    if finish.is_set():
                        break
                    if self.meter is not None:
                        self.meter.push(x)
                    await ws.send(
                        json.dumps(
                            {
                                "type": "session.input_audio.append",
                                "audio": base64.b64encode(pcm24(x)).decode(),
                            }
                        )
                    )
            finally:
                cancel.set()
                if self.meter is not None:
                    self.meter.close()
                if not blocks.gi_running:
                    blocks.close()

        worker = asyncio.create_task(upload())
        reader = None
        closing = None
        last = 0
        words = ""
        try:
            yield "ready", "", 0
            while True:
                if not reader:
                    reader = asyncio.create_task(ws.recv())
                now = time.monotonic()
                timeout = max(0, closing + 15 - now) if closing else None
                if words:
                    remaining = last + 0.72 - now
                    timeout = (
                        max(0, remaining)
                        if timeout is None
                        else max(0, min(timeout, remaining))
                    )
                if closing and now >= closing + 15:
                    raise TimeoutError("GPT-Live close")
                done, _ = await asyncio.wait(
                    [reader] if closing else [reader, worker],
                    timeout=timeout,
                    return_when=asyncio.FIRST_COMPLETED,
                )
                if worker in done:
                    worker.result()
                    closing = time.monotonic()
                    await ws.send('{"type":"session.close"}')
                if words and time.monotonic() - last >= 0.72:
                    yield "final", words, time.monotonic() - started
                    words = ""
                if reader not in done:
                    continue
                event = json.loads(reader.result())
                reader = None
                kind = event["type"]
                if kind == "session.input_transcript.delta":
                    if not event["delta"].strip():
                        continue
                    words = (words + event["delta"]).strip()
                    last = time.monotonic()
                    yield "partial", words, last - started
                elif kind == "session.delegation.created":
                    self.emit("live_delegation", offset=event.get("offset_ms"))
                elif kind == "session.closed":
                    self.emit("live_usage", usage=event.get("usage"))
                    if words:
                        yield "final", words, time.monotonic() - started
                    return
                elif kind in ("error", "session.error"):
                    raise RuntimeError("GPT-Live event error")
                # Never send synthesized audio to speakers or back to the actor.
        finally:
            cancel.set()
            jobs = [j for j in (worker, reader) if j]
            for j in jobs:
                j.cancel()
            await asyncio.gather(*jobs, return_exceptions=True)
            if not closing and not ws.close_code:
                with suppress(Exception):
                    await ws.send('{"type":"session.close"}')

                    async def drain():
                        while True:
                            event = json.loads(await ws.recv())
                            if event["type"] == "session.closed":
                                self.emit("live_usage", usage=event.get("usage"))
                                break

                    await asyncio.wait_for(drain(), 2)


def convert(messages):
    out = []
    for m in messages[1:]:
        content = []
        for block in m["content"]:
            if block["type"] == "text":
                content.append({"type": "input_text", "text": block["text"]})
            elif block["type"] == "image_url":
                content.append(
                    {"type": "input_image", "image_url": block["image_url"]["url"]}
                )
            else:
                raise ValueError("unknown input")
        out.append({"role": "user", "content": content})
    return out


class IncompleteResponse(RuntimeError):
    """Keep the same failure semantics without dropping the sanitized provider code."""
    def __init__(self, code):
        super().__init__("Incomplete OpenAI response")
        self.code = code if isinstance(code, str) and re.fullmatch(r"[a-z_]{1,64}", code) else None


class LiveController:
    def __init__(self, key, emit, *, engine="terra", fast=False):
        self.model = MODELS[engine]
        self.fast = fast
        self.emit = emit
        self.client = httpx.AsyncClient(
            headers={"Authorization": "Bearer " + key}, timeout=30, http2=True
        )

    def record_usage(self, info, serial):
        usage = info.get("usage") or {}
        self.emit(
            "openai_usage",
            request=serial,
            model=info.get("model"),
            tier=info.get("service_tier"),
            written=(usage.get("input_tokens_details") or {}).get("cache_write_tokens"),
            reasoning=(usage.get("output_tokens_details") or {}).get(
                "reasoning_tokens"
            ),
            tokens=usage.get("input_tokens"),
            output=usage.get("output_tokens"),
            cached=(usage.get("input_tokens_details") or {}).get("cached_tokens"),
        )

    def body(self, messages, max_tokens):
        return {
            "model": self.model,
            "instructions": messages[0]["content"],
            "input": convert(messages),
            "stream": True,
            "store": False,
            "reasoning": {"effort": "none" if self.model == VISION else "low"},
            **({"service_tier": "fast"} if self.fast else {}),
            "max_output_tokens": max_tokens,
        }

    async def complete_messages(self, messages, serial, *, max_tokens=350):
        async with self.client.stream(
            "POST",
            "https://api.openai.com/v1/responses",
            json=self.body(messages, max_tokens),
        ) as r:
            r.raise_for_status()
            parts = []
            terminal = "stream_eof"
            code = None
            async for line in r.aiter_lines():
                if not line.startswith("data: "):
                    continue
                if line == "data: [DONE]":
                    terminal = "done_without_completion"
                    break
                e = json.loads(line[6:])
                if e["type"] == "response.output_text.delta":
                    if not parts:
                        self.emit("openai_first_delta", request=serial)
                    parts.append(e["delta"])
                elif e["type"] == "response.completed":
                    info = e["response"]
                    self.record_usage(info, serial)
                    text = "".join(parts).strip()
                    if text and info.get("status") == "completed":
                        return text
                    terminal = "empty_output" if not text else "unexpected_status"
                    break
                elif e["type"] in ("response.failed", "response.incomplete", "error"):
                    terminal = e["type"]
                    info = e.get("response") or {}
                    code = (
                        (info.get("incomplete_details") or {}).get("reason")
                        or (info.get("error") or {}).get("code")
                        or (e.get("error") or {}).get("code")
                        or e.get("code")
                    )
                    break
            # Never copy a provider error body or dispatch truncated output.
            error = IncompleteResponse(code)
            self.emit(
                "openai_interrupted",
                request=serial,
                terminal=terminal,
                code=error.code,
                has_delta=bool(parts),
            )
        raise error

    async def close(self):
        await self.client.aclose()
