"""Build a redacted SVG comparing an initial segment of two Android traces."""

import argparse
import json
from itertools import pairwise
from pathlib import Path
from xml.sax.saxutils import escape


def render(base, live, out, seconds=72):
    def read(p):
        events = [json.loads(s) for s in p.read_text().splitlines()]
        if any(b["t"] < a["t"] for a, b in pairwise(events)):
            raise ValueError("non-monotonic trace")
        return events

    a, b = read(base), read(live)
    if (
        seconds < 1
        or a[0]["mode"] != "codex"
        or b[0]["mode"] != "duplex"
        or not a[0].get("task_hash")
        or a[0]["task_hash"] != b[0].get("task_hash")
    ):
        raise ValueError("two traces of the same task required")
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1160" height="506" viewBox="0 0 1160 506">',
        '<rect width="1160" height="506" rx="15" fill="#101b2b"/>',
        '<g font-family="system-ui, sans-serif" fill="#e8eff8">',
    ]

    def text(x, y, s, size=14, color="#e8eff8"):
        svg.append(
            f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}">{escape(s)}</text>'
        )

    def x(t):
        return 170 + 954 * min(t / seconds, 1)

    def bar(y, start, end, c):
        if start >= seconds or end < start:
            return
        svg.append(
            f'<rect x="{x(start):.1f}" y="{y - 13}" width="{max(1.5, x(end) - x(start)):.1f}" height="16" rx="2" fill="{c}"/>'
        )

    cyan, blue, yellow, red = "#59edc9", "#a2bfff", "#ffcb73", "#ff7f83"
    text(32, 42, "PhoneDive   /   Android USB   ·   GPT-6.1 Terra", 22)
    text(
        32,
        72,
        "同题过程节选    ·    以任务开始为零点    ·    每条竖线间隔相同    ·    验收结果见正文",
        15,
        "#b6c8db",
    )
    for i in range(7):
        tx = x(i * seconds / 6)
        text(tx - 10, 107, f"{seconds * i / 6:g}s", 13, "#becddf")
        svg.append(f'<path d="M{tx} 116v309" stroke="#304055"/>')
    for y, label in [(142, "Codex CLI"), (286, "PhoneDive")]:
        text(30, y, label, 18, blue if y == 142 else cyan)
    for y, label in [
        (175, "工具往返"),
        (207, "执行至回图"),
        (239, "截图就绪"),
        (319, "观察至指令"),
        (351, "执行至反馈"),
        (383, "笔记传输"),
        (415, "取消旧轮"),
    ]:
        text(30, y, label)
    prev = 0
    for e in a:
        t = e["t"]
        if e["event"] == "frame":
            bar(239, t, t, cyan)
            if prev is not None:
                bar(207, prev, t, yellow)
            prev = t
        elif e["event"] in ("dispatch", "reject") or (
            e["event"] == "action" and e.get("op") == "W"
        ):
            if prev is not None:
                bar(175, prev, t, blue)
            prev = t
    epochs = {}
    dispatch = None
    for e in b:
        kind, t = e["event"], e["t"]
        epoch = epochs.setdefault(e.get("epoch"), {})
        if kind == "dispatch":
            dispatch = t
        if kind == "ready" and "observe" in epoch and "ready" not in epoch:
            bar(319, epoch["observe"], t, blue)
        if kind == "feedback" and dispatch is not None:
            bar(351, dispatch, t, yellow)
            dispatch = None
        if kind == "evidence_ready" and "ready" in epoch:
            bar(383, epoch["ready"], t, cyan)
        if kind == "cancel":
            bar(415, epoch.get("observe", t) if "ready" not in epoch else t, t, red)
        epoch[kind] = t
    text(
        30,
        463,
        "蓝色含模型和传输时间。黄色包含等待页面稳定，Codex 首次回图含启动。青色短线为截图就绪，长条为笔记传输。",
        14,
        "#b6c8db",
    )
    text(
        30,
        486,
        "红色表示撤销的轮次。若已下发动作，仅撤销剩余指令。空白处可能包含加载检查和其他未绘制的等待。",
        14,
        "#b6c8db",
    )
    out.write_text("".join(svg) + "</g></svg>")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for key in ("codex", "duplex", "out"):
        p.add_argument(key, type=Path)
    p.add_argument("--seconds", type=int, default=72)
    args = p.parse_args()
    render(args.codex, args.duplex, args.out, args.seconds)
