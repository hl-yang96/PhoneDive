"""Scroll a checked license list, gathering original image rows for one visual call."""

import json
import re
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageChops

from .runtime import grid, mask

clock = time.monotonic


def regions(img, tool, names):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "screen.png"
        img.save(path)
        items = json.loads(subprocess.check_output([tool, str(path)], timeout=5))[
            "items"
        ]
    out = {}
    for row in items:
        raw = re.sub("[^a-z]", "", row["text"].lower())
        for name in names:
            if name.lower() not in raw:
                continue
            l, t, r, b = row["bounds"]
            if t < 0.16 * img.height or b > 0.94 * img.height:
                continue
            out.setdefault(
                name, img.crop((max(0, l - 8), t - 5, min(img.width, r + 24), b + 6))
            )
    return out


def sheet(crops, names):
    im = Image.new(
        "RGB",
        (
            max(c.width for c in crops.values()) + 20,
            sum(c.height + 12 for c in crops.values()),
        ),
        "white",
    )
    y = 4
    for name in names:
        if name in crops:
            im.paste(crops[name], (8, y))
            y += crops[name].height + 12
    return im


def delta(a, b):
    return sum(ImageChops.difference(a, b).histogram()[32:]) / (a.width * a.height)


def ready(v, old=None):
    end = clock() + 4
    last = None
    since = clock()
    while clock() < end:
        n, t, im = v.latest()
        if v.error:
            raise RuntimeError("stream failed")
        g = grid(mask(im))
        if old is None or delta(old, g) > 0.025:
            if last is None or delta(last, g) > 0.012:
                last = g
                since = clock()
            elif clock() - since >= 0.13:
                return n, t, mask(im)
        v.wait(n, 0.025)
    raise RuntimeError("no stable progress")


def sweep(p, v, tool, path, record, ts, names):
    # Capture moving content as the app flings. The planner receives original pixels.
    if not names or len(set(names)) != len(names):
        raise ValueError("expected unique names")
    if p.display != (1080, 2400) or p.package != "com.android.htmlviewer":
        raise RuntimeError("unsupported fixture")
    crops = {}
    frames = 0
    first = v.latest()
    p.check()

    def sample(im):
        nonlocal frames
        parts = regions(im, tool, names)
        added = [k for k in parts if k not in crops]
        if added:
            if path is not None:
                im.save(path / f"evidence-{frames}.png")
            for k in added:
                crops[k] = parts[k]
            record["events"].append([round(clock() - ts, 3), "visible", added])
        frames += 1

    sample(mask(first[2]))
    for gesture in range(3):
        if len(crops) == len(names):
            break
        p.check()
        frame = v.latest()
        if v.error or frame[2].size != first[2].size:
            raise RuntimeError("stream changed")
        if clock() - frame[1] > 0.45:
            check = mask(p.png().resize(first[2].size, Image.Resampling.BILINEAR))
            p.check()
            if delta(grid(check), grid(mask(frame[2]))) > 0.06:
                raise RuntimeError("stale screen")
        if gesture == 0 and delta(grid(mask(first[2])), grid(mask(frame[2]))) > 0.03:
            raise RuntimeError("changed before fling")
        seq = frame[0]
        anchor = grid(mask(frame[2]))
        before = clock()
        record["events"].append([round(before - ts, 3), "swipe"])
        with ThreadPoolExecutor(max_workers=1) as pool:
            sent = pool.submit(
                p.adb, "shell", "input", "swipe", "540", "1840", "540", "540", "165"
            )
            changed = False
            last_move = before
            previous = anchor
            while clock() - before < 3:
                if not v.wait(seq, 0.05):
                    if clock() - last_move > 0.28 and sent.done():
                        break
                    continue
                if v.error:
                    raise RuntimeError("decoder stopped")
                seq, t, raw = v.latest()
                im = mask(raw)
                g = grid(im)
                if delta(previous, g) > 0.02:
                    last_move = clock()
                    previous = g
                    if delta(anchor, g) > 0.035:
                        changed = True
                    sample(im)
                    if len(crops) == len(names):
                        break
                elif clock() - last_move > 0.25 and sent.done():
                    break
            sent.result()
        p.check()
        if not changed:
            raise RuntimeError("no scroll effect")
        if len(crops) < len(names):
            ready(v)
    record["sampled"] = frames
    record["swipes"] = (
        gesture + 1
        if len(crops) < len(names)
        else sum(e[1] == "swipe" for e in record["events"])
    )
    if len(crops) != len(names):
        raise RuntimeError(
            "missing labels " + ",".join(k for k in names if k not in crops)
        )
    return sheet(crops, names)
