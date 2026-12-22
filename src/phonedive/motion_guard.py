"""Narrow exceptions for read-only controls on animated pages."""

import re

from PIL import ImageChops, ImageStat

from .runtime import grid
from .scan import delta


def skip_control(frame, rows):
    """One ad skip only. Lower corners require a splash activity and timer."""
    w, h = frame.image.size
    hits = []
    splash = re.search(
        "launchad|startupad|lauchad",
        (frame.window or "").rsplit("/", 1)[-1],
        re.IGNORECASE,
    )
    for row in rows:
        text = "".join(row["text"].split())
        m = re.fullmatch(
            r"(?:(\d{1,2})[sS秒]?[|丨]?)?跳过(?:广告)?(?:[|丨]?(\d{1,2})[sS秒]?)?", text
        )
        if not m or not row.get("bounds"):
            continue
        if not (
            "广告" in text
            or any(
                "跳转至详情页或第三方应用" in "".join(item["text"].split())
                for item in rows
            )
            or m[1]
            or m[2]
            or splash
        ):
            continue
        l, t, r, b = row["bounds"]
        seconds = int(m[1] or m[2] or 0)
        top = 0.047 * h < t < b < 0.24 * h
        # The footer can sit near a promotion or Android navigation.
        # Require an actual timer with time to spare at both observations.
        bottom = (
            splash
            and 2 <= seconds <= 15
            and not (m[1] and m[2])
            and 0.8 * h < t < b < 0.93 * h
            and (l > 0.72 * w or r < 0.28 * w)
            and not any(
                other is not row
                and a <= r + 3
                and c >= l - 3
                and u <= b + 3
                and v >= t - 3
                for other in rows
                if other.get("bounds")
                for a, u, c, v in [other["bounds"]]
            )
        )
        if (
            0 <= l < r <= w
            and r - l <= 0.34 * w
            and (top or bottom)
            and b - t < 0.09 * h
            and (l > 0.63 * w or r < 0.37 * w)
        ):
            hits.append(((l, t, r, b), seconds))
    return hits[0] if len(hits) == 1 else None


def launch_ad(frame, rows):
    """Require independent ad evidence for a local, one-shot launch dismissal."""
    button = skip_control(frame, rows)
    if not button or not 2 <= button[1] <= 10:
        return None
    texts = {"".join(row["text"].split()) for row in rows}
    if "广告" not in texts or not any(
        "跳转" in line and "第三方应用" in line for line in texts
    ):
        return None
    return button


def same_skip(old, current, prior, rows, x, y):
    if (
        not old.window
        or old.window != current.window
        or old.image.size != current.image.size
    ):
        return False
    first, second = skip_control(old, prior), skip_control(current, rows)
    if not first or not second or second[1] > first[1]:
        return False
    for (l, t, r, b), _ in (first, second):
        if not (l + 1 <= x <= r - 1 and t + 1 <= y <= b - 1):
            return False
        if abs(x - (l + r) / 2) > max(5, (r - l) * 0.32) or abs(y - (t + b) / 2) > max(
            4, (b - t) * 0.33
        ):
            return False
    return True


def remote_band(a, b, cmd):
    """One distant strip may animate. Require a stable, textured target row."""
    if (
        not cmd.startswith("T ")
        or not a.window
        or a.window != b.window
        or a.image.size != b.image.size
        or b.seq < a.seq
        or b.stamp < a.stamp
    ):
        return False
    x, y = map(int, cmd.split()[1:])
    w, h = a.image.size
    if not (0 < x < w and 0.06 * h < y < 0.94 * h):
        return False
    old, new = grid(a.image), grid(b.image)
    if delta(old, new) > 0.29:
        return False
    moved = [
        i
        for i in range(0, 288, 12)
        if delta(old.crop((0, i, 144, i + 12)), new.crop((0, i, 144, i + 12))) > 0.007
    ]
    if moved and (
        moved[-1] - moved[0] > 84 or moved[0] - 16 <= 288 * y / h <= moved[-1] + 28
    ):
        return False
    region = (0, max(0, y - 36), w, min(h, y + 36))
    target = a.image.crop(region).convert("RGB")
    return max(ImageStat.Stat(target).stddev) > 14 and all(
        hi < 24
        for _, hi in ImageChops.difference(target, b.image.crop(region).convert("RGB"))
        .reduce(3)
        .getextrema()
    )
