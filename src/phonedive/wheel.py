"""Recognize a confirmed one- or two-step movement of a numeric time wheel."""

import re
from statistics import median


def reading(rows, x, y):
    numeric = []
    for row in rows:
        a, b, c, d = row["bounds"]
        label = row["text"].strip()
        if re.fullmatch("[0-9]{1,2}", label):
            numeric.append(((a + c) / 2, (b + d) / 2, int(label), c - a, d - b))
    # The selected row is flanked by two evenly spaced entries on each side.
    for cx, cy, n, width, height in numeric:
        if abs(cx - x) > max(10, width / 2 + 6) or cy == y or height < 8:
            continue
        col = sorted((b, z) for a, b, z, _, _ in numeric if abs(cx - a) < 8)
        idx = col.index((cy, n))
        if idx < 2 or idx + 2 >= len(col):
            continue
        five = col[idx - 2 : idx + 3]
        gaps = [high[0] - low[0] for low, high in zip(five, five[1:])]
        pitch = median(gaps)
        if (
            not 1.25 * height <= pitch <= 3.5 * height
            or max(abs(g - pitch) for g in gaps) > pitch * 0.16
        ):
            continue
        offset = round((y - cy) / pitch)
        if abs(offset) not in (1, 2) or abs(y - cy - offset * pitch) > pitch * 0.34:
            continue
        step = five[1][1] - five[0][1]
        if step not in (1, 5) or any(
            v != n + (i - 2) * step for i, (_, v) in enumerate(five)
        ):
            continue
        # Require a neighbouring fixed numeric column on the same five rows.
        for a, b, v, _, _ in numeric:
            if abs(b - cy) > 6 or not 1.4 * pitch < abs(a - cx) < 4 * pitch:
                continue
            side = sorted(
                (j, k)
                for i, j, k, _, _ in numeric
                if abs(i - a) < 8 and abs(j - cy) < pitch * 2.2
            )
            if len(side) == 5 and all(
                abs(j - five[i][0]) < pitch * 0.2 for i, (j, k) in enumerate(side)
            ):
                yield cx, cy, pitch, offset, n, step, tuple(k for j, k in side)


def moved(old, new, x, y):
    if not old or not new:
        return False
    for a, b, p, delta, before, step, other in reading(old, x, y):
        for c, d, q, offset, after, stride, side in reading(new, x, y):
            if (
                max(abs(a - c), abs(b - d), abs(p - q)) < 5
                and delta == offset
                and other == side
                and step == stride
                and after == before + step * delta
            ):
                return True
    return False


def drag_path(rows, x, y, size):
    """Drag one visible number to the centre, never drag arbitrary controls."""
    width, height = size
    picks = list(reading(rows, x, y))
    if len(picks) != 1:
        return None
    cx, cy, pitch, offset, _, _, _ = picks[0]
    start = round(cy + pitch * offset)
    if not (
        0.05 * width < cx < 0.95 * width
        and 0.08 * height < min(start, cy)
        and max(start, cy) < 0.92 * height
    ):
        return None
    return round(cx), start, round(cy)
