"""Bounded delay for visual placeholders. Never infer an action or accept a frame."""

import numpy as np

from .runtime import grid


def placeholders(image):
    # Skeletons commonly use stacked uniform, light-gray bars in a plain
    # sheet. A modal may cover only the lower part of a detailed page.
    pixels = np.asarray(grid(image))[24:264].astype(np.int16)
    gray = (pixels > 220) & (pixels < 251)
    continuous = gray & (np.abs(np.diff(pixels, prepend=0, axis=1)) < 4)
    bars = np.flatnonzero(continuous.sum(axis=1) >= 45)
    if len(bars) < 8:
        return False
    runs = np.split(bars, np.flatnonzero(np.diff(bars) > 1) + 1)
    starts = [int(r[0]) for r in runs if 2 <= len(r) <= 6]
    return any(
        all(6 <= b - a <= 24 for a, b in zip(starts[i : i + 3], starts[i + 1 : i + 4]))
        for i in range(len(starts) - 3)
    )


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
