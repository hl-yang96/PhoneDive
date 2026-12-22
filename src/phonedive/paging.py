"""One bounded page intent over scrcpy 5.0.1. Never replay a failed touch."""

import struct
import time

import numpy as np
from PIL import Image


def drag(
    sock,
    size,
    direction,
    top=0.24,
    bottom=0.745,
    fraction=0.77,
    *,
    brisk=False,
    paced=False,
    brake=None,
    slow_finish=False,
):
    if (
        direction not in ("N", "P")
        or not 0.08 <= top < bottom <= 0.92
        or not 0.2 <= fraction <= 0.8
    ):
        raise ValueError("unsafe scroll area")
    w, h = size
    start = bottom if direction == "N" else top
    distance = (bottom - top) * fraction * (-1 if direction == "N" else 1)

    def touch(action, y):
        sock.sendall(
            struct.pack(
                ">BBqiiHHHii",
                2,
                action,
                -2,
                round(w * 0.50),
                round(y * h),
                w,
                h,
                0 if action == 1 else 65535,
                0,
                0,
            )
        )

    y = start
    touch(0, y)
    try:
        count, interval = (
            (9, 0.009) if brisk and paced else ((12, 0.011) if brisk else (20, 0.013))
        )
        if slow_finish:
            count, interval = 10, 0.009
        # Some lists still fling after identical stationary MOVE packets.
        # Reserve five actual pixels for low-velocity samples before UP.
        tail = 0
        if slow_finish:
            pixels = min(5, int(abs(distance) * h / 2))
            tail = (pixels if distance > 0 else -pixels) / h
        for i in range(1, count + 1):
            time.sleep(interval)
            y = start + (distance - tail) * (1 - (1 - i / count) ** 2)
            touch(2, y)
        if slow_finish:
            for i in range(1, 6):
                time.sleep(0.019)
                y = start + distance - tail * (5 - i) / 5
                touch(2, y)
        if brake is not None:
            brake()
        # Hold still before UP to let Android's velocity tracker decay.
        for _ in range(2 if slow_finish else 4):
            time.sleep(0.024)
            touch(2, y)
    finally:
        touch(1, y)


def thumbnail(im):
    return np.asarray(
        im.convert("L").resize((96, 180), Image.Resampling.BILINEAR), dtype=np.int16
    )[45:150]


def page(video, direction, **kw):
    seq, _, im = video.latest()
    t = time.monotonic()
    drag(video._control, im.size, direction, **kw)
    release = time.monotonic()
    last = thumbnail(im)
    stable = release
    while time.monotonic() - release < 1.4:
        video.wait(seq, 0.04)
        if video.error:
            raise RuntimeError("video lost")
        seq, _, current = video.latest()
        now = thumbnail(current)
        if np.abs(now - last).mean() > 1.7:
            stable = time.monotonic()
        last = now
        if time.monotonic() - stable > 0.09:
            return {
                "drag_ms": round((release - t) * 1000),
                "settle_ms": round((time.monotonic() - release) * 1000),
                "frame": seq,
            }
    raise RuntimeError("page did not settle")


def anchors(text):
    """Only use flight codes as anchors. Generic prices or times can repeat."""
    import re

    return set(re.findall(r"(?:[A-Z][A-Z0-9]|[0-9][A-Z])\d{3,4}(?!\d)", text.upper()))
