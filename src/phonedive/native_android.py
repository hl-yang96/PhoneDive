"""Observe the current Android window and execute a single visual proposal."""

import asyncio
import os
import re
import threading
import time
from dataclasses import dataclass

from .agent import PRIVATE_FORM, MetricOverlap, protect, shield_suggestions
from .app_inventory import inventory
from .duplex import Frame
from .motion_guard import skip_control
from .native_touch import Touch, on_target, point, stable_navigation, static_control
from .speech_run import image_block, navigation_anchors, private_label
from .vision import inspect_screen, vision_tool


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
    from .readiness import placeholders, transient_body
    from .runtime import grid

    reduced = grid(image)
    # Some transitions paint a solid white surface before even a skeleton
    # exists. Exclude system bars but keep the app header and editor.
    if reduced.crop((0, 14, 144, 271)).getextrema()[0] >= 240:
        return True
    if transient_body(reduced):
        return True
    sample = reduced.crop((0, 24, 144, 264))
    # A populated header may sit above a skeleton. Require a light
    # body with no glyphs and a positive bar-pattern match.
    if (
        sum(sample.histogram()[:164]) > sample.width * sample.height * 0.0025
        and reduced.crop((5, 89, 139, 251)).getextrema()[0] < 185
    ):
        return False
    return placeholders(image)


def private_screen():
    """A synthetic placeholder contains no pixels, text or coordinates from the form."""
    from PIL import Image

    im = Image.new("RGB", (96, 152), "#202634")
    from PIL import ImageDraw

    draw = ImageDraw.Draw(im)
    draw.text((10, 60), "PRIVATE FORM", fill="white")
    draw.text((10, 82), "B / H / R / A", fill="white")
    return image_block(Frame(0, 0, im, ""), [])


class Android:
    def __init__(self, phone, video, *, edge=None):
        self.edge = edge
        self.p = phone
        self.v = video
        self.touch = Touch(video)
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
        self.tool = vision_tool()
        self.names = inventory(self.p)
        self.apps = "、".join(sorted(self.names.values()))

    def window(self):
        raw = (
            self.p._focus_pipe.read()
            if self.p._focus_pipe
            else self.p.adb("shell", "dumpsys", "window", "displays")
        )
        windows = re.findall(rb"mCurrentFocus=Window\{([^}]+)", raw)
        return windows[0].decode(errors="replace") if len(windows) == 1 else ""

    async def capture(self):
        win = await asyncio.to_thread(self.window)
        if not win:
            return None
        frame = self.v.latest()
        if not frame:
            return None
        return Frame(*frame, win)

    def inspect(self, frame):
        rows = inspect_screen(frame.image, self.tool)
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
        latest = self.v.latest()
        if not latest or latest[0] <= frame.seq or latest[1] <= frame.stamp:
            return False
        return (
            latest[2].size != frame.image.size
            or screen_delta(thumbnail(frame.image), thumbnail(latest[2])) >= threshold
        )

    async def observe(self):
        if self.closed or self.touch.human or time.monotonic() < self.human_until or not self.tool:
            return
        f = await self.capture()
        if not f:
            return
        deadline, self.loading_until = self.loading_until, 0
        return await self.prepare(f, refresh=True, deadline=deadline)

    def moving_sheet(self, frame):
        latest = self.v.latest()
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
            raise Handoff("请在手机上解锁或处理系统提示，然后继续。")
        if (
            self.audit
            and self.audit.frame.window == f.window
            and self.audit.frame.seq == f.seq
        ):
            return self.audit
        rows = await asyncio.to_thread(self.inspect, f)
        if rows is None:
            return Observation(
                f, [], self.names.get(package, package), (), private_screen(), True
            )
        # A replacement can still be mid-transition when its audit finishes.
        # Only re-sample a second time for broad motion within the original
        # post-action deadline. Never loop on a video or bypass the new audit.
        if (refresh and self.advanced(f, 0.12)) or (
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
        pixels = model_size(f.image.size, self.edge) if self.edge else None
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

    async def refreshed(self, shot, dispatched):
        """Sample on the display clock. Speech arriving in between stays queued."""
        self.loading_until = dispatched + 0.90
        old = thumbnail(shot.frame.image)
        prev = old
        box, self.tap_region = self.tap_region, None
        local = shot.frame.image.crop(box).convert("L") if box else None
        previous_crop = local
        # After a changed frame the decoder may go quiet immediately.
        # Schedule the next check from its timestamp, not a second full poll.
        interval = 0.06
        while True:
            now = time.monotonic()
            if now >= dispatched + 0.48 or self.touch.human:
                return
            await asyncio.sleep(min(interval, dispatched + 0.48 - now))
            interval = 0.06
            frame = self.v.latest()
            if not frame:
                continue
            current = thumbnail(frame[2])
            now = time.monotonic()
            elapsed = now - dispatched
            movement = screen_delta(prev, current)
            if screen_delta(old, current) >= 0.03:
                if elapsed >= 0.12 and movement < 0.03:
                    return
                if frame[0] > shot.frame.seq and dispatched < frame[1] <= now:
                    # Do not mistake a short poll in the middle of an animation
                    # for a settled page. A new frame restarts the quiet period.
                    quiet_at = max(dispatched + 0.12, frame[1] + 0.06)
                    if quiet_at <= now:
                        return
                    if quiet_at < min(now + 0.05, dispatched + 0.48):
                        await asyncio.sleep(quiet_at - now)
                        latest = self.v.latest()
                        if latest and latest[0] == frame[0]:
                            return
                        interval = max(0, now + 0.06 - time.monotonic())
            if (
                local is not None
                and frame[0] > shot.frame.seq
                and frame[1] > dispatched
                and frame[2].size == shot.frame.image.size
            ):
                crop = frame[2].crop(box).convert("L")
                # Toggles can occupy <1% of the display. Wait for a stable local
                # change, never use remote animation as evidence of that tap.
                if (
                    elapsed >= 0.18
                    and movement < 0.01
                    and screen_delta(local, crop) >= 0.03
                    and screen_delta(previous_crop, crop) < 0.01
                ):
                    return
                previous_crop = crop
            prev = current

    def check_touch(self, rows, pos):
        try:
            protect(rows, f"T {pos[0]} {pos[1]}")
        except MetricOverlap:
            self.last_rejection = "metric"
            return "未点击，落点靠近统计数字，请看新图，另选远离数字和操作按钮的目标。"
        except RuntimeError:
            self.last_rejection = "protected"
            return "需要接管 · 请确认并亲自操作该控件，之后继续说话。"
        return None

    async def act(self, shot, line, fresh, sent):
        self.last_rejection = None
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
            packages = [pkg for pkg, name in self.names.items() if name == rest]
            if len(packages) != 1:
                return "启动名称不可用，请查看桌面或用列表原名"
            package = packages[0]
            raw = await asyncio.to_thread(
                self.p.adb,
                "shell",
                "cmd",
                "package",
                "resolve-activity",
                "--brief",
                package,
            )
            component = raw.decode().strip().split("\n")[-1]
            if not re.fullmatch(re.escape(package) + r"/[.a-zA-Z0-9_$]+", component):
                return "系统找不到入口，请从桌面操作"
            label = "打开 " + rest
        elif op == "I":
            if not rest or not re.fullmatch(r"[^\r\n\x00]{1,256}", rest):
                return "输入无效"
            ime = await asyncio.to_thread(
                self.p.adb, "shell", "dumpsys", "input_method"
            )
            hidden = b"mInputShown=true" not in ime
            editor = focused_search(ime, old.window) if hidden else None
            if hidden and not editor:
                self.last_rejection = "no_editor"
                return "未确认搜索框焦点，请先点搜索框"
        elif op in ("N", "P"):
            pos, end = point(size, 500, 747), point(size, 500, 264)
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
            return stale

        if not current:
            return reject("no_focus")
        if not fresh() or self.touch.human:
            return reject("takeover")
        if old.window != current.window:
            return reject("window")
        target = pos if op in ("T", "D", "L", "K") else None
        if op in ("A", "H", "R") and not on_target(old, current):
            # Launch/Home/Recents do not target pixels in the foreground.
            # Still reject foreground switches, verification and user handoff.
            if current.seq < old.seq or current.stamp < old.stamp:
                return reject("sequence")
            await asyncio.to_thread(self.inspect, current)
            if (await asyncio.to_thread(self.window)) != current.window:
                return reject("window")
        elif op not in ("A", "H", "R") and not on_target(old, current, target):
            back = op == "B" and not shot.private
            fixed = op == "T" and static_control(
                old, current, target, shot.rows, local=True
            )
            if (
                not back
                and not fixed
                and (target is None or not skip_control(old, shot.rows))
            ):
                return reject("visual")
            rows = await asyncio.to_thread(self.inspect, current)
            if rows is None:
                return reject("form")
            if back:
                if not stable_navigation(old, current, shot.rows, rows):
                    return reject("page")
            elif fixed:
                if not stable_navigation(
                    old, current, shot.rows, rows
                ) or not static_control(
                    old, current, target, rows, prior=shot.rows, local=True
                ):
                    return reject("page")
                if reason := self.check_touch(rows, pos):
                    return reason
            elif not on_target(old, current, target, prior=shot.rows, rows=rows):
                return reject("skip")
            last = await self.capture()
            if fixed:
                if (
                    not last
                    or not static_control(current, last, target, rows, local=True)
                    or not static_control(old, last, target, shot.rows, local=True)
                ):
                    return reject("recheck")
            elif not last or not on_target(current, last, target):
                # Video can continue to paint during OCR. Recheck that the
                # matching labels are still at their original positions.
                if not back or not last or last.window != current.window:
                    return reject("recheck")
                final_rows = await asyncio.to_thread(self.inspect, last)
                if not final_rows or not stable_navigation(
                    old, last, shot.rows, final_rows
                ):
                    return reject("recheck")
                if (await asyncio.to_thread(self.window)) != last.window:
                    return reject("window")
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
                self.p.adb,
                "shell",
                "am",
                "start",
                "-a",
                "android.intent.action.MAIN",
                "-c",
                "android.intent.category.LAUNCHER",
                "-f",
                "0x10200000",
                "-n",
                component,
                started=started,
            )
            if not applied:
                return reject("closed" if self.closed else "takeover")
        elif op == "I":
            if not await self.effect(fresh, self.v.clipboard, rest):
                return reject("closed" if self.closed else "takeover")
            if hidden:
                latest = await asyncio.to_thread(
                    self.p.adb, "shell", "dumpsys", "input_method"
                )
                if focused_search(latest, old.window) != editor:
                    return reject("editor")
            current = await self.capture()
            if (
                not current
                or not fresh()
                or self.touch.human
                or not on_target(old, current)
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
            if op == "T":
                x, y = pos
                dx = max(8, round(min(size) / 12))
                dy = max(6, round(min(size) / 18))
                self.tap_region = (x - dx, y - dy, x + dx, y + dy)
        return "已派发 " + label + "，请依据画面核实结果"
