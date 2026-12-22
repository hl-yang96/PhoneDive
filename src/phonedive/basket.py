"""Optional opt-in basket writes. One item per spoken category, no checkout."""

import asyncio
import re

import numpy as np

from .guard import ProtectedTarget


def plus(image, x, y):
    """Recognise a white cross inside a green disc. Reject an existing badge."""
    r = round(image.width * 0.032)
    if r < 8 or not (
        r * 2 < x < image.width - 2 * r and r * 2 < y < image.height - 2 * r
    ):
        return False
    a = np.asarray(
        image.crop((x - r * 2, y - r * 2, x + r * 2, y + r * 2)).convert("RGB"),
        dtype=np.int16,
    )
    red, green, blue = a.transpose(2, 0, 1)
    disc = (green > 130) & (green - red > 65) & (green - blue > 45)
    badge = (red > 170) & (red - green > 65) & (red - blue > 45)
    core = disc[r : 3 * r, r : 3 * r]
    if core.mean() < 0.39 or badge[: 2 * r, 2 * r :].mean() > 0.055:
        return False
    yy, xx = np.nonzero(core)
    cx = r + round(float(xx.mean()))
    cy = r + round(float(yy.mean()))
    m = max(3, r // 2)
    crop = a[cy - m : cy + m, cx - m : cx + m]
    white = crop.min(axis=2) > 175
    return bool(
        white.mean(0).max() > 0.7 and white.mean(1).max() > 0.7 and white.mean() < 0.6
    )


def allowed(text):
    return bool(
        re.search(r"加购|加入购物车|加到购物车|放进购物车", text)
        and not re.search("别|不要|不加|不用|取消|停止|只看|先不|不买|不需要", text)
    )


def product(rows, x, y, size):
    w, h = size
    fragments = [
        r["text"]
        for r in rows
        if (r["bounds"][0] < w / 2) == (x < w / 2)
        and y - 0.14 * h < r["bounds"][1] < y + 5
    ]
    label = "".join(fragments)
    if not re.search(r"[¥￥]", label) or re.search(
        r"结算|支付|下单|购买|兑换|加入购物车成功", label
    ):
        return ""
    return label[:55]


def matches(query, text, label):
    # Require at least two consecutive shared characters from the same ingredient.
    return any(
        query[i : i + 2] in text and query[i : i + 2] in label
        for i in range(len(query) - 1)
    )


class Basket:
    def __init__(self, dev, limit, emit):
        if not 1 <= limit <= 12:
            raise ValueError("Set a basket limit of 1 to 12")
        self.dev, self.limit, self.emit = dev, limit, emit
        self.query = ""
        self.attempted = {}
        self.confirmed = {}

    def facts(self):
        return f"上次搜索词{self.query}，已核实加购{self.confirmed}，已尝试不可重复{list(self.attempted)}。"

    def report(self):
        return f"已看到加购成功提示 {len(self.confirmed)} 次。未确认 {len(self.attempted) - len(self.confirmed)} 次。未结算。"

    async def apply(self, f, rows, line, cmd, text):
        dev = self.dev
        w, h = dev.size
        store = bool(re.search(r"retail|mallmsc", f.window, re.IGNORECASE))
        if cmd.startswith("I "):
            query = cmd[2:]
            if not store or not any(
                "搜索" in r["text"] and r["bounds"][1] < 0.15 * h for r in rows
            ):
                raise ProtectedTarget()
            if not await dev.act(f, cmd):
                return False
            self.query = query
            new = await dev.observe(False)
            if new.window != f.window:
                return False
            hits = [
                r["bounds"]
                for r in await dev.audit
                if r["text"].strip() == "搜索"
                and r["bounds"][1] < 0.15 * h
                and r["bounds"][0] > 0.66 * w
            ]
            if len(hits) == 1:
                l, t, r, b = hits[0]
                if await dev.act(new, f"T {(l + r) // 2} {(t + b) // 2}"):
                    await asyncio.sleep(0.25)
            return True
        if not cmd.startswith("T "):
            return await dev.act(f, cmd)
        _, x, y = cmd.split()
        x, y = int(x), int(y)
        if line.startswith("T "):
            if (
                re.search("加号|加购|加入|数量|减号|购物车", line)
                or store
                and y > 0.16 * h
                and (plus(f.image, x, y) or x > 0.78 * w or 0.38 * w < x < 0.5 * w)
            ):
                raise ProtectedTarget()
            return await dev.act(f, cmd)
        if (
            not line.startswith("G ")
            or not store
            or not allowed(text)
            or not 0.16 * h < y < 0.86 * h
        ):
            raise ProtectedTarget()
        label = product(rows, x, y, dev.size)
        q = self.query
        if (
            not q
            or line.split(maxsplit=3)[-1] != q
            or not matches(q, text, label)
            or len(self.attempted) >= self.limit
            or not any(q in r["text"] and r["bounds"][1] < 0.12 * h for r in rows)
            or any(matches(q, text, old) for old in self.attempted.values())
            or q in self.attempted
            or not plus(f.image, x, y)
            or any("加入购物车成功" in r["text"] for r in rows)
        ):
            raise ProtectedTarget()
        if not await dev.act(f, cmd):
            return False
        self.attempted[q] = label
        for _ in range(3):
            await asyncio.sleep(0.17)
            new = await dev.observe(False)
            if new.window != f.window:
                break
            if any("加入购物车成功" in r["text"] for r in await dev.audit):
                self.confirmed[q] = label
                self.emit("verify", query=q)
                return True
        raise RuntimeError("unconfirmed basket change, do not retry")
