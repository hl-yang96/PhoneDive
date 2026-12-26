"""Optional Astra Responses transport for the native Android conversation."""

import asyncio
import contextlib
import json
import os
import re

from websockets.exceptions import WebSocketException

from .continuation import _Socket
from .gpt_live import LiveController

# Only the terminated, single-action grammar is eligible. Text entry and
# confirmation remain on the complete-response path.
_ACTION = re.compile(
    r"(?:[BNPHRKVWF]|J [1-4]|A [^;；\r\n]{1,80}|"
    r"T [0-9]{1,4} [0-9]{1,4} [^;；\r\n]{1,80}|"
    r"S [0-9]{1,4}(?: [0-9]{1,4}){3})[;；]"
)


class AstraSession(LiveController):
    """Use a separate connection-local parent for each recurring lane.

    Previous model outputs are proposals. Only phone receipts confirm dispatch.
    Local snapshots remain complete for compaction and transport recovery.
    """

    # Bound the trade-off between a cold visual review and waiting for a
    # reusable in-flight prefix. This never delays actor or planner requests.
    review_grace = 0.75
    min_saved_bytes = 512 * 1024

    def __init__(self, key, emit, *, engine="astra", fast=False, actor_stateless=None):
        super().__init__(key, emit, engine=engine, fast=fast)
        self.links = {
            name: _Socket(key, emit) for name in ("actor", "planner", "review")
        }
        self.parents = {}
        self.reset_reasons = {}
        self.busy = set()
        self.early = engine == "terra"
        if actor_stateless is None:
            actor_stateless = os.getenv("PHONEDIVE_ACTOR_STATELESS") == "1"
        self.actor_stateless = bool(actor_stateless)
        self.tail = None
        self.pending_plan = None
        self._http_tails = set()
        self._last_http_prefix = None

    def preconnect(self):
        for link in self.links.values():
            link.preconnect()

    async def _await_prefix(self, messages, serial):
        pending = self.pending_plan
        if not pending:
            return
        prefix, ready = pending
        if (
            not prefix
            or len(messages) <= len(prefix) + 1
            or messages[1 : 1 + len(prefix)] != prefix
        ):
            return
        saved = sum(
            len(block["image_url"]["url"])
            for entry in prefix
            for block in entry["content"]
            if block["type"] == "image_url"
        )
        if saved < self.min_saved_bytes:
            return
        clock = asyncio.get_running_loop().time
        start = clock()
        try:
            await asyncio.wait_for(ready.wait(), self.review_grace)
        except asyncio.TimeoutError:
            pass
        self.emit(
            "review_prefix_wait",
            request=serial,
            image_bytes=saved,
            elapsed=round(clock() - start, 4),
            ready=ready.is_set(),
        )

    async def complete_lane(self, messages, serial, lane, max_tokens):
        if lane == "actor" and self.actor_stateless:
            images = sum(
                b.get("type") == "image_url" for m in messages[1:] for b in m["content"]
            )
            prev = self._last_http_prefix
            prefix_len = 0
            if prev is not None:
                for a, b in zip(prev, messages):
                    if a == b:
                        prefix_len += 1
                    else:
                        break
                reason = (
                    "continued"
                    if prefix_len == len(prev) and len(messages) > len(prev)
                    else "block_reset"
                )
            else:
                reason = "initial"
            self._last_http_prefix = list(messages)
            self.emit(
                "api_http_fast_request",
                request=serial,
                lane=lane,
                images=images,
                history_len=len(messages) - 1,
                prefix_len=prefix_len,
                continuation_reason=reason,
            )
            if not self.early or "complete_messages" in self.__dict__:
                return await self.complete_messages(
                    messages, serial, max_tokens=max_tokens
                )
            return await self._complete_http_actor(messages, serial, max_tokens)
        if lane == "actor" and self.tail:
            # Only the tail reads the socket until the stream is closed.
            await asyncio.shield(self.tail)
        channel = "planner" if lane == "review" else lane
        if lane == "review" and channel in self.busy:
            # Only a matching, large visual journal can repay the wait. A
            # cancelled review must never cancel the independent planner.
            await self._await_prefix(messages, serial)
        if lane == "review" and channel in self.busy:
            channel = "review"
        if channel not in self.links or channel in self.busy:
            return await self.complete_messages(messages, serial, max_tokens=max_tokens)
        self.busy.add(channel)
        if lane == "planner":
            self.pending_plan = (messages[1:-1], asyncio.Event())
        try:
            return await self._stream(messages, serial, lane, max_tokens, channel)
        finally:
            self.busy.discard(channel)
            if lane == "planner":
                self.pending_plan[1].set()
                self.pending_plan = None

    async def _stream(self, messages, serial, lane, max_tokens, channel):
        link = self.links[channel]
        instructions = messages[0]["content"]
        snapshot = messages[1:]
        if lane == "planner":
            # The final instruction is repeated on every plan, outside the journal.
            instructions += "\n" + snapshot[-1]["content"][0]["text"]
            snapshot = snapshot[:-1]
        if channel != "review":
            instructions += (
                "\n历史助手输出只代表当时的提议，是否执行以操作回执和最新图为准。"
            )
        previous = self.parents.get(channel)
        offset = 0
        prefix_len = 0
        if previous:
            parent, rules, prefix = previous
            prefix_len = len(prefix)
            if not (rules == instructions or lane == "review"):
                reason = "rules_changed"
            elif len(snapshot) < prefix_len or snapshot[:prefix_len] != prefix:
                reason = "prefix_mismatch"
            elif len(snapshot) == prefix_len:
                reason = "not_longer"
            else:
                offset = prefix_len
                reason = "continued"
        else:
            reason = self.reset_reasons.get(channel, "initial")
        body = self.body([messages[0], *snapshot[offset:]], max_tokens)
        body.pop("stream")
        body.update(type="response.create", instructions=instructions)
        if offset:
            body["previous_response_id"] = parent
        parts = []
        try:
            link._next_diag = {
                "continuation_reason": reason,
                "offset": offset,
                "history_len": len(snapshot),
                "prefix_len": prefix_len,
            }
            await link.send(body, lane, serial)
            while True:
                event = await link.receive()
                kind = event["type"]
                if kind == "response.output_text.delta" and event.get("delta"):
                    if not parts:
                        self.emit("openai_first_delta", request=serial)
                    parts.append(event["delta"])
                    if (
                        lane == "actor"
                        and self.early
                        and event["delta"].rstrip().endswith((";", "；"))
                    ):
                        line = "".join(parts).strip()
                        if _ACTION.fullmatch(line):
                            self.emit("actor_ready", request=serial)
                            self.tail = asyncio.create_task(
                                self._drain(link, serial, instructions, snapshot, line)
                            )
                            return line
                elif kind == "response.completed":
                    info = event["response"]
                    self.record_usage(info, serial)
                    text = "".join(parts).strip()
                    if not text or info.get("status") != "completed":
                        raise RuntimeError("Incomplete Astra response")
                    if (
                        lane == "actor"
                        and self.early
                        and re.search(r"[;；]\s*[A-Z](?:\s|[;；]|$)", text)
                    ):
                        raise RuntimeError("Multiple proposals")
                    if lane == "review":
                        # A review includes extra archived frames and may say
                        # "continue". Never treat those frames as the live tail.
                        self.parents.pop(channel, None)
                        self.reset_reasons[channel] = "review_consumed"
                    else:
                        self.parents[channel] = (info["id"], instructions, snapshot)
                        self.reset_reasons.pop(channel, None)
                    return text
                elif kind in ("error", "response.failed", "response.incomplete"):
                    raise RuntimeError("Astra response interrupted")
        except asyncio.CancelledError:
            self.parents.pop(channel, None)
            self.reset_reasons[channel] = "cancelled"
            await link.reset()
            raise
        except (
            WebSocketException,
            OSError,
            asyncio.TimeoutError,
            ValueError,
            KeyError,
            RuntimeError,
        ) as exc:
            self.parents.pop(channel, None)
            self.reset_reasons[channel] = "socket_error"
            await link.reset()
            self.emit(
                "api_socket_failure",
                request=serial,
                lane=lane,
                partial=bool(parts),
                error=type(exc).__name__,
            )
            if parts:
                raise
            return await self.complete_messages(messages, serial, max_tokens=max_tokens)
        finally:
            link._next_diag = None

    async def _drain(self, link, serial, instructions, snapshot, line):
        """Account for an issued proposal once. Never retry it on tail failure."""
        self.parents.pop("actor", None)
        self.reset_reasons["actor"] = "tail_pending"
        try:
            await asyncio.wait_for(
                self._finish_actor(link, serial, instructions, snapshot, line), 2
            )
        except asyncio.CancelledError:
            self.reset_reasons["actor"] = "tail_cancelled"
            await link.reset()
            raise
        except Exception as exc:  # noqa: BLE001 - no replay after an early command
            self.reset_reasons["actor"] = "tail_error"
            await link.reset()
            self.emit("actor_tail_error", request=serial, error=type(exc).__name__)
        finally:
            self.emit("actor_tail_done", request=serial)
            self.tail = None

    async def _finish_actor(self, link, serial, instructions, snapshot, line):
        extra = False
        while True:
            event = await link.receive()
            kind = event["type"]
            if kind == "response.output_text.delta":
                extra |= bool(event.get("delta", "").strip())
            elif kind == "response.output_text.done":
                extra |= event.get("text", line).strip() != line
            elif kind == "response.completed":
                info = event["response"]
                self.record_usage(info, serial)
                if extra or info.get("status") != "completed":
                    raise RuntimeError("Invalid command tail")
                self.parents["actor"] = (info["id"], instructions, snapshot)
                self.reset_reasons.pop("actor", None)
                return
            elif kind in ("error", "response.failed", "response.incomplete"):
                raise RuntimeError("Command tail interrupted")

    async def _complete_http_actor(self, messages, serial, max_tokens):
        """Stream stateless HTTP/2 SSE and return early on a terminated single action."""
        cm = self.client.stream(
            "POST",
            "https://api.openai.com/v1/responses",
            json=self.body(messages, max_tokens),
        )
        r = await cm.__aenter__()
        handed_off = False
        parts = []
        terminal = "stream_eof"
        code = None
        try:
            r.raise_for_status()
            lines = r.aiter_lines()
            async for raw in lines:
                if not raw.startswith("data: "):
                    continue
                if raw == "data: [DONE]":
                    terminal = "done_without_completion"
                    break
                e = json.loads(raw[6:])
                kind = e["type"]
                if kind == "response.output_text.delta" and e.get("delta"):
                    if not parts:
                        self.emit("openai_first_delta", request=serial)
                    parts.append(e["delta"])
                    if self.early and e["delta"].rstrip().endswith((";", "；")):
                        line = "".join(parts).strip()
                        if _ACTION.fullmatch(line):
                            self.emit("actor_ready", request=serial)
                            task = asyncio.create_task(
                                self._drain_http(cm, lines, serial, line)
                            )
                            self._http_tails.add(task)
                            task.add_done_callback(self._http_tails.discard)
                            handed_off = True
                            return line
                elif kind == "response.completed":
                    info = e["response"]
                    self.record_usage(info, serial)
                    text = "".join(parts).strip()
                    if text and info.get("status") == "completed":
                        if self.early and re.search(
                            r"[;；]\s*[A-Z](?:\s|[;；]|$)", text
                        ):
                            raise RuntimeError("Multiple proposals")
                        return text
                    terminal = "empty_output" if not text else "unexpected_status"
                    break
                elif kind in ("response.failed", "response.incomplete", "error"):
                    terminal = kind
                    info = e.get("response") or {}
                    code = (
                        (info.get("incomplete_details") or {}).get("reason")
                        or (info.get("error") or {}).get("code")
                        or (e.get("error") or {}).get("code")
                        or e.get("code")
                    )
                    break
            self.emit(
                "openai_interrupted",
                request=serial,
                terminal=terminal,
                code=code
                if isinstance(code, str) and re.fullmatch(r"[a-z_]{1,64}", code)
                else None,
                has_delta=bool(parts),
            )
            raise RuntimeError("Incomplete OpenAI response")
        finally:
            if not handed_off:
                await cm.__aexit__(None, None, None)

    async def _drain_http(self, cm, lines, serial, line):
        """Finish an early-dispatched HTTP/2 SSE stream and record usage once."""
        try:
            await asyncio.wait_for(self._finish_http_actor(lines, serial, line), 5.0)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - no replay after early dispatch
            self.emit("actor_tail_error", request=serial, error=type(exc).__name__)
        finally:
            with contextlib.suppress(Exception):
                await cm.__aexit__(None, None, None)
            self.emit("actor_tail_done", request=serial)

    async def _finish_http_actor(self, lines, serial, line):
        extra = False
        async for raw in lines:
            if not raw.startswith("data: "):
                continue
            if raw == "data: [DONE]":
                raise RuntimeError("Command tail interrupted")
            event = json.loads(raw[6:])
            kind = event["type"]
            if kind == "response.output_text.delta":
                extra |= bool(event.get("delta", "").strip())
            elif kind == "response.output_text.done":
                extra |= event.get("text", line).strip() != line
            elif kind == "response.completed":
                info = event["response"]
                self.record_usage(info, serial)
                if extra or info.get("status") != "completed":
                    raise RuntimeError("Invalid command tail")
                return
            elif kind in ("error", "response.failed", "response.incomplete"):
                raise RuntimeError("Command tail interrupted")
        raise RuntimeError("Command tail interrupted")

    async def close(self):
        jobs = [t for t in (self.tail, *self._http_tails) if t]
        for job in jobs:
            job.cancel()
        if jobs:
            await asyncio.gather(*jobs, return_exceptions=True)
        self.tail = None
        self._http_tails.clear()
        self._last_http_prefix = None
        self.parents.clear()
        self.reset_reasons.clear()
        await asyncio.gather(*(link.close() for link in self.links.values()))
        await super().close()
