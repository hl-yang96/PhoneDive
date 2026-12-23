"""One ordered control socket shared by Mac gestures and visual actions."""

import asyncio
import itertools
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


def _icon_strip(before, after, pos, labels, prior):
    """A tap above a caption on a fixed row of peers, not a free-standing label."""
    from PIL import ImageChops

    w, h = before.size
    x, y = pos

    def strip(rows):
        items = []
        for row in rows:
            if not row.get("bounds"):
                continue
            l, t, r, b = row["bounds"]
            text = row["text"].strip()
            if (
                0 < l < r < w
                and y < t < b < h
                and 0 < t - y <= min((b - t) * 1.6, w * 0.055)
                and b - t <= h * 0.045
                and re.fullmatch(r"[a-zA-Z一-鿿]{2,12}", text)
            ):
                items.append((l, t, r, b, text))
        hits = [item for item in items if abs((item[0] + item[2]) / 2 - x) <= w * 0.025]
        if len(hits) != 1:
            return
        left, top, right, bottom, name = hits[0]
        if (
            not left < x < right
            or sum(row["text"].strip() == name for row in rows) != 1
        ):
            return
        peers = sorted(
            item
            for item in items
            if abs(item[1] - top) <= 3 and abs(item[3] - bottom) <= 3
        )
        if len(peers) < 3 or peers[-1][2] - peers[0][0] < w * 0.55:
            return
        if any(a[2] >= b[0] for a, b in itertools.pairwise(peers)):
            return
        return peers

    cur = strip(labels)
    if not cur:
        return False
    if prior is not None:
        prev = strip(prior)
        if (
            not prev
            or len(prev) != len(cur)
            or any(
                a[4] != b[4] or any(abs(m - n) > 3 for m, n in zip(a[:4], b[:4]))
                for a, b in zip(prev, cur)
            )
        ):
            return False
    radius = max(12, round(w * 0.04))
    patch = before.crop(
        (x - radius // 2, y - radius // 2, x + radius // 2, y + radius // 2)
    )
    if not any(hi - lo >= 40 for lo, hi in patch.convert("RGB").getextrema()):
        return False
    band = (0, max(0, y - radius), w, min(h, max(r[3] for r in cur) + 8))
    diff = ImageChops.difference(
        before.crop(band).convert("RGB"), after.crop(band).convert("RGB")
    )
    return all(hi < 24 for _, hi in diff.reduce(3).getextrema())


def _isolated_label(before, after, pos, labels, prior):
    """Local alternative for a unique title or icon just above its caption.

    The caller separately checks page identity, risks and a fresh frame.
    Never move the model's chosen point to the recognized text.
    """
    from PIL import ImageChops

    w, h = before.size
    x, y = pos

    def candidate(rows):
        found = []
        for item in rows:
            if not item.get("bounds"):
                continue
            l, t, r, b = item["bounds"]
            if l < x < r and t - (b - t) * 0.6 < y < b:
                found.append((item["text"].strip(), l, t, r, b))
        if len(found) != 1:
            return
        name, l, t, r, b = found[0]
        if (
            not re.search(r"[a-zA-Z一-鿿]{2}", name)
            or not (0 < l < r < w and 0 < t < b < h)
            or r - l > 0.52 * w
            or b - t > 0.06 * h
            or sum(row["text"].strip() == name for row in rows) != 1
        ):
            return
        return found[0]

    cur = candidate(labels)
    if cur is None:
        return False
    name, l, t, r, b = cur
    if prior is not None:
        prev = candidate(prior)
        if (
            not prev
            or prev[0] != name
            or any(abs(i - j) > 3 for i, j in zip(cur[1:], prev[1:]))
        ):
            return False
    margin = max(4, round((b - t) / 2))
    radius = max(20, round(min(w, h) / 16))
    region = (
        max(0, min(x - radius, l - margin)),
        max(0, min(y - radius, t - margin)),
        min(w, max(x + radius, r + margin)),
        min(h, max(y + radius, b + margin)),
    )
    # A blank patch next to a caption isn't evidence of an icon.
    patch = before.crop(
        (max(0, x - 14), max(0, y - 14), min(w, x + 15), min(h, y + 15))
    )
    if not any(hi - lo >= 40 for lo, hi in patch.convert("RGB").getextrema()):
        return False
    # Require pixel stability across the full title and the actual tap.
    diff = ImageChops.difference(
        before.crop(region).convert("RGB"), after.crop(region).convert("RGB")
    )
    return all(hi < 24 for _, hi in diff.reduce(3).getextrema())


def static_control(before, after, pos, labels, *, prior=None, local=False):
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
    same = names and (prior is None or names.intersection(at_point(prior)))
    # A tab above a moving list needs the same protection as a labeled
    # button in the middle. Keep the whole row and adjacent controls stable.
    # The caller verifies the page anchors before dispatch.
    radius = max(1, round(h * 0.07))
    top = max(0, y - radius)
    area = (0, top, w, min(h, y + radius + 1))
    if (
        same
        and compare(before.image.crop(area), after.image.crop(area), (x, y - top))
        is None
    ):
        return True
    return local and (
        _isolated_label(before.image, after.image, pos, labels, prior)
        or _icon_strip(before.image, after.image, pos, labels, prior)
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
