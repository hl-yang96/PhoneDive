"""Geometry-only hints for multi-column wheel pickers. No value recognition."""


def wheel_hint(image, pixels):
    import numpy as np
    from PIL import Image

    # Detect two thin, parallel sets of coloured dividers on a light field.
    # The shared pitch gives the adjacent row centres, regardless of units.
    w = 288
    h = round(w * image.height / image.width)
    if not 240 <= h <= 960:
        return ""
    top = h // 2
    sample = image.resize((w, h - top), Image.Resampling.BILINEAR,
                          box=(0, image.height * top / h, image.width, image.height)).convert("RGB")
    rgb = np.asarray(sample)
    chroma = rgb.max(axis=2) - rgb.min(axis=2)
    mask = chroma > 38
    rows = np.flatnonzero(mask.sum(axis=1) >= w * .25)
    if not 2 <= len(rows) <= 48:
        return ""
    groups = np.split(rows, np.where(np.diff(rows) > 1)[0] + 1)
    lines = []
    for group in groups:
        if len(group) > 4:
            continue
        row = mask[group].any(axis=0)
        edges = np.flatnonzero(np.diff(np.r_[False, row, False]))
        spans = [(int(a), int(b)) for a, b in edges.reshape(-1, 2)
                 if w * .09 <= b - a <= w * .32]
        if 2 <= len(spans) <= 6:
            lines.append((int(group.mean()), spans))
    for (lo, spans), (hi, other) in zip(lines, lines[1:]):
        pitch = hi - lo
        if not 17 <= pitch <= 43 or len(spans) != len(other):
            continue
        if any(abs(a-c) + abs(b-d) > 5 for (a, b), (c, d) in zip(spans, other)):
            continue
        mid = (lo + hi) // 2
        if mid < pitch * 1.5 or mid + pitch * 1.5 >= len(rgb):
            continue
        # Reject separators on blank panels, buttons and list cards.
        def glyphs(y, left, right, threshold):
            half = pitch // 3
            patch = rgb[y-half:y+half, left+2:right-2]
            grey = patch.mean(axis=2)
            return (grey > 225).mean() > .55 and (grey < threshold).sum() >= 5
        if not all(glyphs(mid, a, b, 170) for a, b in spans):
            continue
        if not any(glyphs(mid-pitch, a, b, 240) and glyphs(mid+pitch, a, b, 240)
                   for a, b in spans):
            continue
        xs = [round((a+b)*pixels[0]/(2*w)) for a,b in spans]
        up, center, down = [round((top+y)*pixels[1]/h) for y in (mid-pitch, mid, mid+pitch)]
        layout = f"各列中心x={xs}"
        if len(xs) == 4 and xs[2] - xs[1] > max(xs[1] - xs[0], xs[3] - xs[2]) * 1.12:
            layout += (f"。若为两组时分，左侧小时x={xs[0]}、分钟x={xs[1]}，"
                       f"右侧小时x={xs[2]}、分钟x={xs[3]}")
        return (f"\n本帧疑似滚轮，{layout}。当前值y={center}。"
                f"若下方数字较大，增一格点y={down}，减一格点y={up}，勿点当前值。"
                "差多格时可向上短滑增大、向下短滑减小。差三格以内逐次点相邻值，避免惯性滑过。以本图底部摘要为准。")
    return ""


def calendar_hint(words, width):
    """Map explicit dates to weekdays, never infer a row or dispatch a tap."""
    import re
    from datetime import date

    days = {}
    year = None
    for match in re.finditer(r"(?:(\d{4})年)?(\d{1,2})月(\d{1,2})[日号]", words):
        explicit, m, d = match.groups()
        if explicit:
            year = int(explicit)
        if year is None:
            continue
        try:
            value = date(year, int(m), int(d))
        except ValueError:
            continue
        column = (value.weekday() + 1) % 7
        x = round((column + .5) * width / 7)
        days[value] = f"{value.month}月{value.day}日周{'日一二三四五六'[column]}约x={x}"
        if len(days) == 4:
            break
    if not days:
        return ""
    return ("\n仅在全宽日历且左列为周日时参考：" + "，".join(days.values())
            + "。按所选年月验证，看实际行决定y。若首周在上方被裁掉，从网格中间向下滑。")
