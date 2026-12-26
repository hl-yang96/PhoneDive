"""Bounded delay for visual placeholders. Never infer an action or accept a frame."""

import numpy as np

from .runtime import grid


def placeholders(image, reduced=None):
    # Skeletons commonly use stacked uniform, light-gray bars in a plain
    # sheet. A modal may cover only the lower part of a detailed page.
    pixels = np.asarray(reduced if reduced is not None else grid(image))[24:264].astype(np.int16)
    if paired_placeholders(pixels):
        return True
    # Regular gutters in populated filters, fare tables and itinerary lists
    # can look like skeletons. Require local contrast across the entire body.
    # A sparse lower sheet still waits, even with a fully rendered header.
    ink = (
        (pixels.min(axis=1) < 152)
        & (np.ptp(pixels, axis=1) > 70)
        & ((pixels < 170).sum(axis=1) < 90)
    )
    # A highlighted chip can lose a single dark scanline on video.
    # Keep waiting if any section is blank or the rest is also sparse.
    bands = ink.reshape(6, 40).sum(axis=1)
    if bands.min() >= 3 or (bands.min() == 2 and (bands >= 5).sum() == 5):
        return False
    gray = (pixels > 220) & (pixels < 251)
    continuous = gray & (np.abs(np.diff(pixels, prepend=0, axis=1)) < 4)
    bars = np.flatnonzero(continuous.sum(axis=1) >= 45)
    # Dense loading lists: gray skeleton rows can have variable widths and
    # spacing. Count multiple light bands with no glyphs across the viewport.
    light = pixels[11:239]
    blank = (light.min(axis=1) > 205) & (
        ((light > 222) & (light < 249)).sum(axis=1) > 35
    )
    rows = np.flatnonzero(blank)
    if len(rows) >= 50:
        stripes = np.split(rows, np.flatnonzero(np.diff(rows) > 1) + 1)
        if sum(2 <= len(band) <= 16 for band in stripes) >= 10:
            return True
    if len(bars) < 8:
        return False
    runs = np.split(bars, np.flatnonzero(np.diff(bars) > 1) + 1)
    starts = [int(r[0]) for r in runs if 2 <= len(r) <= 6]
    return any(
        all(6 <= b - a <= 24 for a, b in zip(starts[i : i + 3], starts[i + 1 : i + 4]))
        for i in range(len(starts) - 3)
    )


def lower_sheet_skeleton(image, reduced=None):
    """Detect a continuous light-gray skeleton sheet in the lower viewport.

    Strictly bounded scheduling hint only: never authorizes an action or fires
    on populated lists, ads, flat blank pages, or text-bearing lower sheets.
    """
    pixels = np.asarray(reduced if reduced is not None else grid(image))[24:264].astype(np.int16)
    ink = (
        (pixels.min(axis=1) < 152)
        & (np.ptp(pixels, axis=1) > 70)
        & ((pixels < 170).sum(axis=1) < 90)
    )
    if ink.reshape(6, 40).sum(axis=1)[3:].sum() > 2:
        return False
    gray = (pixels > 220) & (pixels < 252)
    bars = np.flatnonzero(
        (gray & (np.abs(np.diff(pixels, prepend=0, axis=1)) < 4)).sum(axis=1) >= 45
    )
    if len(bars) < 140:
        return False
    low = pixels[100:220]
    smooth = (low > 220) & (low < 252) & (np.abs(np.diff(low, prepend=0, axis=1)) < 4)
    if float(smooth.mean()) < 0.94:
        return False
    bar_rows = (((low >= 218) & (low <= 243)).sum(axis=1) >= 20) & (
        (low >= 245).sum(axis=1) >= 20
    )
    return bool(bar_rows.sum() >= 20)


def dim_overlay(previous, current):
    """Detect a mostly proportional fade. Only used to delay observation."""
    if previous.size != current.size:
        return False
    a, b = (
        np.asarray(grid(im), dtype=np.float32)[26:261] for im in (previous, current)
    )
    if a.std() < 16 or a.mean() < 40:
        return False
    scale = np.median((b + 1) / (a + 1))
    return bool(0.18 < scale < 0.84 and (np.abs(b - a * scale) < 14).mean() > 0.84)


def paired_placeholders(pixels):
    """Two broad placeholder cards separated by blank space, even on gray."""
    # Only a reason to wait. Never authorizes an action.
    dark = (pixels >= 210) & (pixels <= 233)
    smooth = np.abs(np.diff(pixels, prepend=0, axis=1)) < 4
    fill = dark & smooth
    hits = (
        (fill[:, :60].sum(axis=1) >= 36)
        & (fill[:, -60:].sum(axis=1) >= 36)
        & (pixels[:, 60:84].min(axis=1) >= 238)
        & (pixels.min(axis=1) >= 205)
    )
    bars = np.flatnonzero(hits)
    if len(bars) < 4:
        return False
    runs = np.split(bars, np.flatnonzero(np.diff(bars) > 1) + 1)
    return any(
        4 <= len(r) <= 16 and r[0] >= 6 and pixels[r[0] - 6 : r[0] - 3].min() >= 235
        for r in runs
    )


def centered_progress(image):
    """Detect a small dark status panel over a lighter page, only to defer a read."""
    w, h = image.size
    if w < 100 or h < 200:
        return False

    # Check local contrast without recognizing a word or a particular app.
    def pixels(left, top, right, bottom):
        return np.asarray(
            image.crop(
                (round(w * left), round(h * top), round(w * right), round(h * bottom))
            ).convert("L")
        )

    body = pixels(0.39, 0.484, 0.61, 0.516)
    if (body < 100).mean() < 0.73 or (body > 170).mean() < 0.013:
        return False
    return all(
        (pixels(*band) > 165).mean() > 0.66
        for band in (
            (0.39, 0.448, 0.61, 0.47),
            (0.39, 0.53, 0.61, 0.552),
            (0.25, 0.484, 0.34, 0.516),
            (0.66, 0.484, 0.75, 0.516),
        )
    )


def transient_body(reduced):
    """Loading cues in a 144x288 preview. Never classify an empty editor alone."""
    body = reduced.crop((6, 40, 138, 240))
    low, high = body.crop((0, 32, 132, 176)).getextrema()
    if high < 225:
        return False
    if low < 190:
        # Small centered mark with a separate caption, otherwise blank.
        if sum(body.histogram()[235:]) < 0.96 * 132 * 200:
            return False
        ink = np.asarray(body) < 190
        y, x = np.nonzero(ink)
        if not (10 < len(y) and np.ptp(y) <= 32 and np.ptp(x) <= 52):
            return False
        if abs(x.max() + x.min() - 132) > 14 or abs(y.max() + y.min() - 200) > 38:
            return False
        lines = np.unique(y)
        bands = np.split(lines, np.flatnonzero(np.diff(lines) > 2) + 1)
        return len(bands) == 2 and len(bands[0]) >= 4 and len(bands[1]) >= 2

    # Faint full-width skeletons can be painted on gray instead of white.
    # Look for repeated wide bars relative to the local paper color.
    if low < 200:
        return False
    pixels = np.asarray(body)[32:176].astype(np.int16)
    shade = pixels.max(axis=1, keepdims=True) - pixels
    lines = np.flatnonzero(((shade >= 7) & (shade <= 38)).sum(axis=1) >= 66)
    if len(lines) < 10:
        return False
    runs = np.split(lines, np.flatnonzero(np.diff(lines) > 1) + 1)
    starts = [int(run[0]) for run in runs if 2 <= len(run) <= 6]
    return len(starts) >= 5 and all(6 <= gap <= 26 for gap in np.diff(starts))
