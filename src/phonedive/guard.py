"""Conservative visual precondition checks for actions on observed frames.

These checks catch visible staleness, not semantic equivalence. Callers must
also check frame age, device orientation and foreground package.
"""

import numpy as np
from PIL import Image

# Ignore compression noise and minor antialiasing differences. Use native
# pixels so a small changed label is not erased by thumbnail downsampling.
_PIXEL_DELTA = 24


class ProtectedTarget(RuntimeError):
    """An individual proposed touch was rejected strictly before dispatch."""

    def __init__(self):
        super().__init__("protected action")


def _difference(old: Image.Image, new: Image.Image) -> np.ndarray:
    a = np.asarray(old.convert("RGB"), dtype=np.int16)
    b = np.asarray(new.convert("RGB"), dtype=np.int16)
    return np.max(np.abs(a - b), axis=2) >= _PIXEL_DELTA


def _meaningful(mask: np.ndarray) -> bool:
    fraction = float(mask.mean())
    if fraction >= 0.025:
        return True
    # A changed button or dialog can occupy little of a tall phone display.
    # Require a minimum overall area so clock/cursor jitter stays harmless.
    if fraction < 0.0025:
        return False
    for row in np.array_split(mask, min(12, mask.shape[0]), axis=0):
        for tile in np.array_split(row, min(8, mask.shape[1]), axis=1):
            if float(tile.mean()) >= 0.25:
                return True
    return False


def changed(old: Image.Image, new: Image.Image) -> bool:
    """Whether frames differ materially, including any resolution change."""
    if old.size != new.size:
        return True
    if old.width == 0 or old.height == 0:
        return True
    return _meaningful(_difference(old, new))


def compare(
    old: Image.Image,
    new: Image.Image,
    point: tuple[int, int] | None = None,
) -> str | None:
    """Return a rejection reason, or ``None`` if the visual check passes.

    ``point`` is the intended action's native pixel coordinate. Changes near
    it are checked more strictly than unrelated screen activity. Passing this
    check alone never establishes that a sensitive action is authorized.
    """
    if old.size != new.size:
        return "frame resolution changed"
    if old.width == 0 or old.height == 0:
        return "empty frame"
    if point is not None:
        x, y = point
        if not np.isfinite(x) or not np.isfinite(y):
            return "target coordinate is not finite"
        if not (0 <= x < new.width and 0 <= y < new.height):
            return "target coordinate is outside frame"
    mask = _difference(old, new)
    if _meaningful(mask):
        return "screen changed since observation"
    if point is not None:
        x, y = int(point[0]), int(point[1])
        radius = max(12, min(48, round(min(new.size) * 0.04)))
        region = mask[
            max(0, y - radius) : y + radius + 1, max(0, x - radius) : x + radius + 1
        ]
        if int(region.sum()) >= 8 and float(region.mean()) >= 0.015:
            return "target area changed since observation"
    return None
