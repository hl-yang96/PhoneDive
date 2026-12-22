"""One video reader, one serialized device writer, no speculative input."""

import asyncio
import time
from dataclasses import dataclass

import numpy as np
from PIL import Image

from .readiness import dim_overlay, placeholders
from .runtime import grid
from .scan import delta


@dataclass(frozen=True)
class Ticket:
    task: int
    action: int
    frame: int


def readable(image):
    """Reject empty white sheets and flat/blurred transitions before OCR."""
    if placeholders(image):
        return False
    a = np.asarray(grid(image), dtype=np.int16)[48:248]
    return np.mean(np.abs(np.diff(a, axis=1)) > 24) >= 0.007


def minor_chroma(source, final):
    """Allow only read-only paging or review on sparse H.264 chroma noise."""
    from PIL import ImageChops

    if (
        not source.window
        or source.window != final.window
        or source.seq >= final.seq
        or source.stamp >= final.stamp
        or source.image.size != final.image.size
        or source.image.mode != final.image.mode
        or any(
            im.info.get(k)
            for im in (source.image, final.image)
            for k in ("phonedive_hidden", "phonedive_extract")
        )
    ):
        return False
    diff = ImageChops.difference(
        source.image.convert("RGB"), final.image.convert("RGB")
    )
    if any(hi >= 72 for _, hi in diff.getextrema()) or any(
        hi >= 32 for _, hi in diff.reduce(3).getextrema()
    ):
        return False
    luma = ImageChops.difference(source.image.convert("L"), final.image.convert("L"))
    return (
        luma.reduce(3).getextrema()[1] < 18
        and sum(luma.histogram()[32:]) <= luma.width * luma.height * 0.0001
    )


def raster_jitter(source, final):
    """At most one pixel of vertical movement after braking; pair with exact OCR."""
    if (
        not source.window
        or source.window != final.window
        or source.image.size != final.image.size
        or source.seq >= final.seq
        or source.stamp >= final.stamp
        or any(
            im.info.get(k)
            for im in (source.image, final.image)
            for k in ("phonedive_hidden", "phonedive_extract")
        )
    ):
        return False
    a, b = (
        np.asarray(im.convert("L"), dtype=np.int16)
        for im in (source.image, final.image)
    )
    if np.abs(a - b).mean() > 4 or np.mean(np.abs(a - b) > 42) > 0.019:
        return False
    for x, y in ((a, b), (b, a)):
        lo = np.minimum(np.minimum(y[:-2], y[2:]), y[1:-1])
        hi = np.maximum(np.maximum(y[:-2], y[2:]), y[1:-1])
        residual = np.maximum(lo - x[1:-1], x[1:-1] - hi)
        if (
            residual.max() > 110
            or np.mean(residual > 40) > 0.0008
            or np.abs(x[[0, -1]] - y[[0, -1]]).max() > 25
        ):
            return False
    return True


def displacement(source, final, direction):
    """Estimate a small vertical scroll from three separate textured bands.

    Only the braked tail is eligible. All three bands must agree, with no
    second plausible match. Returns a pixel displacement or None.
    """
    if (
        direction not in ("N", "P")
        or not source.window
        or source.window != final.window
        or source.seq >= final.seq
        or source.stamp >= final.stamp
        or source.image.size != final.image.size
        or any(
            im.info.get(k)
            for im in (source.image, final.image)
            for k in ("phonedive_hidden", "phonedive_extract")
        )
    ):
        return None
    w, h = source.image.size
    if w < 120 or h < 300:
        return None
    a, b = (
        np.asarray(
            im.convert("L").resize((64, h), Image.Resampling.BILINEAR), dtype=np.int16
        )[:, 4:-4]
        for im in (source.image, final.image)
    )
    r = h // 9
    shifts = np.arange(-r, r + 1)
    matches = []
    for offset in (0.26, 0.47, 0.68):
        y = int(h * offset)
        k = h // 16
        patch = a[y : y + k]
        if patch.std() < 12:
            return None
        stack = np.lib.stride_tricks.sliding_window_view(
            b[y - r : y + k + r], k, axis=0
        ).transpose(0, 2, 1)
        errors = np.abs(stack - patch).mean(axis=(1, 2))
        i = int(np.argmin(errors))
        dy = int(shifts[i])
        if errors[i] > 4 or errors[np.abs(shifts - dy) > 3].min() < max(
            5, 2 * errors[i]
        ):
            return None
        matches.append(dy)
    dy = matches[0]
    if len(set(matches)) != 1 or not (0 < (dy if direction == "P" else -dy) <= r):
        return None
    # Reject reorders, overlays and unrelated changes between anchor bands.
    lo, hi = h // 5, 4 * h // 5
    diff = np.abs(a[lo:hi] - b[lo + dy : hi + dy])
    if diff.mean() > 2.5 or np.mean(diff > 22) > 0.003:
        return None
    return dy


def retarget(source, final, dy, command):
    """Use only plain taps on unique, fully visible, unchanged row patches."""
    if not command.startswith("T "):
        return None
    x, y = map(int, command.split()[1:])
    w, h = source.image.size
    r = max(18, h // 24)
    if not (
        20 < x < w - 20
        and min(y, y + dy) > h * 0.23 + r
        and max(y, y + dy) < h * 0.77 - r
    ):
        return None
    a, b = (
        np.asarray(im.convert("RGB"), dtype=np.int16)
        for im in (source.image, final.image)
    )
    patch = a[y - r : y + r, x - 20 : x + 20]
    if patch.std() < 16 or np.ptp(patch, axis=0).mean() < 10:
        return None
    diff = np.abs(b[y + dy - r : y + dy + r, x - 20 : x + 20] - patch)
    if diff.max() > 45 or diff.mean() > 3 or np.mean(diff > 17) > 0.003:
        return None
    # Check the whole row, including nearby control labels. A repeated icon
    # isn't sufficient evidence even when the scroll estimate is excellent.
    row = a[y - r : y + r, ::6]
    dest = b[y + dy - r : y + dy + r, ::6]
    if np.mean(np.abs(dest - row) > 20) > 0.004:
        return None
    search = b[:, x - 20 : x + 20 : 4].mean(axis=2)
    key = patch[:, ::4].mean(axis=2)
    for i in range(0, h - 2 * r + 1, 64):
        spans = np.lib.stride_tricks.sliding_window_view(
            search[i : i + 64 + 2 * r - 1], 2 * r, axis=0
        )
        costs = np.abs(spans.transpose(0, 2, 1) - key).mean(axis=(1, 2))
        if np.any((costs < 6) & (np.abs(np.arange(len(costs)) + i + r - y - dy) > r)):
            return None
    return f"T {x} {y + dy}"


class Pipeline:
    """Latest frame wins. Only this queue consumer calls the driver."""

    def __init__(self, driver, event, level, task):
        self.driver, self.event, self.level = driver, event, level
        self.task = task
        self.action = 0
        self.frozen = False
        self.slots = asyncio.Semaphore(2)
        self.queue = asyncio.Queue(1)
        self.changed = asyncio.Event()
        self.frame = None
        self.previous = None
        self.reader = asyncio.create_task(self.watch())
        self.writer = asyncio.create_task(self.execute())

    def ticket(self, frame):
        return Ticket(self.task, self.action, frame.seq)

    def valid(self, ticket):
        return not self.frozen and (ticket.task, ticket.action) == (
            self.task,
            self.action,
        )

    def freeze(self):
        if not self.frozen:
            self.frozen = True
            self.task += 1
            self.changed.set()
            self.event("dispatch_frozen", version=self.task)

    async def watch(self):
        seq = -1
        while not self.frozen:
            if seq >= 0 and not await asyncio.to_thread(self.driver.v.wait, seq, 0.08):
                continue
            f = self.driver.latest()
            if f.seq <= seq:
                await asyncio.sleep(0.01)
                continue
            self.previous, self.frame = self.frame, f
            seq = f.seq
            self.changed.set()

    async def sample(self, base, op):
        prev = grid(base.image)
        started = time.monotonic()
        ticket = self.ticket(base)
        reported = False
        last_seen = -1
        last_seq = -1
        while self.valid(ticket) and time.monotonic() - started < 1.8:
            if self.reader.done():
                self.reader.result()
                return None
            self.changed.clear()
            f = self.frame
            if (
                f
                and f.seq > base.seq
                and f.stamp > base.stamp
                and time.monotonic() - f.stamp < 0.45
            ):
                before = self.previous
                g = grid(f.image)
                diff = delta(prev, g)
                if diff > 0.012 and before and before.seq >= base.seq:
                    speed = delta(grid(before.image), g)
                    if not reported:
                        self.event("motion_seen", seq=f.seq, op=op)
                        reported = True
                    quiet = time.monotonic() - f.stamp
                    braking = (
                        self.level >= 2
                        and op in ("N", "P")
                        and speed < 0.16
                        and before.seq > base.seq
                    )
                    brake = getattr(self.driver, "page_brake", None)
                    if brake is not None and op in ("N", "P") and f.seq != last_seen:
                        last_seen = f.seq
                        self.event(
                            "page_sample",
                            seq=f.seq,
                            brake_ms=None
                            if brake == float("inf")
                            else round((f.stamp - brake) * 1000),
                            change=round(float(speed), 4),
                        )
                    # During a short, braked drag a quiet decoder can masquerade
                    # as a stable screen. Wait for a post-motion sample or a
                    # sustained quiet tail. Final adoption still checks the frame.
                    eligible = (
                        op not in ("N", "P")
                        or brake is None
                        or f.stamp >= brake + 0.080
                        or (f.stamp >= brake and quiet >= 0.16)
                    )
                    if (
                        eligible
                        and (speed < 0.003 or quiet >= 0.065 or braking)
                        and f.seq != last_seq
                    ):
                        last_seq = f.seq
                        if readable(f.image) and not dim_overlay(base.image, f.image):
                            self.event(
                                "frame_selected",
                                seq=f.seq,
                                op=op,
                                braking=braking and speed >= 0.003,
                                age_ms=round(quiet * 1000),
                            )
                            checked = await self.driver.audit_candidate(f, base, op)
                            if checked and self.valid(ticket):
                                self.event("frame_audited", seq=f.seq, op=op)
                                return checked
            try:
                await asyncio.wait_for(self.changed.wait(), 0.025)
            except asyncio.TimeoutError:
                pass
        return None

    async def submit(self, frame, cmd, reservation=None):
        if self.frozen:
            return False
        future = asyncio.get_running_loop().create_future()
        await self.queue.put((self.ticket(frame), frame, cmd, reservation, future))
        try:
            return await future
        except asyncio.CancelledError:
            self.freeze()
            raise

    async def execute(self):
        while True:
            ticket, f, cmd, reservation, future = await self.queue.get()
            if future.cancelled():
                continue
            if not self.valid(ticket):
                future.set_result(False)
                continue
            self.action += 1
            self.event(
                "executor_start",
                op=cmd[0],
                seq=f.seq,
                action=self.action,
                version=self.task,
            )
            try:
                ok = (
                    await self.driver.resume_checked(f, reservation)
                    if reservation
                    else await self.driver.act(f, cmd)
                )
            except Exception as exc:  # noqa: BLE001 - forward to the sole owner
                if not future.done():
                    future.set_exception(exc)
            else:
                if not future.done():
                    future.set_result(ok and not self.frozen)

    async def close(self):
        self.freeze()
        self.writer.cancel()
        self.reader.cancel()
        await asyncio.gather(self.writer, self.reader, return_exceptions=True)
