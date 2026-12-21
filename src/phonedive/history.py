"""Review one new history item at a time. Never infer a delete button from coordinates."""

import argparse
import json
import os
import re
import time
import xml.etree.ElementTree as ET
from pathlib import Path

from PIL import ImageChops

from .device import Phone, select
from .reset import load, removable
from .runtime import mask


def label(node):
    return {node.get(k, "").strip() for k in ("text", "content-desc")} - {""}


def target(root, package, word, history, size):
    if not word or not any(
        label(n) & {"搜索历史", "历史搜索", "最近搜索", "搜索记录"}
        for n in root.iter("node")
    ):
        raise RuntimeError("unrecognized history screen")
    # A header trash icon can erase the entire history without a dialog.
    # Require every reviewed entry on screen before even offering a preview.
    labels = [label(n) for n in root.iter("node")]
    if any(sum(entry in names for names in labels) != 1 for entry in history):
        raise RuntimeError("incomplete or ambiguous history")
    matches = [n for n in root.iter("node") if word in label(n)]
    if len(matches) != 1:
        raise RuntimeError("missing or ambiguous entry")
    item = matches[0]
    rows = [n for n in root.iter("node") if item in list(n)]
    if len(rows) != 1:
        raise RuntimeError("no individual row")
    row = rows[0]
    if any(
        label(n) & {"搜索历史", "历史搜索", "最近搜索", "搜索记录"}
        for n in row.iter("node")
    ):
        raise RuntimeError("history group control")
    children = list(row)
    controls = [
        n
        for n in children
        if label(n)
        in ({"删除"}, {"删除该条记录"}, {"删除此条搜索记录"}, {"删除" + word})
    ]
    if (
        len(children) != 2
        or len(controls) != 1
        or controls[0] is item
        or any(len(c) for c in children)
    ):
        raise RuntimeError("no exclusive delete control")
    button = controls[0]
    if any(n.get("package") != package for n in (row, item, button)) or any(
        button.get(k) != "true" for k in ("clickable", "enabled")
    ):
        raise RuntimeError("unexpected control")
    if any((label(n) & set(history)) - {word} for n in row.iter("node")):
        raise RuntimeError("shared delete control")

    def rect(n):
        values = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", n.get("bounds", ""))
        if not values:
            raise RuntimeError("invalid bounds")
        return tuple(map(int, values.groups()))

    x, y, r, b = rect(button)
    w, h = size
    left, top, right, bottom = rect(row)
    a, c, d, e = rect(item)
    if not (
        0 <= left <= a < d <= x < r <= right <= w
        and 0.06 * h < top <= min(y, c)
        and max(b, e) <= bottom < 0.94 * h
        and top < bottom
        and max(c, y) < min(b, e)
        and bottom - top < h * 0.16
        and r - x < w * 0.23
    ):
        raise RuntimeError("button does not belong to entry")
    return (x + r) // 2, (y + b) // 2


def tree(p):
    raw = p.adb("exec-out", "uiautomator", "dump", "/dev/tty")
    return ET.fromstring(raw[raw.index(b"<?xml") : raw.index(b"</hierarchy>") + 12])


def main():
    os.umask(0o077)
    ap = argparse.ArgumentParser()
    ap.add_argument("page", type=Path)
    ap.add_argument("--serial", required=True)
    ap.add_argument("--index", type=int, required=True)
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    old, _ = load(a.page / "before")
    after, reviewed = load(a.page / "after")
    approved = json.loads((a.page / "after/review.json").read_text())["individual_only"]
    if (
        old.account_digest != after.account_digest
        or old.package != after.package
        or not 0 <= a.index < len(approved)
    ):
        raise RuntimeError("identity or index mismatch")
    word = approved[a.index]
    if word not in removable(old, after, approved):
        raise RuntimeError("not attributable")
    p = Phone(select(a.serial), old.package)
    with p.lease():
        p.check()
        if p.window.split()[-1] != after.activity:
            raise RuntimeError("unexpected activity")
        xml = tree(p)
        pos = target(xml, old.package, word, after.history, after.size)
        now = p.png()
        p.check()
        if (
            now.size != after.size
            or ImageChops.difference(mask(now), mask(reviewed)).getbbox()
        ):
            raise RuntimeError("screen changed since review")
        if not a.apply:
            print("Matched a single reviewed entry. No action.")
            return
        result = a.page / ("delete-" + str(a.index))
        result.mkdir(mode=0o700, exist_ok=False)
        p.adb("shell", "input", "tap", *map(str, pos))
        time.sleep(0.45)
        p.check()
        p.png().save(result / "verify.png")
        current = tree(p)
        p.check()
        seen = set().union(*(label(n) for n in current.iter("node")))
        if (
            word in seen
            or not set(after.history).difference([word]).issubset(seen)
            or not seen.intersection({"搜索历史", "历史搜索", "最近搜索", "搜索记录"})
        ):
            raise RuntimeError("inspect result, never retry blindly")
        print(
            "Entry no longer present. Visually review verify.png and capture restored state."
        )


if __name__ == "__main__":
    main()
