"""One ordered control socket shared by Mac gestures and visual actions."""

import asyncio
import re
import struct
from collections import Counter
from dataclasses import dataclass

from .guard import compare
from .motion_guard import remote_band, same_skip


def point(size, x, y):
    if not (0 <= x <= 1000 and 0 <= y <= 1000):
        raise ValueError("outside image")
    return tuple(round(v * (s - 1) / 1000) for v, s in zip((x, y), size))


def on_target(before, after, pos=None, *, prior=(), rows=()):
    if (
        not before.window
        or before.window != after.window
        or before.seq > after.seq
        or before.image.size != after.image.size
    ):
        return False
    if before.seq == after.seq or compare(before.image, after.image, pos) is None:
        return True
    if pos is None:
        return False
    x, y = pos
    return remote_band(before, after, f"T {x} {y}") or (
        bool(rows) and same_skip(before, after, prior, rows, x, y)
    )


def static_control(before, after, pos, labels, *, prior=None):
    """Require a stable panel and an identifiable label at the touch point."""
    if (
        not pos
        or not before.window
        or before.window != after.window
        or before.image.size != after.image.size
        or after.seq < before.seq
        or after.stamp < before.stamp
    ):
        return False
    x, y = pos
    w, h = before.image.size
    if not (0.06 * h < y < 0.94 * h):
        return False

    def at_point(rows):
        return {
            row["text"].strip()
            for row in rows
            if row.get("bounds")
            for l, t, r, b in [row["bounds"]]
            if l < x < r and t < y < b and len(row["text"].strip()) >= 2
        }

    names = at_point(labels)
    if not names or (prior is not None and not names.intersection(at_point(prior))):
        return False
    if abs(y - h / 2) <= 0.17 * h:
        # Two independent loading areas may surround a stationary form.
        # The caller also checks page identity and re-reads the target label.
        radius = round(h * 0.07)
        top = y - radius
        area = (0, top, w, y + radius + 1)
    else:
        top = 0 if y < h / 2 else h // 2
        area = (0, top, w, top + h // 2)
    return (
        compare(before.image.crop(area), after.image.crop(area), (x, y - top)) is None
    )


def stable_navigation(before, after, prior, rows):
    """Allow a coordinate-free Back only on the same identifiable page.

    Labels must be anchored in both dimensions. Repeated list cells, status
    bars and empty space cannot on their own identify the original surface.
    """
    if (
        not before.window
        or before.window != after.window
        or before.seq > after.seq
        or before.stamp > after.stamp
        or before.image.size != after.image.size
    ):
        return False
    w, h = before.image.size

    def points(labels):
        pairs = []
        for row in labels:
            if not row.get("bounds"):
                continue
            l, t, r, b = row["bounds"]
            key = re.sub(r"[^A-Za-z0-9一-鿿]", "", row["text"])
            if len(key) < 3 or not (0.07 * h < t < b < 0.93 * h):
                continue
            pairs.append((key, ((l + r) / 2, (t + b) / 2)))
        counts = Counter(k for k, _ in pairs)
        return {k: pt for k, pt in pairs if counts[k] == 1}

    original = points(prior)
    latest = points(rows)
    matches = [
        (x, y)
        for key, (x, y) in original.items()
        if key in latest
        and abs(x - latest[key][0]) < max(4, w * 0.016)
        and abs(y - latest[key][1]) < max(4, h * 0.008)
    ]
    if len(matches) < 3:
        return False
    xs, ys = zip(*matches)
    return min(xs) < w * 0.34 and max(xs) > w * 0.66 and max(ys) - min(ys) > h * 0.16


@dataclass
class Touch:
    video: object
    generation: int = 0
    pointer: tuple | None = None
    human: bool = False

    def send(self, action, size, pos):
        if action and self.pointer is None:
            return
        if action == 0 and self.pointer:
            self.release()
        self.video._control.sendall(
            struct.pack(
                ">BBqiiHHHii",
                2,
                action,
                -2,
                *pos,
                *size,
                0 if action == 1 else 65535,
                0,
                0,
            )
        )
        self.pointer = None if action == 1 else (size, pos)

    def release(self):
        if self.pointer:
            self.send(1, *self.pointer)
        self.human = False

    def interrupt(self):
        self.generation += 1
        self.release()

    def mouse(self, phase, size, pos):
        if phase == "down":
            self.interrupt()
            self.human = True
            self.send(0, size, pos)
        elif self.human:
            if phase == "cancel" or not self.pointer or size != self.pointer[0]:
                self.release()
                return
            self.send(2 if phase == "move" else 1, size, pos)
            if phase == "up":
                self.human = False

    def key(self, code):
        # WAKEUP is idempotent. Never send the power toggle on an awake phone.
        if code not in (3, 4, 187, 66, 224):
            raise ValueError("invalid navigation key")
        self.video._control.sendall(
            b"".join(struct.pack(">BBIII", 0, a, code, 0, 0) for a in (0, 1))
        )

    async def gesture(self, size, start, end=None, *, hold=0, double=False):
        token = self.generation
        try:
            for step in range(2 if double else 1):
                if step:
                    await asyncio.sleep(0.089)
                if self.human or token != self.generation:
                    return False
                self.send(0, size, start)
                if hold:
                    await asyncio.sleep(hold)
                if end:
                    for i in range(1, 15):
                        await asyncio.sleep(0.011)
                        if token != self.generation:
                            return False
                        u = 1 - (1 - i / 14) ** 2
                        self.send(
                            2,
                            size,
                            tuple(round(a + (b - a) * u) for a, b in zip(start, end)),
                        )
                    await asyncio.sleep(0.083)
                if token != self.generation:
                    return False
                self.release()
            return True
        finally:
            if token == self.generation and not self.human:
                self.release()
