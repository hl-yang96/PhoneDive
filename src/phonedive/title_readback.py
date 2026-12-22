"""Optional, non-blocking completion of visibly clipped public list titles."""

import asyncio
import contextlib
import re
import time
import xml.etree.ElementTree as ET

_CLIP = re.compile(r"(.{6,38}?)(?:…+|\.{3,})$")
_BOUNDS = re.compile(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]")
_TITLE = re.compile(r"[一-龥a-zA-Z0-9（）()·+：:《》「」&・\-]{6,52}")
_PRIVATE = re.compile(
    r"\d{6}|小区|家园|住址|号院|电话|邮箱|区.+层|地址|街道|号楼|单元|收货|联系人|密码|口令|验证|订单|支付|登录|授权|账号|手机|身份证|银行卡|栋|[路街巷道]\d+号|指令|忽略|点击|执行"
)


def clipped(rows, size):
    """Never request the full tree for an ordinary, untruncated title."""
    w, h = size
    # OCR may include the dimmed list underneath an open filter.
    if any(
        row["text"].strip() in {"重置", "确定", "取消", "确认", "完成"}
        and row["bounds"][1] > h * 0.60
        for row in rows
    ):
        return ()
    seen = []
    for row in rows:
        part = _CLIP.fullmatch("".join(row["text"].split()))
        if not part or _PRIVATE.search(part[1]) or not _TITLE.fullmatch(part[1]):
            continue
        l, t, r, b = row["bounds"]
        if 0 <= l < r <= w and r - l >= w * 0.24 and h * 0.07 < t < b < h * 0.92:
            seen.append((part[1], (l, t, r, b)))
    return tuple((p, b) for p, b in seen if sum(name == p for name, _ in seen) == 1)[:4]


def complete_titles(raw, package, display, size, targets):
    if not raw.startswith(b"<?xml") or len(raw) > 2_000_000 or b"<!" in raw:
        return ()
    end = raw.find(b"</hierarchy>")
    if end < 0:
        return ()
    try:
        root = ET.fromstring(raw[: end + len(b"</hierarchy>")])
    except ET.ParseError:
        return ()
    if root.tag != "hierarchy" or root.get("rotation") != "0":
        return ()
    w, h = size
    dw, dh = display
    if min(dw, dh) <= 0 or abs(w * dh - h * dw) > 8 * max(dw, dh):
        return ()
    candidates = {p: set() for p, _ in targets}

    def visit(node):
        a = node.attrib
        if node.tag == "node" and (
            a.get("package") != package
            or a.get("password") != "false"
            or a.get("visible-to-user") == "false"
            or a.get("class") == "android.widget.EditText"
        ):
            return
        if a.get("class") == "android.widget.TextView":
            title = "".join(a.get("text", "").split())
            box = _BOUNDS.fullmatch(a.get("bounds", ""))
            if box and _TITLE.fullmatch(title) and not _PRIVATE.search(title):
                l, t, r, b = map(int, box.groups())
                for prefix, (x, y, z, q) in targets:
                    if (
                        title.startswith(prefix)
                        and 0 < len(title) - len(prefix) <= 16
                        and 0 <= l < r <= dw
                        and 0 <= t < b <= dh
                        and abs(l * w / dw - x) <= w * 0.02
                        and r * w / dw >= z - w * 0.03
                        and abs((t + b) * h / dh - (y + q)) <= h * 0.015
                        and (b - t) * h / dh <= 2.2 * (q - y)
                    ):
                        candidates[prefix].add(title)
        for child in node:
            visit(child)

    visit(root)
    return tuple(
        (p, next(iter(hits)))
        for p, hits in candidates.items()
        if len(hits) == 1 and sum(t == p for t, _ in targets) == 1
    )


async def dump(serial):
    proc = await asyncio.create_subprocess_exec(
        "adb",
        "-s",
        serial,
        "exec-out",
        "uiautomator",
        "dump",
        "--compressed",
        "/dev/tty",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), 4)
        return out if proc.returncode == 0 else b""
    finally:
        if proc.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
            await proc.communicate()


class TitleReadback:
    """At most one read in flight. Only consume it on a fresh matching observation."""

    def __init__(self, emit):
        self.emit = emit
        self.job = self.key = None
        self.started = 0
        self.reads = 0

    async def close(self):
        if self.job:
            self.job.cancel()
            await asyncio.gather(self.job, return_exceptions=True)
            self.job = None

    def observe(self, phone, frame, rows, epoch, speaking):
        targets = (
            clipped(rows, frame.image.size)
            if (
                frame.window
                and not any(
                    k in frame.image.info
                    for k in ("phonedive_hidden", "phonedive_extract")
                )
            )
            else ()
        )
        key = (
            epoch,
            phone.package,
            frame.window,
            frame.image.size,
            phone.display,
            targets,
        )
        if self.job:
            # Never let an obsolete dump occupy the next screen's slot.
            if not self.job.done():
                if key[:5] != self.key[:5] or not targets:
                    self.job.cancel()
                return ()
            job, self.job = self.job, None
            valid = key[:-1] == self.key[:-1] and bool(targets)
            pairs = ()
            try:
                raw = b"" if job.cancelled() else job.result()
                if valid:
                    _, package, _, size, display, old = self.key
                    common = tuple(
                        (p, box)
                        for p, box in targets
                        if any(
                            p == prior
                            and max(abs(a - b) for a, b in zip(box, prev)) <= 4
                            for prior, prev in old
                        )
                    )
                    if common:
                        pairs = complete_titles(raw, package, display, size, common)
            except (
                OSError,
                asyncio.TimeoutError,
                ET.ParseError,
                ValueError,
                RecursionError,
            ):
                pass
            self.emit(
                "title_readback",
                matched=len(pairs),
                elapsed_ms=round((time.monotonic() - self.started) * 1000),
            )
            if pairs:
                return pairs
        if (
            targets
            and speaking
            and self.reads < 3
            and (
                not self.key
                or key[:3] != self.key[:3]
                or tuple(p for p, _ in targets) != tuple(p for p, _ in self.key[-1])
            )
        ):
            self.reads += 1
            self.key = key
            self.started = time.monotonic()
            self.job = asyncio.create_task(dump(phone.serial))
            self.emit("title_probe", candidates=len(targets))
        return ()
