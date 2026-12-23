"""Optional Astra Responses transport for the native Android conversation."""

import asyncio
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

    def __init__(self, key, emit, *, engine="astra", fast=False):
        super().__init__(key, emit, engine=engine, fast=fast)
        self.links = {
            name: _Socket(key, emit) for name in ("actor", "planner", "review")
        }
        self.parents = {}
        self.busy = set()
        self.early = engine == "terra"
        self.tail = None
        self.pending_plan = None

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
        if previous:
            parent, rules, prefix = previous
            if (
                (rules == instructions or lane == "review")
                and len(snapshot) > len(prefix)
                and snapshot[: len(prefix)] == prefix
            ):
                offset = len(prefix)
        body = self.body([messages[0], *snapshot[offset:]], max_tokens)
        body.pop("stream")
        body.update(type="response.create", instructions=instructions)
        if offset:
            body["previous_response_id"] = parent
        parts = []
        try:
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
                    else:
                        self.parents[channel] = (info["id"], instructions, snapshot)
                    return text
                elif kind in ("error", "response.failed", "response.incomplete"):
                    raise RuntimeError("Astra response interrupted")
        except asyncio.CancelledError:
            self.parents.pop(channel, None)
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

    async def _drain(self, link, serial, instructions, snapshot, line):
        """Account for an issued proposal once. Never retry it on tail failure."""
        self.parents.pop("actor", None)
        try:
            await asyncio.wait_for(
                self._finish_actor(link, serial, instructions, snapshot, line), 2
            )
        except asyncio.CancelledError:
            await link.reset()
            raise
        except Exception as exc:  # noqa: BLE001 - no replay after an early command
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
                return
            elif kind in ("error", "response.failed", "response.incomplete"):
                raise RuntimeError("Command tail interrupted")

    async def close(self):
        if self.tail:
            self.tail.cancel()
            await asyncio.gather(self.tail, return_exceptions=True)
            self.tail = None
        self.parents.clear()
        await asyncio.gather(*(link.close() for link in self.links.values()))
        await super().close()
