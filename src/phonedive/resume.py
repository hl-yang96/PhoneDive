"""Bounded, explicit continuations on a previously visited list."""

import re
import time
from dataclasses import dataclass, replace

from PIL import ImageStat

from .runtime import grid
from .scan import delta

RULE = """On a list with multiple independent entries still to inspect in a known order, prefer a single V command. V x y u v; opens the first item at x y and reserves the next visible item's tap at u v ONLY for when you finish the first and return to this identical list. V x y N; instead reserves one page down for when no further required item is visible. For an ordered list you can reserve up to two more targets in the SAME command, e.g. V 90 300 90 500 90 700 90 900; or V 90 300 90 500 90 700 N; . Prefer all fully visible, clearly safe targets in order for exhaustive inspection. All coordinates refer to this one image. This is one command. Never use V on a detail or if selection depends on unseen facts. A reservation is NOT an action until confirmed in history. Inspect all detail views normally. B|facts; or B2|facts; confirms you finished the item and authorizes a still valid reservation. Use plain B; to cancel it. """


def visit_targets(cmd):
    if not re.fullmatch(
        r"V \d{1,5} \d{1,5} (?:\d{1,5} \d{1,5} ){0,2}(?:N|\d{1,5} \d{1,5})",
        cmd,
        re.ASCII,
    ):
        raise ValueError("invalid visit")
    values = cmd.split()[1:]
    points = [(int(x), int(y)) for x, y in zip(values[::2], values[1::2])]
    for i, (x, y) in enumerate(points):
        if any((x - u) ** 2 + (y - v) ** 2 < 60**2 for u, v in points[:i]):
            raise ValueError("duplicate visit target")
    return tuple(f"T {x} {y}" for x, y in points) + (
        ("N",) if values[-1] == "N" else ()
    )


def split_visit(cmd):
    first, second, *_ = visit_targets(cmd)
    return first, second


@dataclass(frozen=True)
class Resume:
    origin: object
    first: str
    command: str
    remaining: tuple = ()

    def advance(self):
        if not self.remaining or self.command == "N":
            return None
        return replace(
            self,
            first=self.command,
            command=self.remaining[0],
            remaining=self.remaining[1:],
        )

    def matches(self, frame):
        old = self.origin
        if (
            frame.window != old.window
            or frame.image.size != old.image.size
            or frame.seq <= old.seq
            or not 0 <= time.monotonic() - old.stamp < 22
        ):
            return False
        a, b = grid(old.image), grid(frame.image)
        if delta(a, b) > 0.003 or ImageStat.Stat(a).stddev[0] < 22:
            return False
        if self.command == "N":
            return True
        x, y = map(int, self.command.split()[1:])
        u, v = map(int, self.first.split()[1:])
        w, h = frame.image.size
        if (
            min(x, w - x) < 30
            or min(y, h - y) < 40
            or (x - u) ** 2 + (y - v) ** 2 < 60**2
        ):
            return False
        for box in [(x - 30, y - 30, x + 30, y + 30), (0, y - 40, w, y + 40)]:
            p, q = (im.crop(box).convert("L") for im in (old.image, frame.image))
            if delta(p, q) > 0.002 or ImageStat.Stat(p).stddev[0] < 14:
                return False
        return True
