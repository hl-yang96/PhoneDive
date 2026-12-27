"""Observe the current Android window and execute a single visual proposal."""

import asyncio
import os
import re
import threading
import time
from dataclasses import dataclass, replace

from .agent import PRIVATE_FORM, MetricOverlap, protect, shield_suggestions
from .app_inventory import inventory
from .duplex import Frame
from .motion_guard import skip_control
from .native_touch import Touch, on_target, point
from .speech_run import image_block, navigation_anchors, private_label
from .vision import inspect_screen, vision_tool
from .target_match import match_target, target_moving
from .action_trace import from_environment


class Handoff(Exception):
    """Human verification or a private form is in the foreground."""


@dataclass
class Observation:
    frame: Frame
    rows: list
    label: str
    anchors: tuple
    image: dict | None
    private: bool = False
    wide_rows: tuple = ()
    pixels: tuple | None = None

    def normalized(self):
        # Do not mutate the cached frame: another session may use image pixels.
        if self.pixels is None:
            return self
        anchors = tuple((name, *grid_point(self.pixels, (x, y))) for name, x, y in self.anchors)
        return replace(self, anchors=anchors, pixels=None)


def grid_point(size, pos):
    return tuple(round(v * 1000 / max(1, n - 1)) for v, n in zip(pos, size))


def model_size(size, edge):
    scale = min(1, edge / max(size))
    return tuple(max(2, round(n * scale)) for n in size)


def model_point(size, x, y, pixels):
    if pixels is None:
        return point(size, x, y)
    if not (0 <= x < pixels[0] and 0 <= y < pixels[1]):
        raise ValueError("outside model image")
    return tuple(round(v * (n - 1) / (m - 1)) for v, n, m in zip((x, y), size, pixels))


def wide_rows(image, rows):
    """Screen-local references. No classification, hit-test or additional OCR."""
    if "phonedive_hidden" in image.info or "phonedive_extract" in image.info:
        return ()
    result = []
    w, h = image.size
    for row in rows:
        word = row["text"].strip()
        if not word or private_label(word) or not row.get("bounds"):
            continue
        x, y, r, b = row["bounds"]
        if 0 <= x < r <= w and r - x >= w / 4 and 0.047 * h < y < b < 0.15 * h:
            result.append(
                (
                    len(result) + 1,
                    word[:18],
                    round(500 * (x + r) / w),
                    round(500 * (y + b) / h),
                )
            )
            if len(result) == 4:
                break
    return tuple(result)


def permission_prompt(rows):
    # OEM dialogs may be drawn over the requesting app's own window.
    labels = ["".join(row["text"].split()) for row in rows]
    return any(
        re.search(
            r"不再询问|仅本次允许|仅在使用.*期间允许|始终允许|允许.*发送通知[?？]", s
        )
        for s in labels
    ) or ("拒绝" in labels and "允许" in labels)


def focused_search(ime, window):
    """Return only an active search editor identity, never the editor's contents."""
    if not window or "/" not in window:
        return None
    package = window.split()[-1].partition("/")[0].encode()
    # Android reports historical editors as well. Only inspect the current
    # client block, and bind it to both the focused view and its connection.
    blocks = re.split(rb"(?m)^  mActive=", ime)
    if len(blocks) != 2 or not blocks[1].startswith(b"true "):
        return None
    client = blocks[1]
    served = re.search(rb"(?m)^  mServedView=([^\s{]+\{[\da-fA-F]+) ", client)
    nxt = re.search(rb"(?m)^  mNextServedView=([^\s{]+\{[\da-fA-F]+) ", client)
    editor = re.search(rb"(?m)^  mCurrentEditorInfo:\s*\n((?:    [^\n]*\n)+)", client)
    connection = re.search(rb"(?m)^  mServedInputConnection=(.+)$", client)
    if (
        not served
        or not nxt
        or served[1] != nxt[1]
        or not editor
        or not connection
        or b"mServedConnecting=false" not in client
        or b"mDeactivateRequested=false" not in connection[1]
        or b"mServedView=" + served[1] + b" " not in connection[1]
    ):
        return None
    owner = re.search(rb"\bpackageName=(\S+)", editor[1])
    flags = re.search(
        rb"\binputType=(0x[\da-fA-F]+) imeOptions=(0x[\da-fA-F]+)", editor[1]
    )
    if not owner or owner[1] != package or not flags:
        return None
    # TYPE_CLASS_TEXT, normal variation, IME_ACTION_SEARCH.
    if int(flags[1], 16) & 0xFFF != 1 or int(flags[2], 16) & 0xFF != 3:
        return None
    return package, served[1]


def screen_delta(a, b):
    from PIL import ImageChops

    if a.size != b.size:
        return 1.0
    counts = ImageChops.difference(a, b).histogram()
    return sum(counts[24:]) / (a.width * a.height)


def thumbnail(im):
    return im.resize((72, 160)).convert("L").crop((0, 8, 72, 154))


def broad_motion(before, after):
    """A moving sheet changes many rows, unlike a local carousel or clock."""
    import numpy as np

    if before.size != after.size:
        return True
    a = np.asarray(thumbnail(before), dtype=np.int16)
    b = np.asarray(thumbnail(after), dtype=np.int16)
    changed = np.abs(a - b) >= 24
    return bool(
        changed.mean() >= 0.06 and (changed.mean(axis=1) > 0.03).mean() >= 1 / 3
    )


def sparse_loading(image):
    """Bounded scheduling hint only. Dense content and real controls win."""
    from .readiness import lower_sheet_skeleton, placeholders, transient_body
    from .runtime import grid

    reduced = grid(image)
    # Some transitions paint a solid white surface before even a skeleton
    # exists. Exclude system bars but keep the app header and editor.
    if reduced.crop((0, 14, 144, 271)).getextrema()[0] >= 240:
        return True
    if transient_body(reduced):
        return True
    if lower_sheet_skeleton(image, reduced=reduced):
        return True
    sample = reduced.crop((0, 24, 144, 264))
    # A populated header may sit above a skeleton. Require a light
    # body with no glyphs and a positive bar-pattern match.
    if (
        sum(sample.histogram()[:164]) > sample.width * sample.height * 0.0025
        and reduced.crop((5, 89, 139, 251)).getextrema()[0] < 185
    ):
        return False
    return placeholders(image, reduced=reduced)


def private_screen():
    """A synthetic placeholder contains no pixels, text or coordinates from the form."""
    from PIL import Image

    im = Image.new("RGB", (96, 152), "#202634")
    from PIL import ImageDraw

    draw = ImageDraw.Draw(im)
    draw.text((10, 60), "PRIVATE FORM", fill="white")
    draw.text((10, 82), "B / H / R / A", fill="white")
    return image_block(Frame(0, 0, im, ""), [])


def parse_loading_budget(raw, default=0.90):
    """Parse bounded post-action loading wait budget in seconds [0.5, 3.0]."""
    if not raw or not isinstance(raw, str):
        return default
    raw = raw.strip()
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]{1,3})?", raw):
        return default
    val = float(raw)
    return val if 0.5 <= val <= 3.0 else default


def row_change_stats(before, after, thr=24):
    """Return (global_changed_fraction, changed_rows_fraction) on 72x146 luma thumbnail."""
    import numpy as np

    if before.size != after.size:
        return 1.0, 1.0
    a = np.asarray(thumbnail(before), dtype=np.int16)
    b = np.asarray(thumbnail(after), dtype=np.int16)
    chg = np.abs(a - b) >= thr
    return float(chg.mean()), float((chg.mean(axis=1) > 0.05).mean())


def stale_observation_reason(src_frame, cur_frame, *, src_loading=False, cur_loading=None):
    """Conservative D3 in-flight abort detector shared across desktop and Android.

    Returns (reason, g_chg, rows_frac) where reason is None or one of:
      - 'window': foreground Activity/window changed (0% FP on r2+r3)
      - 'loading': transitioned into blank/skeleton loading (0% FP on r2+r3)
      - 'scene_jump': >=30% pixels and >=55% rows jumped (1.1% FP on T/D/L/S)
    """
    if cur_frame is None or src_frame is None:
        return None, 0.0, 0.0
    if (
        src_frame.window
        and cur_frame.window
        and cur_frame.window != src_frame.window
    ):
        return "window", 0.0, 0.0
    if cur_frame.seq <= src_frame.seq:
        return None, 0.0, 0.0
    if cur_loading is None:
        cur_loading = sparse_loading(cur_frame.image)
    if not src_loading and cur_loading:
        return "loading", 0.0, 0.0
    g_chg, rows_frac = row_change_stats(src_frame.image, cur_frame.image)
    if g_chg >= 0.30 and rows_frac >= 0.55:
        return "scene_jump", round(g_chg, 4), round(rows_frac, 4)
    return None, round(g_chg, 4), round(rows_frac, 4)


def _peek_frame(video):
    """Read-only frame access without full RGB buffer copy when supported."""
    if video is None:
        return None
    peek = getattr(type(video), "peek", None)
    return peek(video) if callable(peek) else video.latest()


def parse_focus_window(raw):
    """Extract active foreground window identifier from dumpsys window output.

    Supports Xiaomi HyperOS / Android 15 where mCurrentFocus can transiently
    or persistently print 'null' while mFocusedApp names the active Activity.
    """
    windows = re.findall(rb"mCurrentFocus=Window\{([^}]+)", raw)
    if len(windows) == 1:
        return windows[0].decode(errors="replace")
    if len(windows) > 1:
        return ""
    if b"mCurrentFocus=null" in raw and b"isKeyguardShowing=true" not in raw:
        apps = re.findall(
            rb"mFocusedApp=ActivityRecord\{([\da-fA-F]+)\s+(u\d+\s+\S+/\S+)",
            raw,
        )
        if len(apps) == 1:
            return f"{apps[0][0].decode()} {apps[0][1].decode(errors='replace')}"
    return ""


class Android:
    def __init__(self, phone, video, *, edge=None, loading_budget=None, touch=None, text_audit=True):
        self.edge = edge
        self.text_audit = text_audit
        self.trace = from_environment()
        self.trace_context = {}
        if loading_budget is None:
            loading_budget = parse_loading_budget(
                os.getenv("PHONEDIVE_LOADING_BUDGET_S")
            )
        self.loading_budget = float(loading_budget)
        self.p = phone
        self.v = video
        self.touch = touch if touch is not None else Touch(video)
        self.names = {}
        self.apps = ""
        self.tool = None
        self.human_until = 0
        self.audit = None
        self.tap_region = None
        self.loading_until = 0
        self.closed = False

    def close(self):
        self.closed = True
        self.touch.interrupt()
        if self.trace:
            self.trace.close()

    async def effect(self, fresh, operation, *args, started=None):
        """Revoke queued mutations before the worker enters the transport.

        Once entered, an ADB process or a socket write may already reach the
        device. Do not hold a lock across that I/O or delay manual takeover.
        """
        token = self.touch.generation
        cancelled = threading.Event()
        loop = asyncio.get_running_loop()
        task = asyncio.current_task()

        def execute():
            if (
                cancelled.is_set()
                or task.cancelled()
                or getattr(task, "cancelling", lambda: 0)()
                or self.closed
                or token != self.touch.generation
                or self.touch.human
                or time.monotonic() < self.human_until
                or not fresh()
            ):
                return False
            if started is not None:
                loop.call_soon_threadsafe(started)
            operation(*args)
            return True

        try:
            return await asyncio.to_thread(execute)
        except asyncio.CancelledError:
            cancelled.set()
            raise

    def load(self):
        # Pure-vision mode skips OCR initialization completely across all platforms.
        self.tool = vision_tool() if self.text_audit else self.read_rows
        self.names = inventory(self.p)
        self.apps = "、".join(sorted(self.names.values()))

    def resolve(self, package):
        raw = self.p.adb("shell", "cmd", "package", "resolve-activity", "--brief", package)
        return raw.decode().strip().split("\n")[-1]

    def launch(self, component):
        return self.p.adb("shell", "am", "start", "-a", "android.intent.action.MAIN",
                          "-c", "android.intent.category.LAUNCHER", "-f", "0x10200000", "-n", component)

    def input_state(self, window):
        ime = self.p.adb("shell", "dumpsys", "input_method")
        hidden = b"mInputShown=true" not in ime
        return hidden, focused_search(ime, window) if hidden else None

    def window(self):
        raw = (
            self.p._focus_pipe.read()
            if self.p._focus_pipe
            else self.p.adb("shell", "dumpsys", "window", "displays")
        )
        return parse_focus_window(raw)

    async def capture(self):
        win = await asyncio.to_thread(self.window)
        if not win:
            return None
        frame = self.v.latest()
        if not frame:
            return None
        return Frame(*frame, win)

    def read_rows(self, frame):
        return inspect_screen(frame.image, self.tool) if self.text_audit else []

    def inspect(self, frame):
        rows = self.read_rows(frame)
        if permission_prompt(rows):
            raise Handoff("手机正在询问权限，请你选择。处理后可直接继续说话。")
        if rows:
            try:
                # Preserve verification checks even when the same page contains
                # a private field. No field values or pixels leave this process.
                private = any(
                    PRIVATE_FORM.search("".join(r["text"].split())) for r in rows
                )
                if private:
                    if any(
                        re.search(
                            r"拖动滑块|安全验证|访问受限|操作频繁|请完成验证|登录/注册|验证码|captcha|verifyyouridentity",
                            "".join(r["text"].split()),
                            re.IGNORECASE,
                        )
                        for r in rows
                    ):
                        raise Handoff("请在手机上完成验证后继续。")
                    return None
                protect(rows, "F")
            except RuntimeError as exc:
                raise Handoff("请先在手机上处理验证或敏感页面，随后继续说话。") from exc
        shield_suggestions(frame.image, rows)
        return rows

    def advanced(self, frame, threshold=0.03):
        if self.v is None:
            return False
        latest = _peek_frame(self.v)
        if not latest or latest[0] <= frame.seq or latest[1] <= frame.stamp:
            return False
        return (
            latest[2].size != frame.image.size
            or screen_delta(thumbnail(frame.image), thumbnail(latest[2])) >= threshold
        )

    async def observe(self):
        if (
            self.closed
            or self.touch.human
            or time.monotonic() < self.human_until
            or not self.tool
        ):
            return
        f = await self.capture()
        if not f:
            return
        deadline, self.loading_until = self.loading_until, 0
        return await self.prepare(f, refresh=True, deadline=deadline)

    async def review_observation(self):
        """Read the live stream again after actor inference, before final review."""
        return await self.observe()

    def moving_sheet(self, frame):
        latest = _peek_frame(self.v)
        return bool(
            latest
            and latest[0] > frame.seq
            and latest[1] > frame.stamp
            and broad_motion(frame.image, latest[2])
        )

    async def prepare(self, f, *, refresh, deadline=0, final=False):
        # A second capture after Vision can itself be a loading frame.
        # Reuse the original dispatch deadline, including on that path.
        while deadline > time.monotonic() and sparse_loading(f.image):
            # A transition may pass through multiple blank/loading layouts.
            # Share one deadline across them. Re-acquire focus after each.
            while time.monotonic() < deadline:
                if self.touch.human or time.monotonic() < self.human_until:
                    return
                if self.advanced(f):
                    break
                await asyncio.sleep(0.04)
            newer = await self.capture()
            if not newer or self.touch.human or time.monotonic() < self.human_until:
                return
            if newer.seq <= f.seq:
                f = newer
                break
            f = newer
        package = f.window.split()[-1].split("/")[0]
        if package in {
            "com.android.systemui",
            "com.google.android.permissioncontroller",
            "com.android.permissioncontroller",
            "com.miui.securitycenter",
        }:
            if self.trace:
                self.trace.record("observation_handoff", frames={"source":f},reason="system_prompt")
            raise Handoff("请在手机上解锁或处理系统提示，然后继续。")
        if (
            self.audit
            and self.audit.frame.window == f.window
            and self.audit.frame.seq == f.seq
        ):
            return self.audit
        rows = await asyncio.to_thread(self.inspect, f) if self.text_audit else []
        if rows is None:
            return Observation(
                f,
                [],
                self.names.get(package, package),
                (),
                private_screen(),
                True,
                pixels=model_size(f.image.size, self.edge) if self.edge else f.image.size,
            )
        # A replacement can still be mid-transition when its audit finishes.
        # Only re-sample a second time within the original post-action
        # deadline. Never loop on a video or bypass the new audit.
        refresh_threshold = 0.05 if self.loading_budget > 0.90 else 0.12
        if (refresh and self.advanced(f, refresh_threshold)) or (
            not refresh
            and not final
            and time.monotonic() < deadline
            and self.moving_sheet(f)
        ):
            if self.touch.human or time.monotonic() < self.human_until:
                return
            fresh = await self.capture()
            if not fresh:
                return
            return await self.prepare(
                fresh, refresh=False, deadline=deadline, final=not refresh
            )
        anchors = navigation_anchors(f.image, rows)
        # Reduce bytes only on the cloud copy. Keep phone pixels and local checks intact.
        quality = 55 if os.environ.get("PHONEDIVE_LIGHT_JPEG") == "1" else 89
        pixels = model_size(f.image.size, self.edge) if self.edge else f.image.size
        if pixels:
            anchors = tuple((word, *point(pixels, x, y)) for word, x, y in anchors)
        pic = await asyncio.to_thread(
            image_block, f, rows, quality=quality, size=pixels
        )
        self.audit = Observation(
            f,
            rows,
            self.names.get(package, package),
            anchors,
            pic,
            wide_rows=wide_rows(f.image, rows),
            pixels=pixels,
        )
        return self.audit

    def mouse(self, cmd):
        self.human_until = time.monotonic() + 0.35
        if cmd["kind"] == "key":
            self.touch.interrupt()
            self.touch.key(cmd["code"])
            return
        size = self.v.latest()[2].size
        if list(size) != cmd["size"]:
            self.touch.interrupt()
            return
        self.touch.mouse(cmd["phase"], size, point(size, cmd["x"], cmd["y"]))

    async def settle_after_abort(self, initial_frame, budget=0.35):
        """Briefly wait for a freshly jumped/loading frame to settle before re-sending.

        Hard-capped at `budget` seconds so an animated screen never stalls the loop.
        """
        started = time.monotonic()
        deadline = started + budget
        prev = initial_frame.image if initial_frame is not None else None
        prev_seq = initial_frame.seq if initial_frame is not None else -1
        quiet_streak = 0
        frames_seen = 0
        while time.monotonic() < deadline:
            if self.closed or self.touch.human or time.monotonic() < self.human_until:
                break
            await asyncio.sleep(0.04)
            latest = _peek_frame(self.v)
            if not latest or latest[0] <= prev_seq:
                continue
            frames_seen += 1
            cur_seq, _, cur_im = latest
            if prev is not None:
                g_chg, _ = row_change_stats(prev, cur_im)
                loading = sparse_loading(cur_im)
                if not loading and g_chg < 0.05:
                    quiet_streak += 1
                    if quiet_streak >= 2:
                        break
                else:
                    quiet_streak = 0
            prev = cur_im
            prev_seq = cur_seq
        return round((time.monotonic() - started) * 1000, 1), frames_seen

    async def refreshed(self, shot, dispatched):
        """Sample on the display clock. Speech arriving in between stays queued."""
        self.loading_until = dispatched + self.loading_budget
        old = thumbnail(shot.frame.image)
        prev = old
        box, self.tap_region = self.tap_region, None
        local = shot.frame.image.crop(box).convert("L") if box else None
        previous_crop = local
        # After a changed frame the decoder may go quiet immediately.
        # Schedule the next check from its timestamp, not a second full poll.
        interval = 0.04
        seen_after = set()
        # Continuous video may repeat the same decoded frame across polls.
        # Require a real stable pair after motion, not two reads of one frame.
        continuous = shot.frame.image.info.get("capture_metrics", {}).get("source") == "media_projection"
        still_since = None
        reason = "timeout"
        while True:
            now = time.monotonic()
            if now >= dispatched + 0.48 or self.touch.human:
                if self.touch.human:
                    reason = "human"
                break
            await asyncio.sleep(min(interval, dispatched + 0.48 - now))
            interval = 0.04
            frame = _peek_frame(self.v)
            if not frame:
                continue
            current = thumbnail(frame[2])
            now = time.monotonic()
            elapsed = now - dispatched
            movement = screen_delta(prev, current)
            global_delta = screen_delta(old, current)
            if frame[0] > shot.frame.seq and frame[1] > dispatched:
                if continuous and frame[0] in seen_after:
                    continue
                seen_after.add(frame[0])
            elif continuous:
                continue
            if continuous:
                crop = frame[2].crop(box).convert("L") if box else None
                near_motion = crop is not None and screen_delta(previous_crop, crop) >= 0.015
                previous_crop = crop
                if movement >= 0.018 or near_motion or still_since is None:
                    still_since = frame[1]
                    prev = current
                    continue
                prev = current
                if frame[1] - still_since < 0.045 or elapsed < 0.15:
                    continue
                if global_delta >= 0.03:
                    reason = "stream_settled"
                    break
                if crop is not None and screen_delta(local, crop) >= 0.03:
                    reason = "region_settled"
                    break
                continue
            if global_delta >= 0.03:
                if elapsed >= 0.12 and movement < 0.03:
                    reason = "global_settled"
                    break
                if frame[0] > shot.frame.seq and dispatched < frame[1] <= now:
                    # Do not mistake a short poll in the middle of an animation
                    # for a settled page. A new frame restarts the quiet period.
                    quiet_at = max(dispatched + 0.12, frame[1] + 0.06)
                    if quiet_at <= now:
                        reason = "global_quiet"
                        break
                    if quiet_at < min(now + 0.05, dispatched + 0.48):
                        await asyncio.sleep(quiet_at - now)
                        latest = _peek_frame(self.v)
                        if latest and latest[0] == frame[0]:
                            reason = "global_quiet_wait"
                            break
                        interval = max(0, now + 0.04 - time.monotonic())
            local_changed = False
            if (
                local is not None
                and frame[0] > shot.frame.seq
                and frame[1] > dispatched
                and frame[2].size == shot.frame.image.size
            ):
                crop = frame[2].crop(box).convert("L")
                delta_local = screen_delta(local, crop)
                # Toggles can occupy <1% of the display. Wait for a stable local
                # change, never use remote animation as evidence of that tap.
                if (
                    elapsed >= 0.18
                    and movement < 0.01
                    and delta_local >= 0.03
                    and screen_delta(previous_crop, crop) < 0.01
                ):
                    reason = "local_settled"
                    break
                previous_crop = crop
            prev = current
        if self.trace:
            self.trace.record(
                "refreshed",
                **self.trace_context,
                reason=reason,
                elapsed_ms=round((time.monotonic() - dispatched) * 1000, 2),
                frames_after=len(seen_after),
            )

    def check_touch(self, rows, pos):
        if not self.text_audit:
            return None
        try:
            protect(rows, f"T {pos[0]} {pos[1]}")
        except MetricOverlap:
            self.last_rejection = "metric"
            return "未点击，落点靠近统计数字，请看新图，另选远离数字和操作按钮的目标。"
        except RuntimeError:
            self.last_rejection = "protected"
            return "需要接管 · 请确认并亲自操作该控件，之后继续说话。"
        return None

    def record_proposal(self, shot, raw, request, **fields):
        self.trace_context = dict(request=request, **fields)
        if self.trace:
            self.trace.record("proposal", raw=raw, frames={"source": shot.frame},
                              model_image=shot.image, **self.trace_context)

    async def act(self, shot, line, fresh, sent):
        started = time.monotonic()
        dispatched = {}
        def receipt(label, **fields):
            dispatched.update(label=label, **fields)
            sent(label, **fields)
        try:
            result = await self._act(shot, line, fresh, receipt)
            if not result.startswith("已派发") and not self.last_rejection:
                self.last_rejection = "dispatch_cancelled" if result == "用户已接手" else "protocol_or_unavailable_target"
            return result
        except BaseException as exc:
            self.last_rejection = "exception_"+type(exc).__name__
            raise
        finally:
            if self.trace:
                self.trace.record("action_receipt", **self.trace_context, raw=line,
                    elapsed_ms=round((time.monotonic()-started)*1000,3),
                    applied=bool(dispatched) and locals().get("result", "").startswith("已派发"),
                    result=locals().get("result", "exception_or_cancelled"),
                    rejection=self.last_rejection, detail=self.last_rejection_detail,
                    dispatch=dispatched)

    async def _act(self, shot, line, fresh, sent):
        self.last_rejection = None
        self.last_rejection_detail = None
        self.tap_region = None
        permitted = fresh
        generation = self.touch.generation

        def fresh():
            return (
                not self.closed
                and generation == self.touch.generation
                and not self.touch.human
                and permitted()
            )

        if self.closed:
            self.last_rejection = "closed"
            return "连接已关闭，未执行。"
        old = shot.frame
        size = old.image.size
        # A misbehaving model can append several commands after a terminator.
        # Execute only the first; never describe the discarded commands as sent.
        first, separator, extra = line.partition(";")
        if separator and first.split(" ",1)[0] in {"T","D","L","S","N","P","B","H","R","K","A"}:
            if extra.strip() and self.trace:
                self.trace.record("protocol_parse", **self.trace_context,
                                  executed=first, discarded_suffix=extra, reason="first_action_only")
            line=first.strip()
        if not line or "\n" in line:
            return "格式错误，请只给一个动作"
        op, _, rest = line.partition(" ")
        pixels = getattr(shot, "pixels", None)
        if op == "J":
            if (
                shot.private
                or not re.fullmatch(r"[1-4]", rest)
                or int(rest) > len(shot.wide_rows)
            ):
                self.last_rejection = "row_reference"
                return "当前画面无此编号，请看最新屏幕"
            idx, _, x, y = shot.wide_rows[int(rest) - 1]
            # Only the model selects the row. All regular checks apply to taps.
            pixels = None  # local row references always use the 1000-grid
            op, rest = "T", f"{x} {y} 顶部区域{idx}"
        if shot.private and op not in ("B", "H", "R", "A"):
            return "当前页面含私人表单，仅可离开页面或询问用户"
        pos = end = None
        label = {
            "B": "返回",
            "H": "回到桌面",
            "R": "最近任务",
            "N": "向下浏览",
            "P": "向上浏览",
            "S": "滑动",
            "I": "输入文字",
            "K": "跳过广告",
        }.get(op)
        stale = "画面或操作目标已变化，未执行，请看新图。"
        if op in ("T", "D", "L", "S"):
            parts = rest.split()
            try:
                pos = model_point(size, int(parts[0]), int(parts[1]), pixels)
                if op == "S":
                    end = model_point(size, int(parts[2]), int(parts[3]), pixels)
                    if hasattr(self.touch, "page_bounds"):
                        bottom, top = self.touch.page_bounds
                        dy = end[1] - pos[1]
                        dx = end[0] - pos[0]
                        limit = round((size[1] - 1) * (bottom - top) / 1000)
                        if abs(dy) > max(limit, abs(dx)):
                            scale = limit / abs(dy)
                            end = pos[0] + round(dx * scale), pos[1] + round(dy * scale)
                else:
                    label = (
                        {"T": "点击", "L": "长按", "D": "双击"}[op]
                        + " "
                        + " ".join(parts[2:])[:36]
                    )
            except (IndexError, ValueError):
                return "坐标无效，请重新定位"
        elif op == "K":
            skip = skip_control(old, shot.rows)
            if not skip:
                return "未找到明确的跳过按钮，重新观察"
            (l, t, r, b), _ = skip
            pos = ((l + r) // 2, (t + b) // 2)
        elif op == "A":
            query = rest.strip()
            packages = [pkg for pkg, name in self.names.items() if name == query]
            if not packages and len(query) >= 2:
                # Allow unambiguous partial app names (e.g. "携程" -> "携程旅行").
                packages = [pkg for pkg, name in self.names.items() if query in name]
            if len(packages) != 1:
                self.last_rejection = "unknown_app"
                return "启动名称不可用，请查看桌面或用列表原名"
            package = packages[0]
            resolved_name = self.names[package]
            component = await asyncio.to_thread(self.resolve, package)
            if not re.fullmatch(re.escape(package) + r"/[.a-zA-Z0-9_$]+", component):
                self.last_rejection = "resolve_failed"
                return "系统找不到入口，请从桌面操作"
            label = "打开 " + resolved_name
        elif op == "I":
            if not rest or not re.fullmatch(r"[^\r\n\x00]{1,256}", rest):
                return "输入无效"
            hidden, editor = await asyncio.to_thread(self.input_state, old.window)
            if hidden and not editor:
                self.last_rejection = "no_editor"
                return "未确认搜索框焦点，请先点搜索框"
        elif op in ("N", "P"):
            # A transport may have different release physics; resolve its page
            # bounds before target checks, diagnostics and the on-screen indicator.
            bottom, top = getattr(self.touch, "page_bounds", (747, 264))
            pos, end = point(size, 500, bottom), point(size, 500, top)
            if op == "P":
                pos, end = end, pos
        elif op not in ("H", "B", "R"):
            return "不支持的动作，请按协议给出一个动作"
        if permission_prompt(shot.rows) or re.search(
            r"不再询问|拒绝授权|拒绝权限|允许通知", rest
        ):
            raise Handoff("权限由你选择，处理后请继续。")
        if op in ("T", "D", "L", "K") and (reason := self.check_touch(shot.rows, pos)):
            return reason
        current = await self.capture()

        def reject(reason):
            self.last_rejection = reason
            if self.trace:
                self.trace.record("preflight_reject", **self.trace_context, reason=reason,
                                  detail=self.last_rejection_detail, frames={"source":old,"decision":current})
            return stale

        if not current:
            return reject("no_focus")
        if not fresh() or self.touch.human:
            return reject("takeover")
        if old.window != current.window:
            return reject("window")
        if current.seq < old.seq or current.stamp < old.stamp:
            return reject("sequence")
        # The same pixel policy is used on desktop and Android. Whole-screen
        # change percentages and OCR anchor fallbacks no longer veto gestures.
        if pos is not None:
            deadline = time.monotonic() + .75
            requested = pos
            validated_latest = False
            cached_match = None
            cached_seq = None
            nudged_overlay = False
            while True:
                previous = None
                recent = getattr(self.v, "recent", lambda: [])()
                for entry in reversed(recent if isinstance(recent, (list,tuple)) else []):
                    if entry[0] < current.seq and 0 < current.stamp-entry[1] < .45:
                        previous = Frame(entry[0],entry[1],entry[2],entry[2].info.get("native_window",""))
                        break
                masks = tuple(old.image.info.get("phonedive_overlays", ())) + tuple(current.image.info.get("phonedive_overlays", ()))
                loading = sparse_loading(current.image)
                moving = previous is not None and target_moving(previous.image, current.image, requested)
                # Fast-path loading/motion frames before running expensive FFT matching.
                # Re-run target_moving on relocated point only when the target is settled.
                waiting = moving or loading
                if waiting and time.monotonic() < deadline:
                    if self.trace:
                        self.trace.record("preflight", **self.trace_context,
                            frames={"source": old, "decision": current, "previous": previous},
                            requested=requested, match=dict(state="wait", reason="loading_or_moving", elapsed_ms=0.0),
                            waiting=True, moving=moving, loading=loading, masks=masks,
                            frame_age_ms=round((time.monotonic()-current.stamp)*1000,3))
                    seq = current.seq
                    while time.monotonic() < deadline:
                        if not fresh(): return reject("takeover")
                        await asyncio.sleep(.016)
                        newer = await self.capture()
                        if newer is None: return reject("no_focus")
                        if newer.window != old.window: return reject("window")
                        if newer.seq > seq:
                            current = newer
                            break
                    else:
                        self.last_rejection_detail = "transition_not_settled"
                        return reject("visual")
                    continue
                if cached_seq == current.seq and cached_match is not None:
                    match = cached_match
                else:
                    match = await asyncio.to_thread(match_target, old.image, current.image, requested, masks=masks)
                    cached_match, cached_seq = match, current.seq
                if previous is not None and match.point and match.point != requested:
                    moving = target_moving(previous.image, current.image, match.point)
                waiting = moving or loading
                if self.trace:
                    self.trace.record("preflight", **self.trace_context,
                        frames={"source": old, "decision": current, "previous": previous},
                        requested=requested, match=match.dict(), waiting=waiting,
                        moving=moving, loading=loading, masks=masks,
                        frame_age_ms=round((time.monotonic()-current.stamp)*1000,3))
                if waiting and time.monotonic() < deadline:
                    seq = current.seq
                    while time.monotonic() < deadline:
                        if not fresh(): return reject("takeover")
                        await asyncio.sleep(.016)
                        newer = await self.capture()
                        if newer is None: return reject("no_focus")
                        if newer.window != old.window: return reject("window")
                        if newer.seq > seq:
                            current = newer
                            break
                    else:
                        self.last_rejection_detail = "transition_not_settled"
                        return reject("visual")
                    continue
                if waiting or match.state == "refresh":
                    if (
                        not waiting
                        and match.reason == "own_overlay_at_target"
                        and not nudged_overlay
                        and time.monotonic() < deadline
                    ):
                        nudge = getattr(self.touch, "nudge_overlay", None)
                        if nudge is not None and nudge(size, requested):
                            nudged_overlay = True
                            seq = current.seq
                            while time.monotonic() < deadline:
                                if not fresh():
                                    return reject("takeover")
                                await asyncio.sleep(0.03)
                                newer = await self.capture()
                                if newer is None:
                                    return reject("no_focus")
                                if newer.window != old.window:
                                    return reject("window")
                                if newer.seq > seq:
                                    current = newer
                                    cached_match = cached_seq = None
                                    break
                            else:
                                self.last_rejection_detail = match.reason
                                return reject("visual")
                            continue
                    self.last_rejection_detail = "transition_not_settled" if waiting else match.reason
                    return reject("visual")
                if not validated_latest:
                    validated_latest = True
                    latest = await self.capture()
                    if latest is None: return reject("no_focus")
                    if latest.window != old.window: return reject("window")
                    if latest.seq > current.seq:
                        current=latest
                        continue
                pos = match.point
                if end is not None:
                    end=(end[0]+pos[0]-requested[0],end[1]+pos[1]-requested[1])
                    if not (0 <= end[0] < size[0] and 0 <= end[1] < size[1]):
                        return reject("relocated_swipe_bounds")
                if self.text_audit and pos != requested:
                    rows = await asyncio.to_thread(self.inspect,current)
                    if rows is None: return reject("form")
                    if reason := self.check_touch(rows,pos): return reason
                break
        elif self.text_audit and not on_target(old,current):
            # Preserve the desktop verification/permission audit. Android's
            # pixel transport never enters OCR or a tree-read fallback.
            await asyncio.to_thread(self.inspect,current)
            if (await asyncio.to_thread(self.window)) != current.window:
                return reject("window")
        if pos is None and self.trace:
            self.trace.record("preflight", **self.trace_context, frames={"source":old,"decision":current},
                              match=dict(state="same",reason="non_coordinate_action"))
        if not fresh() or self.touch.human:
            return reject("takeover")
        if op == "A":
            # package came from the on-device launcher inventory, never model text.
            def started():
                # The transport was entered, but its event-loop notification
                # may arrive after close or a manually released gesture.
                sent(label, **({} if fresh() else {"superseded": True}))

            applied = await self.effect(
                fresh,
                self.launch,
                component,
                started=started,
            )
            if not applied:
                return reject("closed" if self.closed else "takeover")
        elif op == "I":
            if not await self.effect(fresh, self.v.clipboard, rest):
                return reject("closed" if self.closed else "takeover")
            if hidden:
                _, latest_editor = await asyncio.to_thread(self.input_state, old.window)
                if latest_editor != editor:
                    return reject("editor")
            current = await self.capture()
            if (
                not current
                or not fresh()
                or self.touch.human
                or current.window != old.window
                or (not hidden and not on_target(old, current))
            ):
                return reject("paste_target")
            sent(label)
            self.v.edit_shortcut("paste")
        elif op in ("B", "H", "R"):
            sent(label)
            self.touch.key({"B": 4, "H": 3, "R": 187}[op])
        else:
            # Mirror only the checked, resolved gesture in the video frame's
            # coordinate system. Never expose or infer positions from a proposal.
            sent(label, gesture={"size": size, "start": pos, "end": end})
            ok = await self.touch.gesture(
                size, pos, end, hold=0.58 if op == "L" else 0, double=op == "D"
            )
            if not ok:
                return "用户已接手"
            if op == "T" or (op == "S" and old.image.info.get("capture_metrics", {}).get("source") == "media_projection"):
                x, y = pos
                dx = max(8, round(min(size) / 12))
                dy = max(6, round(min(size) / 18))
                self.tap_region = (x - dx, y - dy, x + dx, y + dy)
        # Receipts are shown to the next actor. Convert only after dispatch,
        # including any relocation or shortening of the original gesture.
        if getattr(shot, "pixels", None) is None and op in ("T", "D", "L", "S"):
            def receipt_point(actual, offset):
                original = int(parts[offset]), int(parts[offset + 1])
                return original if point(size, *original) == actual else grid_point(size, actual)
            pos = receipt_point(pos, 0)
            if end is not None:
                end = receipt_point(end, 2)
        coord_note = f" @({pos[0]},{pos[1]})" if op in ("T", "D", "L") and pos is not None else (
            f" @({pos[0]},{pos[1]})->({end[0]},{end[1]})" if op == "S" and pos is not None and end is not None else ""
        )
        return "已派发 " + label + coord_note + "，请依据画面核实结果"
