"""Recognize remote header motion only for supervised, re-audited taps."""

from phonedive.duplex import changed, delta, grid


def header_only(before, after, command):
    if (
        not command.startswith("T ")
        or before.window != after.window
        or before.image.size != after.image.size
    ):
        return False
    _, x, y = command.split()
    x, y = int(x), int(y)
    w, h = before.image.size
    if not 0 < x < w or not 0.33 * h < y < 0.945 * h:
        return False
    old, new = grid(before.image), grid(after.image)
    if not 0.075 < delta(old, new) < 0.24:
        return False
    body = (0, 72, 144, 288)
    if delta(old.crop(body), new.crop(body)) > 0.002:
        return False
    target = (max(0, x - 48), y - 39, min(w, x + 48), y + 39)
    return delta(
        grid(before.image.crop(target)), grid(after.image.crop(target))
    ) < 0.002 and changed(before, after, command)
