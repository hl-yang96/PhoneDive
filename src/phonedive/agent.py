"""Supervised visual browsing in a single foreground Android package."""

import argparse
import asyncio
import json
import os
import re
import struct
import time
import xml.etree.ElementTree as ET
from contextlib import nullcontext
from pathlib import Path

import httpx

from .device import CACHE, NoFocus, Phone, select, server
from .duplex import (
    Frame,
    changed,
    discussion_footer,
    fixed_navigation,
    local_motion,
    run,
    stable_chrome,
    stable_page_body,
    stream,
)
from .guard import ProtectedTarget
from .motion_guard import remote_band
from .paging import drag, page
from .readiness import dim_overlay, placeholders
from .record import Recording
from .review import check_answer
from .runtime import grid, mask
from .scan import delta
from .video import Video
from .vision import inspect_screen, vision_tool
from .wheel import drag_path


def focused_text_matches(raw, package, expected):
    """Accept only an exact readback from the one focused, visible input."""
    try:
        root = ET.fromstring(
            raw[raw.index(b"<?xml") : raw.rindex(b"</hierarchy>") + 12]
        )
    except (ValueError, ET.ParseError):
        return False
    fields = [
        n
        for n in root.iter("node")
        if n.get("focused") == "true" and n.get("class") == "android.widget.EditText"
    ]
    return len(fields) == 1 and all(
        (
            fields[0].get("package") == package,
            fields[0].get("password") == "false",
            fields[0].get("enabled") == "true",
            fields[0].get("visible-to-user", "true") == "true",
            fields[0].get("text") == expected,
        )
    )


def visual_query(image, rows, text, tool):
    """Re-read a search icon merged into an otherwise exact query."""
    target = "".join(text.split()).casefold()
    if not target:
        return False
    for row in rows:
        x, y, right, bottom = row["bounds"]
        if not (0.033 * image.height < y < bottom < 0.15 * image.height):
            continue
        token = "".join(row["text"].split()).casefold()
        if token == target:
            return True
        # Never accept a substring, letter prefix, or truncated suffix. Only
        # re-check a single, visually separated bullet in the leading gutter.
        if (
            token not in ("•" + target, "●" + target)
            or not 0 < x < image.width * 0.22
            or len(target) < 2
            or not target.isalnum()
        ):
            continue
        # Find the blank gap after the icon, rather than cutting the query to fit.
        h = bottom - y
        start = x + int(h * 0.45)
        end = min(right - 1, x + int(h * 1.65))
        band = image.convert("L").crop((start, y, end, bottom)) if end > start else None
        if band is None:
            continue
        gap = 0
        for col in range(band.width):
            lo, hi = band.crop((col, 0, col + 1, h)).getextrema()
            gap = gap + 1 if hi - lo < 22 and lo > 180 else 0
            if gap >= max(3, round(0.16 * h)):
                break
        else:
            continue
        part = image.crop(
            (start + col - gap // 2, max(0, y - h // 3), image.width, bottom + h // 3)
        )
        return any(
            "".join(r["text"].split()).casefold() == target and r["bounds"][0] < h
            for r in inspect_screen(part, tool)
        )
    return False


class CaptureTransition(RuntimeError):
    """Both windows are in the requested application. Discard the image."""


class MetricOverlap(RuntimeError):
    """Never dispatch on a possible control. Ask for a different target."""


PRIVATE_FORM = re.compile(
    r"订单填写|填写订单|填写预订信息|确认并支付|^去支付|^联系手机|^驾驶员信息|"
    r"^(?:身份证|证件号).*[*＊]{2}|(?<!\d)1[3-9]\d{9}(?!\d)|^paymentdetails$|^checkout$",
    re.IGNORECASE,
)


def reject_private_form(rows):
    for row in rows:
        text = "".join(row["text"].split())
        # Benefits copy can explain when a reward is redeemed. Only remove
        # that grammatical clause. A second match still vetoes the frame.
        text = re.sub(r"可在填写订单时(?:进行)?(?:兑换|使用)", "", text)
        if PRIVATE_FORM.search(text):
            raise RuntimeError("protected action")


def audit_observation(image, rows, *, allow_extract=False):
    """A catalog with a personal footer can expose only its public spec lines.

    Preserve every row for safety checks. Permit only a single OS Back from
    the source frame, even when the payment button has not loaded yet.
    """
    texts = ["".join(row["text"].split()) for row in rows]
    marker = any("证件要求" in t for t in texts)
    if not (marker and allow_extract):
        reject_private_form(rows)
        if marker:
            raise RuntimeError("protected action")
        shield_suggestions(image, rows)
        return rows
    # Never relax a login, verification, order form or unmasked contact.
    public = []
    for row, text in zip(rows, texts):
        if "bounds" not in row:
            raise RuntimeError("protected action")
        left, top, right, bottom = row["bounds"]
        if text == "去支付" and top >= image.height * 0.85:
            continue
        reject_private_form([row])
        if "证件要求" in text and top < image.height * 0.64:
            raise RuntimeError("protected action")
        if (
            0.09 * image.height < top < bottom < 0.55 * image.height
            and re.fullmatch(
                r"[A-Za-z0-9座门自动手挡档排量上下个寸行李箱簯可容纳件驱点·，,./升厢型-]{2,40}",
                text,
            )
            and re.search(r"\d座|\d寸行李", text)
            and not re.search(r"\d{4}", text)
        ):
            public.append((left, top, right, bottom))
    guarded = [{**r, "_exit_only": True} for r in rows]
    protect(guarded, "F")
    image.info["phonedive_extract"] = tuple(
        (x / image.width, y / image.height, r / image.width, b / image.height)
        for x, y, r, b in public
    )
    return guarded


def shield_suggestions(image, rows):
    # Keep the raw device pixels only in memory for stale-action checks.
    # Coordinates are fractions so thumbnails inherit the same exclusions.
    bounds = []
    for row in rows:
        compact = "".join(row["text"].split())
        if re.search(r"\d{2,3}[*＊•]{3,}\d{2,4}", compact):
            if "bounds" not in row:
                raise RuntimeError("protected action")
            _, top, _, bottom = row["bounds"]
            bounds.append(
                (
                    max(0, top / image.height - 0.045),
                    min(1, bottom / image.height + 0.045),
                )
            )
        if re.search(
            r"(?:已同步|根据).{0,8}(?:住宿|酒店|机票|火车票)订单",
            "".join(row["text"].split()),
        ):
            top = row["bounds"][1] / image.height
            bounds.append((max(0, top - 0.014), min(1, top + 0.128)))
    if bounds:
        image.info["phonedive_hidden"] = tuple(bounds)


def clipped_offer(frame, rows, cmd):
    """A price summary plus a cut-off action strip is not a safe tap target."""
    if not cmd.startswith("T "):
        return False
    y = int(cmd.split()[2])
    h = frame.image.height
    # The bottom of the preview is masked. Do not infer a hidden label.
    return y >= 0.87 * h and any(
        re.search(r"总价|合计|在线付|日均|应付|订单金额", row["text"]) for row in rows
    )


def protect(rows, cmd):
    if not rows:
        raise RuntimeError("unreadable screen")
    if any(row.get("_exit_only") for row in rows):
        if cmd not in ("B", "F") or not all(row.get("_exit_only") for row in rows):
            raise RuntimeError("protected action")
        reject_private_form([r for r in rows if "".join(r["text"].split()) != "去支付"])
    else:
        reject_private_form(rows)
    metric = denied = False
    for row in rows:
        text = row["text"].replace(" ", "")
        if re.search(
            "拖动滑块|安全验证|访问受限|操作频繁|请完成验证|登录/注册|验证码|captcha|verifyyouridentity",
            text,
            re.IGNORECASE,
        ):
            raise RuntimeError("verification required")
        if cmd.startswith("T "):
            _, x, y = cmd.split()
            l, t, r, b = row["bounds"]
            if (
                l - 28 <= int(x) <= r + 28
                and t - 24 <= int(y) <= b + 24
                and re.search(
                    "^订$|^购$|填写订单|订单填写|预订|预定|立即租|去租车|确认租车|立即用车|确认用车|立即预约|锁定车辆|下一步|立即订|发布|发送|结算|下单|支付|购买|开通|领券|提交|收货|兑换|会员|充值|确认订单|立即买|删除|同意|允许|登录|加购|购物车|关注|收藏|分享|授权|转账|buy|pay|send|delete|confirm|allow|agree|submit|order|subscribe",
                    text,
                    re.IGNORECASE,
                )
            ):
                if re.search(r"\d(?:万|千|人)?收藏$", text) and not re.search(
                    "预订|支付|下单|领取|关注|立即|购买|分享|删除|确认", text
                ):
                    metric = True
                    continue
                # Scan the remaining labels too. A page-wide veto must win
                # even if a protected button happens to be the first OCR row.
                denied = True
    if denied:
        raise ProtectedTarget()
    if metric:
        raise MetricOverlap("protected action near metric")


def fixed_tab(a, b, cmd):
    if not cmd.startswith("T ") or not fixed_navigation(a, b):
        return False
    _, x, y = cmd.split()
    x, y = int(x), int(y)
    w, h = a.image.size
    if x < 48 or x + 48 >= w or y - 36 < h * 0.05 or y + 36 > h * 0.30:
        return False
    from PIL import ImageChops

    box = (x - 48, y - 36, x + 48, y + 36)
    diff = ImageChops.difference(
        a.image.crop(box).convert("RGB"), b.image.crop(box).convert("RGB")
    )
    return all(hi < 36 for _, hi in diff.reduce(3).getextrema())


def static_label_target(a, b, cmd):
    """Only a stationary target away from both the video and any ticker."""
    if not cmd.startswith("T ") or not stable_page_body(a, b):
        return False
    _, x, y = cmd.split()
    x, y = int(x), int(y)
    w, h = a.image.size
    if not (0 < x < w and 0.33 * h + 36 <= y <= h * 0.94 - 36):
        return False
    from PIL import ImageChops

    region = (0, y - 36, w, y + 36)
    diff = ImageChops.difference(
        a.image.crop(region).convert("RGB"), b.image.crop(region).convert("RGB")
    )
    return all(hi < 60 for _, hi in diff.getextrema()) and all(
        hi < 22 for _, hi in diff.reduce(3).getextrema()
    )


def stable_form(a, b, cmd):
    """An unchanged, populated centre panel with motion only outside it."""
    if (
        not cmd.startswith("T ")
        or not a.window
        or a.window != b.window
        or a.image.size != b.image.size
        or b.seq <= a.seq
        or b.stamp <= a.stamp
    ):
        return False
    _, x, y = cmd.split()
    x, y = int(x), int(y)
    w, h = a.image.size
    if h < 400 or not (0 < x < w and h * 0.2 + 36 <= y <= h * 0.7 - 36):
        return False
    old, new = grid(a.image), grid(b.image)
    if not 0.075 < delta(old, new) <= 0.235:
        return False
    from PIL import ImageChops, ImageStat

    region = (0, 58, 144, 202)
    if (
        delta(old.crop(region), new.crop(region)) > 0.00015
        or ImageStat.Stat(old.crop(region)).stddev[0] < 14
    ):
        return False
    box = (max(0, x - 72), y - 36, min(w, x + 72), y + 36)
    diff = ImageChops.difference(
        a.image.crop(box).convert("RGB"), b.image.crop(box).convert("RGB")
    )
    return all(hi < 60 for _, hi in diff.getextrema()) and all(
        hi < 22 for _, hi in diff.reduce(3).getextrema()
    )


def isolated_banner(a, b, cmd, *, dual=False):
    """A changing banner outside an otherwise identical, populated form."""
    if (
        not cmd.startswith("T ")
        or not a.window
        or a.window != b.window
        or a.image.size != b.image.size
        or a.seq >= b.seq
        or a.stamp >= b.stamp
    ):
        return False
    _, x, y = cmd.split()
    x, y = int(x), int(y)
    w, h = a.image.size
    if y - 36 < h * 0.25 or h < 400:
        return False
    old, new = grid(a.image), grid(b.image)
    # A second carousel requires a fixed footer and a stable middle sheet.
    if not 0.075 < delta(old, new) <= 0.19:
        return False
    body = (0, 72, old.width, old.height)
    if dual:
        if y + 36 > h * 0.70:
            return False
        body = (0, 72, old.width, 216)
        footer = (0, 260, old.width, old.height)
        if delta(old.crop(footer), new.crop(footer)) > 0.001:
            return False
        for start, end in ((12, 68), (216, 260)):
            band = (0, start, old.width, end)
            if delta(old.crop(band), new.crop(band)) < 0.06:
                return False
    if delta(old.crop(body), new.crop(body)) > 0.0008:
        return False
    from PIL import ImageChops, ImageStat

    if ImageStat.Stat(old.crop(body)).stddev[0] < 14:
        return False
    box = (max(0, x - 48), y - 36, min(w, x + 48), min(h, y + 36))
    diff = ImageChops.difference(
        a.image.crop(box).convert("RGB"), b.image.crop(box).convert("RGB")
    )
    return all(hi < 36 for _, hi in diff.reduce(3).getextrema())


class Android:
    dispatch_veto = None

    def allow_dispatch(self):
        # A slow-track veto may arrive during OCR, focus checks or input setup.
        if self.dispatch_veto and self.dispatch_veto():
            self.event("dispatch_veto")
            return False
        return True

    def __init__(self, p, v, tool, event):
        self.p, self.v, self.tool, self.event = p, v, tool, event
        self.window = None
        self.audit = None
        self.paged = False
        self.observe_after_page = False
        self.expected_page_window = None
        self.scroll_only = False
        self.pending_resume = None
        self.dispatch_frame = None
        self.precheck_idle = False
        self.prefetch = None
        self.stale_before_dispatch = False
        self.refresh_idle = False
        self.socket_back = False
        self.low_latency = False
        self.voice_browse = False
        self.input_after = None
        self.last_skeleton = None
        self.coalesce_fades = False
        self.unresolved_fade = False
        self.page_backend = "scrcpy"
        self.on_motion = None
        self.motion_start = None
        self.page_brake = None
        self.slow_readbacks = {}
        self.stuck_pages = 0
        self.size = v.latest()[2].size

    def focus(self):
        for i in range(6):
            self.p.window = None
            try:
                self.p.check()
                return self.p.window
            except NoFocus:
                if i == 5:
                    raise
                time.sleep(0.075)

    def latest(self):
        if self.v.error:
            raise RuntimeError("video lost")
        n, t, im = self.v.latest()
        if im.size != self.size:
            raise RuntimeError("rotation")
        return Frame(n, t, mask(im), self.window)

    def fresh(self, base=False):
        self.window = self.focus()
        if self.expected_page_window is not None:
            if self.window != self.expected_page_window:
                raise RuntimeError("unexpected navigation during scroll")
            self.expected_page_window = None
        f = self.latest()
        if not base and self.refresh_idle and time.monotonic() - f.stamp > 0.85:
            started = time.monotonic()
            ok = self.v.refresh()
            self.event(
                "refresh", ok=ok, cost_ms=round(1000 * (time.monotonic() - started))
            )
            if ok:
                f = self.latest()
                if self.focus() != self.window:
                    raise CaptureTransition("window changed during refresh")
        if base or time.monotonic() - f.stamp > 0.85:
            im = self.p.png()
            if im.size != self.p.display:
                raise RuntimeError("display changed")
            f = Frame(f.seq, time.monotonic(), mask(im.resize(self.size)), self.window)
            if self.focus() != self.window:
                raise CaptureTransition("window changed during capture")
        return f

    async def inspect_frame(self, frame):
        return await asyncio.to_thread(inspect_screen, frame.image, self.tool)

    async def observe(self, base):
        await self.stop_precheck()
        for attempt in range(3):
            try:
                f = await asyncio.to_thread(self.fresh, base)
                prior = self.dispatch_frame if self.coalesce_fades else None
                faded = prior is not None and dim_overlay(prior.image, f.image)
                if not base and (placeholders(f.image) or faded):
                    if not faded and self.same_skeleton(f):
                        self.event("loading_repeat")
                    else:
                        f = await self.wait_for_content(f, prior=prior)
                else:
                    self.last_skeleton = None
                self.unresolved_fade = prior is not None and dim_overlay(
                    prior.image, f.image
                )
                break
            except CaptureTransition:
                self.event("capture_transition", attempt=attempt + 1)
                if attempt == 2:
                    raise
                await self.settle()
        if not base and not self.refresh_idle:
            self.prefetch = asyncio.create_task(self.early_check(f))
        if self.audit:
            self.audit.cancel()
            await asyncio.gather(self.audit, return_exceptions=True)
        self.audit = asyncio.create_task(
            self.inspect_frame(f)
            if getattr(self, "share_ocr", False) is True
            else Android.inspect_frame(self, f)
        )
        rows = await self.audit
        audited = audit_observation(
            f.image, rows, allow_extract=self.exit_only_allowed(f) is True
        )
        if (
            self.scroll_only is True
            and audited is rows
            and os.getenv("PHONEDIVE_LIST_WRITER") == "1"
        ):
            from .review import list_labels

            f.image.info["phonedive_labels"] = list_labels(f.image, rows)
        if audited is not rows:
            self.audit = asyncio.get_running_loop().create_future()
            self.audit.set_result(audited)
            self.event("exit_only")
        if (
            not base
            and self.refresh_idle
            and self.precheck_idle is True
            and audited is rows
        ):
            self.prefetch = asyncio.create_task(self.early_check(f))
        return f

    def exit_only_allowed(self, frame):
        return False

    def same_skeleton(self, frame):
        # An unchanged grid can be a populated table. Reuse only the
        # wait decision. Fresh focus, OCR and dispatch checks still run.
        prior = getattr(self, "last_skeleton", None)
        return (
            self.low_latency is True
            and prior is not None
            and prior[0] == frame.window
            and time.monotonic() - prior[1] < 12
            and prior[2] == grid(frame.image)
        )

    async def wait_for_content(self, f, timeout=0.72, *, prior=None):
        """On a skeleton, coalesce read-only frames. Refresh and audit normally."""

        def loading(image):
            return placeholders(image) or (
                prior is not None and dim_overlay(prior.image, image)
            )

        fade = prior is not None and dim_overlay(prior.image, f.image)
        if fade:
            self.event("dim_overlay")
        start = time.monotonic()
        deadline = start + timeout
        last = f
        quiet_since = None
        while (left := deadline - time.monotonic()) > 0:
            await asyncio.to_thread(self.v.wait, last.seq, min(0.060, left))
            current = self.latest()
            if current.seq != last.seq:
                if loading(current.image):
                    quiet_since = None
                elif not fade:
                    break
                elif (
                    quiet_since is None
                    or delta(grid(last.image), grid(current.image)) > 0.004
                ):
                    quiet_since = time.monotonic()
                last = current
            if quiet_since is not None and time.monotonic() - quiet_since >= 0.095:
                break
        # Never use the sampled image as proof of foreground or permission.
        fresh = await asyncio.to_thread(self.fresh)
        self.last_skeleton = (
            (fresh.window, time.monotonic(), grid(fresh.image))
            if not fade and placeholders(fresh.image)
            else None
        )
        self.event(
            "loading_wait",
            cost_ms=round(1000 * (time.monotonic() - start)),
            resolved=not loading(fresh.image),
        )
        return fresh

    async def early_check(self, frame):
        # Read-only. Do not touch shared focus state from the worker.
        await asyncio.sleep(0.82 if self.precheck_idle else 0.94)
        latest = self.latest()
        if latest.seq != frame.seq and time.monotonic() - latest.stamp < 0.60:
            return None
        seq = latest.seq
        t = time.monotonic()
        try:
            im = await asyncio.to_thread(self.p.png)
        except (OSError, RuntimeError):
            self.event("precheck_miss")
            return None
        if im.size != self.p.display or self.latest().seq != seq:
            return None
        self.event("precheck", cost_ms=round((time.monotonic() - t) * 1000))
        return Frame(seq, time.monotonic(), mask(im.resize(self.size)), frame.window)

    async def stop_precheck(self):
        if self.prefetch:
            if not self.prefetch.done():
                self.prefetch.cancel()
            await asyncio.gather(self.prefetch, return_exceptions=True)
            self.prefetch = None

    def audit_departure(self, frame, rows):
        """Recheck a new sample before a coordinate-free exit only."""
        if any("证件要求" in "".join(row["text"].split()) for row in rows):
            return audit_observation(
                frame.image, rows, allow_extract=self.exit_only_allowed(frame) is True
            )
        return rows

    async def valid(self, f, cmd):
        ttl = 75 if cmd.startswith(("F ", "X ")) else 22
        cached = None
        if self.prefetch and self.prefetch.done() and not self.prefetch.cancelled():
            cached = self.prefetch.result()
        if (
            cached
            and not self.pending_resume
            and time.monotonic() - cached.stamp < 0.60
            and self.latest().seq == cached.seq
        ):
            if await asyncio.to_thread(self.focus) != f.window:
                return False
            if (
                self.latest().seq == cached.seq
                and time.monotonic() - cached.stamp < 0.72
            ):
                self.event(
                    "precheck_hit",
                    age_ms=round(1000 * (time.monotonic() - cached.stamp)),
                )
                valid = time.monotonic() - f.stamp < ttl and not changed(f, cached, cmd)
                if valid and cmd.startswith("T "):
                    self.dispatch_frame = cached
                if valid or not self.voice_browse or not cmd.startswith("T "):
                    return valid
        try:
            new = await asyncio.to_thread(self.fresh)
        except CaptureTransition:
            self.event("capture_transition", attempt=1)
            return False
        if (
            cmd == "B"
            and f.window == new.window
            and f.image.size == new.image.size
            and time.monotonic() - f.stamp < ttl
            and changed(f, new, cmd)
        ):
            # A playing header can invalidate even Android's coordinate-free
            # Back. Require an unchanged, populated body on three samples,
            # the same window, and a new safety audit. Never applies to taps.
            if (
                not self.pending_resume
                and not getattr(self, "supervised_cart", False)
                and stable_page_body(f, new)
            ):
                rows = await asyncio.to_thread(inspect_screen, new.image, self.tool)
                protect(self.audit_departure(new, rows), "B")
                last = await asyncio.to_thread(self.fresh)
                if (
                    time.monotonic() - f.stamp < ttl
                    and stable_page_body(f, last)
                    and stable_page_body(new, last)
                ):
                    self.event("header_back")
                    return True
                return False
            # Back only: a carousel may replace the entire content area.
            # Confirm the old and current screens both have the same visible
            # discussion bar. Never extend this to taps, typing or swipes.
            if stable_chrome(f, new):
                original = await self.audit
                rows = await asyncio.to_thread(inspect_screen, new.image, self.tool)
                protect(self.audit_departure(new, rows), "B")

                if discussion_footer(original, self.size[1]) & discussion_footer(
                    rows, self.size[1]
                ):
                    last = await asyncio.to_thread(self.fresh)
                    if (
                        time.monotonic() - f.stamp < ttl
                        and stable_chrome(f, last)
                        and not changed(new, last)
                    ):
                        self.event("media_back")
                        return True
            # Back only. Require repeated motion in the same narrow region,
            # no moving edges, a second safety audit and the same window.
            old, current = grid(f.image), grid(new.image)
            band = local_motion(old, current)
            if band and delta(old, current) < 0.245:
                rows = await asyncio.to_thread(inspect_screen, new.image, self.tool)
                protect(self.audit_departure(new, rows), cmd)
                if await asyncio.to_thread(self.focus) != f.window:
                    return False
                later = self.latest()
                if (
                    later.seq > new.seq
                    and local_motion(old, grid(later.image)) == band
                    and local_motion(current, grid(later.image)) is not None
                    and time.monotonic() - f.stamp < ttl
                ):
                    self.event("animated_back")
                    return True
        valid = time.monotonic() - f.stamp < ttl and not changed(f, new, cmd)
        if (
            not valid
            and cmd == "N"
            and self.page_backend == "bounded"
            and self.pending_resume is None
            and not getattr(self, "supervised_cart", False)
            and time.monotonic() - f.stamp < ttl
            and stable_page_body(f, new)
        ):
            rows = await asyncio.to_thread(inspect_screen, new.image, self.tool)
            protect(rows, cmd)
            last = await asyncio.to_thread(self.fresh)
            if (
                time.monotonic() - f.stamp < ttl
                and stable_page_body(f, last)
                and stable_page_body(new, last)
            ):
                self.event("page_revalidated")
                valid = True
        band = not valid and self.voice_browse and remote_band(f, new, cmd)
        tab = not valid and fixed_tab(f, new, cmd)
        dual = not valid and isolated_banner(f, new, cmd, dual=True)
        header = not valid and isolated_banner(f, new, cmd)
        panel = (
            not valid
            and not tab
            and not dual
            and not header
            and stable_form(f, new, cmd)
        )
        label = not (valid or tab or dual or header or panel) and static_label_target(
            f, new, cmd
        )
        if (
            not valid
            and self.pending_resume is None
            and not getattr(self, "supervised_cart", False)
            and time.monotonic() - f.stamp < ttl
            and (label or panel or tab or dual or header or band)
        ):
            # Re-audit even the changed header. No action is sent before
            # confirming the window and body again after this audit.
            rows = await asyncio.to_thread(inspect_screen, new.image, self.tool)
            protect(rows, cmd)
            if label or panel or dual or tab or band:
                # Require a text label under the tap in both safety audits.
                _, x, y = cmd.split()

                def under(items):
                    return {
                        row["text"].strip()
                        for row in items
                        for l, t, r, b in [row["bounds"]]
                        if l - 5
                        <= int(x)
                        <= r + (48 if panel and len(row["text"].strip()) >= 2 else 5)
                        and t - 6 <= int(y) <= b + 6
                        and len(row["text"].strip()) >= (2 if label else 1)
                    }

                if self.audit is None or not (under(await self.audit) & under(rows)):
                    self.stale_before_dispatch = True
                    self.event("stale_target", window_changed=False, expired=False)
                    return False
            try:
                last = await asyncio.to_thread(self.fresh)
            except CaptureTransition:
                return False
            if (
                time.monotonic() - f.stamp < ttl
                and (
                    remote_band(f, last, cmd)
                    if band
                    else static_label_target(f, last, cmd)
                    if label
                    else stable_form(f, last, cmd)
                    if panel
                    else fixed_tab(f, last, cmd)
                    if tab
                    else isolated_banner(f, last, cmd, dual=dual)
                )
                and last.seq >= new.seq
                and (
                    remote_band(new, last, cmd)
                    if band
                    else static_label_target(new, last, cmd)
                    if label
                    else not changed(new, last, cmd)
                )
            ):
                self.event(
                    "remote_band_revalidated"
                    if band
                    else "label_revalidated"
                    if label
                    else "form_revalidated"
                    if panel
                    else "tab_revalidated"
                    if tab
                    else "edges_revalidated"
                    if dual
                    else "header_revalidated"
                )
                new, valid = last, True
        if (
            not valid
            and (cmd.startswith("T ") or cmd in ("N", "P"))
            and self.pending_resume is None
        ):
            self.stale_before_dispatch = True
            self.event(
                "stale_target",
                window_changed=new.window != f.window,
                expired=time.monotonic() - f.stamp >= ttl,
            )
        if valid and self.pending_resume is not None:
            valid = self.pending_resume.command == cmd and self.pending_resume.matches(
                new
            )
        if valid and cmd.startswith("T "):
            self.dispatch_frame = new
        return valid

    async def confirm_sheet(self, frame):
        """Reject loading, unreadable or moving sheets before acting on a receipt."""
        rows = await self.audit
        protect(rows, "F")
        if self.unresolved_fade or placeholders(frame.image) or len(rows) < 4:
            return False
        current = self.latest()
        return (
            current.seq >= frame.seq
            and current.image.size == frame.image.size
            and current.window == frame.window
            and delta(grid(frame.image), grid(current.image)) < 0.012
        )

    async def resume_checked(self, f, reservation):
        self.pending_resume = reservation
        try:
            return await self.act(f, reservation.command)
        finally:
            self.pending_resume = None

    async def check_action(self, frame, rows, cmd):
        protect(rows, cmd)
        if cmd.startswith("T ") and any(
            lo <= int(cmd.split()[2]) / frame.image.height <= hi
            for lo, hi in frame.image.info.get("phonedive_hidden", ())
        ):
            raise ProtectedTarget()
        if clipped_offer(frame, rows, cmd):
            raise ProtectedTarget()

    def _visual_readback(self, text):
        if self.input_after is not None:
            frame = self.latest()
            if (
                frame.stamp > self.input_after
                and frame.window == self.window
                and time.monotonic() - frame.stamp < 0.45
            ):
                im = frame.image
                rows = inspect_screen(
                    im.crop((0, 0, im.width, int(im.height * 0.28))), self.tool
                )
                if visual_query(im, rows, text, self.tool):
                    return True
        actual = self.p.png()
        audit = inspect_screen(
            actual.crop((0, 0, actual.width, int(0.28 * actual.height))), self.tool
        )
        return visual_query(actual, audit, text, self.tool)

    def _focused_readback(self, package, text):
        raw = self.p.adb("exec-out", "uiautomator", "dump", "/dev/tty")
        return focused_text_matches(raw, package, text)

    async def verify_input(self, window, text):
        # Keep the fast visual path on apps where it works. When repeated
        # icon/text merges forced a dump, overlap the next two read-only
        # checks. No detached worker or input is allowed after return.
        package = self.p.package
        misses = self.slow_readbacks.get(package, 0)
        if await asyncio.to_thread(self.focus) != window:
            raise RuntimeError("input focus changed")
        if misses >= 2:
            self.event("readback_parallel")
            visual, focused = await asyncio.gather(
                asyncio.to_thread(self._visual_readback, text),
                asyncio.to_thread(self._focused_readback, package, text),
                return_exceptions=True,
            )
            for result in (visual, focused):
                if isinstance(result, BaseException):
                    raise result
        else:
            visual = await asyncio.to_thread(self._visual_readback, text)
            focused = False
            if not visual:
                if await asyncio.to_thread(self.focus) != window:
                    raise RuntimeError("input focus changed")
                focused = await asyncio.to_thread(self._focused_readback, package, text)
        if await asyncio.to_thread(self.focus) != window or self.p.package != package:
            raise RuntimeError("input focus changed")
        self.slow_readbacks[package] = 0 if visual else min(2, misses + 1)
        if not visual or misses >= 2:
            self.event("focused_readback", matched=focused)
            # A negative focused readback must never be overridden by text
            # elsewhere on the screen when both checks ran.
            return focused
        return visual

    async def act(self, f, cmd):
        self.stale_before_dispatch = False
        self.dispatch_frame = None
        if self.scroll_only and cmd not in ("N", "P", "W"):
            raise RuntimeError("scroll-only mode")
        if cmd == "W":
            return True
        rows = await self.audit
        try:
            await self.check_action(f, rows, cmd)
        except MetricOverlap:
            self.event("protected_metric")
            return False
        w, h = self.size
        if cmd.startswith("T "):
            _, x, y = cmd.split()
            x, y = int(x), int(y)
            if not (0 < x < w and 0.047 * h < y < 0.945 * h):
                raise RuntimeError("bounds")
        if cmd.startswith("D "):
            _, x, y = cmd.split()
            path = drag_path(rows, int(x), int(y), self.size)
            if not path:
                self.event("wheel_unconfirmed")
                return False
            cx, sy, ey = path
            for py in range(min(sy, ey), max(sy, ey) + 1, 4):
                protect(rows, f"T {cx} {py}")
            if not await self.valid(f, f"T {cx} {sy}"):
                return False
            now = await asyncio.to_thread(self.fresh)
            from .tracks import compatible

            # Ignore distant activity (e.g. live traffic behind a picker).
            # Require pixel stability across the entire wheel, not just the start.
            box = (0, max(0, min(sy, ey) - h // 10), w, min(h, max(sy, ey) + h // 10))
            if not compatible(
                Frame(f.seq, f.stamp, f.image.crop(box), f.window),
                Frame(now.seq, now.stamp, now.image.crop(box), now.window),
            ) or changed(f, now, cmd):
                return False
            if not self.allow_dispatch():
                return False
            self.event("dispatch", op="D")
            sw, sh = self.p.display
            dx = round(cx * sw / w)
            await asyncio.to_thread(
                self.p.adb,
                "shell",
                "input",
                "swipe",
                str(dx),
                str(round(sy * sh / h)),
                str(dx),
                str(round(ey * sh / h)),
                "450",
            )
            return True
        if cmd.startswith("I "):
            state = await asyncio.to_thread(
                self.p.adb, "shell", "dumpsys", "input_method"
            )
            if b"mInputShown=true" not in state:
                return False
        if not await self.valid(f, cmd):
            return False
        if cmd not in ("N", "P"):
            self.stuck_pages = 0
        if not self.allow_dispatch():
            return False
        self.last_skeleton = None
        self.event("dispatch", op=cmd[0])
        if cmd.startswith("T "):
            self.v._control.sendall(
                b"".join(
                    struct.pack(
                        ">BBqiiHHHii",
                        2,
                        a,
                        -2,
                        x,
                        y,
                        w,
                        h,
                        65535 if a == 0 else 0,
                        0,
                        0,
                    )
                    for a in (0, 1)
                )
            )
        elif cmd == "B":
            if self.socket_back:
                self.v.back()
            else:
                await asyncio.to_thread(self.p.adb, "shell", "input", "keyevent", "4")
        elif cmd.startswith("I "):
            text = cmd[2:]
            ascii_query = bool(re.fullmatch(r"[A-Za-z0-9 -]+", text))
            if not ascii_query:
                await asyncio.to_thread(self.v.clipboard, text)
            if not await self.valid(f, cmd) or not self.allow_dispatch():
                return False
            direct = self.low_latency and not ascii_query
            if direct:
                self.v.edit_shortcut("select")
            else:
                await asyncio.to_thread(
                    self.p.adb, "shell", "input", "keycombination", "113", "29"
                )
            if await asyncio.to_thread(self.focus) != f.window:
                raise RuntimeError("input focus changed")
            if not self.allow_dispatch():
                return False
            if ascii_query:
                await asyncio.to_thread(
                    self.p.adb, "shell", "input", "text", text.replace(" ", "%s")
                )
            elif direct:
                self.v.edit_shortcut("paste")
            else:
                await asyncio.to_thread(
                    self.p.adb, "shell", "input", "keycombination", "113", "50"
                )
            if self.on_motion:
                self.on_motion()
            self.input_after = time.monotonic() if direct else None
            try:
                await asyncio.sleep(0.13 if direct else 0.25)
                verified = await self.verify_input(f.window, text)
            finally:
                self.input_after = None
            self.event("readback", matched=verified)
            if not verified:
                raise RuntimeError("search input unconfirmed, do not submit")
        elif cmd in ("N", "P"):
            if self.stuck_pages >= 2:
                raise RuntimeError("two pages without progress")
            if self.page_backend == "bounded":
                t = time.monotonic()
                paced = (
                    self.low_latency
                    and self.scroll_only
                    and os.getenv("PHONEDIVE_PACED_DRAG") == "1"
                )
                # Frames decoded before deceleration can still contain the old page.
                self.page_brake = float("inf") if paced else None

                def brake():
                    self.page_brake = time.monotonic()

                if self.motion_start:
                    self.motion_start()
                await asyncio.to_thread(
                    drag,
                    self.v._control,
                    self.size,
                    cmd,
                    0.24,
                    0.745,
                    0.68,
                    brisk=self.low_latency,
                    paced=paced,
                    brake=brake if paced else None,
                    slow_finish=self.voice_browse and self.low_latency and not paced,
                )
                self.event(
                    "page",
                    backend="bounded",
                    paced=paced,
                    moving_ms=round(1000 * (self.page_brake - t)) if paced else None,
                    drag_ms=round(1000 * (time.monotonic() - t)),
                )
                if self.on_motion:
                    self.on_motion()
                # A braked drag may have delivered its last frame before UP.
                # Still require a changed sequence, a quiet period and focus.
                if self.low_latency:
                    await self.settle(after=f.seq)
                else:
                    await self.settle()
            elif self.page_backend == "adb":
                sw, sh = self.p.display
                y0, y1 = (0.72, 0.49) if cmd == "N" else (0.49, 0.72)
                t = time.monotonic()
                await asyncio.to_thread(
                    self.p.adb,
                    "shell",
                    "input",
                    "swipe",
                    str(sw // 2),
                    str(round(sh * y0)),
                    str(sw // 2),
                    str(round(sh * y1)),
                    "530",
                )
                self.event(
                    "page", backend="adb", drag_ms=round(1000 * (time.monotonic() - t))
                )
                if self.on_motion:
                    self.on_motion()
                await self.settle()
            else:
                self.event(
                    "page",
                    backend="scrcpy",
                    **await asyncio.to_thread(page, self.v, cmd),
                )
            # For callers that immediately observe again, settle() has
            # already read focus. Check the next real sample against the
            # original window too, instead of issuing two more probes here.
            direct = self.observe_after_page and self.page_backend in ("bounded", "adb")
            self.paged = not direct
            if direct:
                self.expected_page_window = f.window
            else:
                self.window = await asyncio.to_thread(self.focus)
            if f.window != self.window:
                raise RuntimeError("unexpected navigation during scroll")
            current = self.latest()
            diff = delta(grid(f.image), grid(current.image))
            self.stuck_pages = self.stuck_pages + 1 if diff < 0.012 else 0
            self.event("motion", delta=round(diff, 4), stuck=self.stuck_pages)
            if self.stuck_pages:
                self.page_backend = "adb"
        else:
            raise ValueError("unsupported")
        return True

    async def settle(self, *, after=None):
        if self.paged:
            self.paged = False
            self.window = await asyncio.to_thread(self.focus)
            return
        last = self.latest()
        anchor = grid(last.image)
        start = quiet = time.monotonic()
        while time.monotonic() - start < 3.0:
            await asyncio.to_thread(self.v.wait, last.seq, 0.04)
            now = self.latest()
            if now.seq != last.seq and delta(grid(last.image), grid(now.image)) > 0.004:
                quiet = time.monotonic()
            last = now
            if time.monotonic() - start > 0.65 and local_motion(
                anchor, grid(now.image)
            ):
                self.window = await asyncio.to_thread(self.focus)
                self.event("localized_motion")
                return
            if time.monotonic() - quiet > 0.095 and (
                now.stamp >= start
                or (after is not None and now.seq > after and start - now.stamp < 0.2)
                or time.monotonic() - start > 0.28
            ):
                self.window = await asyncio.to_thread(self.focus)
                return
        raise RuntimeError("screen did not settle")


async def session(a, root, event):
    p = Phone(select(a.serial), a.package)
    headers = (
        {} if a.local else {"Authorization": "Bearer " + os.environ["OPENAI_API_KEY"]}
    )
    async with httpx.AsyncClient(
        headers=headers,
        timeout=22 if a.local else 30,
        trust_env=not a.local,
        http2=not a.local,
    ) as c:

        def plan(im, h, b):
            return stream(
                c,
                a.model,
                a.local,
                im,
                a.task,
                h,
                b,
                a.scroll_only,
                synthesize=a.synthesize,
                resume=a.resume,
                handoff=a.handoff,
                collect=a.collect,
            )

        async def review(h, answer, images):
            return await check_answer(
                c,
                a.model,
                a.task,
                h,
                answer,
                images,
                synthesize=a.synthesize,
                deliberate=a.deliberate,
            )

        def report(im, h):
            return stream(c, a.model, a.local, im, a.task, h, False, report=True)

        with p.lease():
            p.check()
            p.display = p.png().size
            with Video(p.serial, server(), size=1280, control=True) as v:
                driver = Android(p, v, a.ocr, event)
                driver.page_backend = a.page_backend
                driver.scroll_only = a.scroll_only
                driver.refresh_idle = a.refresh_idle
                driver.socket_back = a.socket_back
                driver.coalesce_fades = a.handoff
                with Recording(v, root / "capture.mp4") if a.record else nullcontext():
                    try:
                        return await run(
                            driver,
                            plan,
                            a.mode,
                            a.steps,
                            event,
                            report,
                            a.action_budget,
                            reviewer=review if a.review else None,
                            hedge_after=a.hedge_after,
                            resume=a.resume,
                            handoff=a.handoff,
                            collect=a.collect,
                        )
                    finally:
                        await driver.stop_precheck()
                        if driver.audit:
                            await asyncio.gather(driver.audit, return_exceptions=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", default=str(CACHE / "runs"))
    p.add_argument("--serial")
    p.add_argument("--package", required=True)
    p.add_argument(
        "--action-budget",
        type=int,
        help="switch to read-only evidence report after this many actions",
    )
    p.add_argument("--page-backend", choices=["adb", "scrcpy"], default="adb")
    p.add_argument("--steps", type=int, default=36)
    p.add_argument("--mode", choices=["base", "video", "duplex"], default="duplex")
    p.add_argument("task")
    p.add_argument("--model")
    p.add_argument("--ocr")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--cloud", action="store_true")
    g.add_argument("--local", action="store_true")
    p.add_argument("--apply", action="store_true")
    p.add_argument("--record", action="store_true")
    p.add_argument("--scroll-only", action="store_true")
    p.add_argument(
        "--refresh-idle",
        action="store_true",
        help="request a new scrcpy encoder frame on idle screens",
    )
    p.add_argument(
        "--review",
        action="store_true",
        help="check completion with a separate read-only cloud request",
    )
    p.add_argument(
        "--synthesize",
        action="store_true",
        help="combine evidence verification and writing in a read-only request",
    )
    p.add_argument(
        "--hedge-after",
        type=float,
        help="seconds to wait for first output before one extra cloud request",
    )
    p.add_argument(
        "--resume-list",
        dest="resume",
        action="store_true",
        help="allow model-requested navigation after verifying a return to the identical list",
    )
    p.add_argument(
        "--socket-back",
        action="store_true",
        help="send Back on the existing scrcpy control socket",
    )
    p.add_argument(
        "--handoff",
        action="store_true",
        help="review the model-designated final detail immediately on verified arrival",
    )
    p.add_argument(
        "--collect",
        action="store_true",
        help="allow explicit read-only sheet capture with checked return to the list",
    )
    p.add_argument(
        "--deliberate",
        action="store_true",
        help="use low reasoning only for the final evidence review",
    )
    a = p.parse_args()
    if a.deliberate and not a.synthesize:
        p.error("--deliberate requires --synthesize")
    if a.collect and not (a.handoff and a.resume):
        p.error("--collect requires --handoff and --resume-list")
    if a.handoff and not a.synthesize:
        p.error("--handoff requires --synthesize")
    if a.resume and not a.synthesize:
        p.error("--resume-list requires --synthesize")
    if a.hedge_after is not None and (
        not 0.5 <= a.hedge_after <= 15
        or a.mode != "duplex"
        or getattr(a, "local", False)
    ):
        p.error("hedging requires cloud duplex, 0.5 to 15 seconds")
    if a.synthesize and (not a.review or a.scroll_only or a.mode != "duplex"):
        p.error("--synthesize requires duplex --review without --scroll-only")
    if a.review and not a.cloud:
        p.error("--review requires cloud mode")
    if (
        not a.apply
        or (a.cloud and not os.getenv("OPENAI_API_KEY"))
        or (a.local and not a.model)
    ):
        p.error(
            "requires --apply and either --cloud with OPENAI_API_KEY or --local with --model"
        )
    if a.steps < 1 or (
        a.action_budget is not None and not 0 <= a.action_budget < a.steps
    ):
        p.error("require 0 <= action budget < steps")
    a.model = a.model or "gpt-6.1-terra"
    os.umask(0o077)
    CACHE.mkdir(exist_ok=True, parents=True)
    if not a.ocr:
        a.ocr = vision_tool()
    root = Path(a.out) / str(time.time_ns())
    root.mkdir(parents=True, mode=0o700)
    print(root, flush=True)
    start = time.monotonic()

    def event(name, **kw):
        row = dict(t=round(time.monotonic() - start, 4), event=name, **kw)
        with (root / "trace.jsonl").open("a") as f:
            print(json.dumps(row), file=f)

    event("start", mode=a.mode)
    try:
        result = asyncio.run(session(a, root, event))
        (root / "answer.txt").write_text(result)
        print(result)
        if result.startswith("REPORT "):
            raise SystemExit(3)
        if result.startswith("X "):
            raise SystemExit(2)
    finally:
        event("end")


if __name__ == "__main__":
    main()
