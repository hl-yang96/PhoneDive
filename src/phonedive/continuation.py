"""Independent task-scoped Responses WebSockets for action and planning."""

import asyncio
import contextlib
import json
import os
import stat
from pathlib import Path

from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

from .tracks import usage


def api_key():
    value = os.getenv("OPENAI_API_KEY", "").strip()
    if value:
        return value
    path = Path.home() / ".config/phonedive/openai.key"
    try:
        with path.open(encoding="utf-8") as f:
            info = os.fstat(f.fileno())
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_uid != os.getuid()
                or info.st_mode & 0o077
            ):
                return ""
            return f.read(8192).strip()
    except (OSError, UnicodeError):
        return ""


def model_silence(response):
    """An explicit empty assistant text, never an absent, failed or refused stream."""
    if response.get("status") != "completed" or not response.get("id"):
        return False
    output = response.get("output") or []
    if len(output) != 1:
        return False
    msg = output[0]
    content = msg.get("content") or []
    return (
        msg.get("role") == "assistant"
        and msg.get("type") == "message"
        and msg.get("status", "completed") == "completed"
        and len(content) == 1
        and content[0].get("type") == "output_text"
        and content[0].get("text") == ""
    )


class _Socket:
    def __init__(self, key, log):
        self.key = key
        self.log = log
        self.socket = None
        self.parent = None
        self.disabled = False
        self.busy = False
        self.opening = None
        self._next_diag = None

    def preconnect(self):
        """Handshake only. No observations or model requests."""
        if self.opening is None and self.socket is None and self.key:
            self.opening = asyncio.create_task(self._open())

    async def _open(self):
        self.socket = await connect(
            "wss://api.openai.com/v1/responses",
            additional_headers={"Authorization": "Bearer " + self.key},
            compression=None,
            open_timeout=8,
            # Bound only the close handshake. An incomplete model response
            # still cannot commit, and the transport aborts on close timeout.
            close_timeout=0.15,
            max_size=8 << 20,
        )

    async def reset(self):
        pending, self.opening = self.opening, None
        if pending:
            pending.cancel()
            await asyncio.gather(pending, return_exceptions=True)
        self.parent = None
        sock, self.socket = self.socket, None
        if sock:
            with contextlib.suppress(OSError, WebSocketException, asyncio.TimeoutError):
                await sock.close()

    async def close(self):
        self.key = ""
        await self.reset()

    async def send(self, packet, lane, serial):
        if self.opening is not None:
            try:
                await self.opening
            finally:
                self.opening = None
        elif not self.socket:
            await self._open()
        raw = json.dumps(packet, ensure_ascii=False)
        diag, self._next_diag = self._next_diag, None
        extra = diag if isinstance(diag, dict) else {}
        self.log(
            "api_socket_request",
            images=sum(
                b["type"] == "input_image"
                for m in packet["input"]
                if m["role"] == "user"
                for b in m["content"]
            ),
            request=serial,
            lane=lane,
            continued="previous_response_id" in packet,
            size=len(raw.encode()),
            **extra,
        )
        await asyncio.wait_for(self.socket.send(raw), 10)

    async def receive(self):
        return json.loads(await asyncio.wait_for(self.socket.recv(), 32))


class PlannerContinuation(_Socket):
    """One outstanding request. Only a completed, validated plan may be reused."""

    async def complete(self, body, parent, serial):
        packet = {**body, "type": "response.create", "store": False}
        if parent:
            packet["previous_response_id"] = parent
        emitted = False
        try:
            await self.send(packet, "strategy", serial)
            while True:
                event = await self.receive()
                kind = event.get("type")
                if kind == "response.output_text.delta" and event.get("delta"):
                    if not emitted:
                        self.log("strategy_first_delta", request=serial)
                        emitted = True
                elif kind == "response.completed":
                    return event["response"]
                elif kind in ("error", "response.failed", "response.incomplete"):
                    raise RuntimeError("Incomplete planner turn")
        except (
            OSError,
            asyncio.TimeoutError,
            WebSocketException,
            RuntimeError,
            ValueError,
            KeyError,
        ) as exc:
            self.log(
                "api_socket_failure",
                lane="strategy",
                error=type(exc).__name__,
                partial=emitted,
            )
            await self.reset()
            if emitted:
                raise RuntimeError("Planner interrupted after output") from None
            return None
        except asyncio.CancelledError:
            await self.reset()
            raise


class Continuation(_Socket):
    """Only committed decisions may be parents. Never retry after a delta."""

    last_completed_id = None
    spoken_prefix = ()
    _owner = None
    _usage_only = False

    async def close(self):
        self.spoken_prefix = ()
        await super().close()

    def retire(self, job):
        """A discarded stream can finish metering, but cannot become a parent."""
        if job is self._owner and job is not None:
            self._usage_only = True

    async def tokens(self, body, request, history):
        # The ordinary body is always a complete standalone HTTP recovery point.
        if self.spoken_prefix and not getattr(request, "speech_only", False):
            body["input"] = [*self.spoken_prefix, *body["input"]]
        if self.disabled:
            return
        # A committed gesture can beat response.completed by a few ms.
        # Wait only for the transport tail, without serializing device work.
        if self.busy:
            if self._usage_only:
                # The discarded branch won't be reusable when its receipt
                # arrives. Use the independent, confirmed-history HTTP body.
                self.log("api_retired_bypass", lane="actor", request=request.serial)
                return
            until = asyncio.get_running_loop().time() + 0.12
            while self.busy and asyncio.get_running_loop().time() < until:
                await asyncio.sleep(0.008)
            if self.busy or self.disabled:
                return
        self._owner = asyncio.current_task()
        self.busy = True
        emitted = completed = False
        try:
            packet = {**body, "type": "response.create", "store": False}
            del packet["stream"]
            parent = getattr(request, "base_response", None) or self.parent
            if (
                parent
                and parent.response_id
                and parent.response_id != self.last_completed_id
            ):
                # A discarded prediction also consumes the one-response socket cache.
                # Restart from confirmed history. Never inherit the discarded guess.
                self.log("api_branch_reset", lane="actor", request=request.serial)
                parent = self.parent = None
            if parent and parent.response_id:
                packet["previous_response_id"] = parent.response_id
                # A provisional voice cursor has no committed task or journal.
                # Append the entire first confirmed user message to it once.
                if not getattr(parent, "speech_only", False):
                    packet["input"] = request.increment(history, parent)
                    if not getattr(request, "speech_only", False):
                        # Keep the exact submitted suffix, including real execution
                        # receipts, in the local replay copy for socket recovery.
                        item = packet["input"][0]
                        count, _, origin = request.messages[-1]
                        request.messages[-1] = (count, [item], origin)
                        body["input"][-1] = item
                elif self.spoken_prefix and not getattr(request, "speech_only", False):
                    packet["input"] = packet["input"][len(self.spoken_prefix) :]
            await self.send(packet, "actor", request.serial)
            tail = ""
            while True:
                event = await self.receive()
                kind = event.get("type")
                if kind == "response.output_text.delta" and event.get("delta"):
                    emitted = True
                    tail += event["delta"]
                    yield event["delta"]
                elif kind == "response.completed":
                    response = event["response"]
                    quiet = (
                        not emitted
                        and getattr(request, "allow_silence", False) is True
                        and model_silence(response)
                    )
                    if response.get("status") != "completed" or not (emitted or quiet):
                        raise RuntimeError("Incomplete API turn")
                    self.last_completed_id = response.get("id")
                    usage(self.log, "actor", response, request=request.serial)
                    u = response.get("usage") or {}
                    size = u.get("input_tokens", 0) + u.get("output_tokens", 0)
                    # Keep space for the next image and output, including slow-plan updates.
                    if ";" in tail and tail.partition(";")[2].strip():
                        self.log("api_invalid_tail", request=request.serial)
                    elif size and size < 945_000:
                        request.response_id = response.get("id")
                    else:
                        request.context_full = size >= 945_000
                        self.log("api_context_reset", tokens=size)
                    completed = True
                    if quiet:
                        request.silent = True
                        # Local transport marker only. The action loop consumes it
                        # before the writer or its counter can see an operation.
                        yield "W;"
                    return
                elif kind in ("error", "response.failed", "response.incomplete"):
                    code = (event.get("error") or {}).get("code")
                    self.log(
                        "api_rejected",
                        lane="actor",
                        missing_parent=code == "previous_response_not_found",
                    )
                    raise RuntimeError("Responses stream rejected")
        except (
            OSError,
            asyncio.TimeoutError,
            WebSocketException,
            RuntimeError,
            ValueError,
            KeyError,
        ) as exc:
            self.log(
                "api_socket_failure",
                lane="actor",
                error=type(exc).__name__,
                partial=emitted,
            )
            if emitted:
                raise ConnectionError("API stream interrupted after output") from None
            # Retry once via the independent HTTPS path, never via Codex.
            self.disabled = not isinstance(exc, RuntimeError)
        finally:
            self._owner = None
            self._usage_only = False
            self.busy = False
            if not completed:
                await self.reset()
