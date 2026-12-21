"""Recognize a confirmed one- or two-step movement of a date or time wheel."""

import re
from statistics import median


def reading(rows, x, y):
    yield from calendar(rows, x, y)
    yield from compact_hours(rows, x, y)
    numeric = []
    for row in rows:
        a, b, c, d = row["bounds"]
        label = row["text"].strip().rstrip("时点分")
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
        if step not in (1, 5, 10, 15) or any(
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
                and (
                    after == before + step * delta
                    or (other[0] == "calendar" and after == (before + delta) % 7)
                )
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


def calendar(rows, x, y):
    """Date rows next to an aligned time wheel, with a verifiable day index."""
    entries = []
    numbers = []
    for row in rows:
        a, b, c, d = row["bounds"]
        text = row["text"].replace(" ", "")
        day = re.fullmatch(
            r"(?:(?:\d{1,2}月)?(\d{1,2})日|今天|明天|后天)(?:星期|周)([一二三四五六日天])",
            text,
        )
        if day and a <= x <= c:
            entries.append(
                (
                    (a + c) / 2,
                    (b + d) / 2,
                    "一二三四五六日".index(day[2].replace("天", "日")),
                    d - b,
                )
            )
        elif re.fullmatch(r"[0-9]{1,2}(?:点|时|分)?", text):
            numbers.append(
                ((a + c) / 2, (b + d) / 2, int(text.rstrip("点时分")), d - b)
            )
    entries.sort(key=lambda item: item[1])
    if len(entries) < 3 or len(entries) > 7:
        return
    for a, b in zip(entries, entries[1:]):
        if (b[2] - a[2]) % 7 != 1 or abs(b[0] - a[0]) > 14:
            return
    pitch = median([b[1] - a[1] for a, b in zip(entries, entries[1:])])
    if (
        not 1.15 * median([r[3] for r in entries])
        < pitch
        < 3.5 * median([r[3] for r in entries])
    ):
        return
    if any(
        abs(b[1] - a[1] - pitch) > 0.15 * pitch for a, b in zip(entries, entries[1:])
    ):
        return
    anchors = []
    for cx, cy, weekday, h in entries:
        aligned = sum(
            abs(ny - cy) < pitch * 0.22 and nx - cx > pitch * 1.4
            for nx, ny, _, _ in numbers
        )
        if aligned and h >= max(r[3] for r in entries):
            anchors.append((cx, cy, weekday))
    if len(anchors) > 1:
        # OCR may quantize neighbouring text to the same height. Require
        # *two independent* aligned number columns with a unique larger row.
        def corroborated(anchor):
            cx, cy, _ = anchor
            support = []
            for nx, ny, _, nh in numbers:
                if abs(ny - cy) >= pitch * 0.22 or nx - cx <= pitch * 1.4:
                    continue
                peers = [
                    h
                    for x2, y2, _, h in numbers
                    if abs(x2 - nx) < 8 and pitch * 0.75 < abs(y2 - ny) < pitch * 2.3
                ]
                if len(peers) >= 2 and nh >= max(peers) + 2:
                    support.append(nx)
            return len(support) >= 2 and max(support) - min(support) > pitch * 1.4

        anchors = [anchor for anchor in anchors if corroborated(anchor)]
    if len(anchors) != 1:
        return
    cx, cy, weekday = anchors[0]
    if (
        sum(
            any(
                abs(ny - b) < pitch * 0.22 and nx - a > pitch * 1.4
                for nx, ny, _, _ in numbers
            )
            for a, b, _, _ in entries
        )
        < 3
    ):
        return
    offset = round((y - cy) / pitch)
    if abs(offset) not in (1, 2) or not any(
        abs(y - b) < pitch * 0.35 for _, b, _, _ in entries
    ):
        return
    # A weekday change alone is insufficient when the time changed too.
    adjacent = sorted(
        (nx, n)
        for nx, ny, n, _ in numbers
        if abs(ny - cy) < pitch * 0.22 and nx - cx > pitch * 1.4
    )
    yield cx, cy, pitch, offset, weekday, 1, ("calendar", *(n for _, n in adjacent))


def compact_hours(rows, x, y):
    """A three-row hour wheel with labelled time and paired 00/30 minutes."""
    nums = []
    labels = []
    for item in rows:
        a, b, c, d = item["bounds"]
        name = item["text"].strip()
        if re.fullmatch(r"\d{1,2}", name):
            nums.append(((a + c) / 2, (b + d) / 2, int(name), d - b))
        elif re.fullmatch(r".{0,5}时间", name):
            labels.append(((a + c) / 2, (b + d) / 2))
    for cx, cy, n, h in nums:
        if not (abs(cx - x) <= 18 and h >= 10 and 1 <= n <= 22):
            continue
        col = sorted(
            (b, k) for a, b, k, _ in nums if abs(a - cx) < 8 and abs(b - cy) < 3.6 * h
        )
        if len(col) != 3 or [v for _, v in col] != [n - 1, n, n + 1]:
            continue
        pitch = (col[-1][0] - col[0][0]) / 2
        if not (
            1.45 * h < pitch < 3.4 * h and abs(col[0][0] + pitch - cy) < pitch * 0.12
        ):
            continue
        offset = round((y - cy) / pitch)
        if abs(offset) != 1 or abs(y - cy - offset * pitch) > 0.34 * pitch:
            continue
        if not any(
            abs(a - cx) < pitch and 1.5 * pitch < cy - b < 3 * pitch for a, b in labels
        ):
            continue
        for a, b, m, _ in nums:
            if not (
                1.3 * pitch < a - cx < 2.5 * pitch
                and abs(b - cy) < 0.15 * pitch
                and m in (0, 30)
            ):
                continue
            if any(
                abs(i - a) < 8
                and abs(j - cy - (1 if m == 0 else -1) * pitch) < pitch * 0.15
                and k == 30 - m
                for i, j, k, _ in nums
            ):
                yield cx, cy, pitch, offset, n, 1, ("hour", m)
