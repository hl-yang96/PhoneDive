"""Make a 16:9 cover from a scored series. Includes all pairs and failed marks."""

import argparse
import json
import math
from pathlib import Path
from xml.sax.saxutils import escape

LABELS = {
    "double_feature": "选片排期 · 核实 8 部电影",
    "conference": "会议出行 · 比较 12 班高铁",
    "reading": "读书会 · 查证 10 本书",
}


def render(report, output):
    pairs = report["pairs"]
    if len(pairs) != 3 or {r["codex"]["case"] for r in pairs} != set(LABELS):
        raise ValueError("three distinct long cases required")
    limit = 60 * math.ceil(
        max(p[m]["seconds"] for p in pairs for m in ("codex", "duplex")) / 60
    )
    if limit <= 0:
        raise ValueError("invalid duration")
    ink, muted, blue, green = "#f2f6fc", "#b1c2d8", "#a6bbff", "#57e7bf"
    s = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1440" height="810" viewBox="0 0 1440 810" role="img" aria-labelledby="t">',
        '<title id="t">PhoneDive 与 Codex 真机同题耗时对比</title>',
        '<rect width="1440" height="810" fill="#0b1729"/>',
        '<g font-family="system-ui, sans-serif" style="font-variant-numeric:tabular-nums">',
    ]

    def label(x, y, value, size=20, color=ink, weight=450, align="start"):
        s.append(
            f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{align}">{escape(str(value))}</text>'
        )

    def rect(x, y, w, h, color):
        s.append(
            f'<rect x="{x}" y="{y}" width="{w:.2f}" height="{h}" fill="{color}" rx="4"/>'
        )

    label(
        62, 61, "PHONEDIVE   /   ANDROID USB      +      GPT-6.1 TERRA", 21, green, 650
    )
    label(62, 145, "同一台手机，完成三项任务要多久？", 48, ink, 690)
    if report["comparable_pairs"] == 3:
        label(1375, 113, f"{report['paired_ratio']:.2f}×", 76, green, 720, "end")
        label(1375, 150, "三题总耗时比", 21, muted, 500, "end")
    else:
        label(1375, 113, "未全部通过", 38, muted, 680, "end")
    for x, name, color in [(62, "Codex CLI", blue), (240, "PhoneDive", green)]:
        rect(x, 191, 22, 16, color)
        label(x + 34, 206, name, 21, color, 580)
    label(1375, 205, "各自从指定页面启动，计时至交付答案", 20, muted, 450, "end")
    x0, w = 464, 682
    for k in range(5):
        x = x0 + w * k / 4
        rect(x, 270, 1, 370, "#26364e")
        label(x, 256, f"{limit * k / 4:g}s", 17, muted, 480, "middle")
    for i, p in enumerate(pairs):
        y = 277 + i * 131
        label(62, y + 30, LABELS[p["codex"]["case"]], 26, ink, 600)
        a, b = p["codex"], p["duplex"]
        label(
            62,
            y + 68,
            f"验收  {a['points']}/{a['possible']}   ·   {b['points']}/{b['possible']}",
            19,
            muted,
        )
        for j, (side, color) in enumerate(((a, blue), (b, green))):
            width = w * side["seconds"] / limit
            rect(x0, y + j * 41, width, 23, color)
            label(
                x0 + width + 13,
                y + 19 + j * 41,
                f"{side['seconds']:.2f}s",
                19,
                color,
                610,
            )
        label(
            1375,
            y + 45,
            f"{p['speedup']:.2f}×" if p["speedup"] is not None else "未配对",
            31,
            green,
            680,
            "end",
        )
    rect(62, 667, 1313, 1, "#324760")
    label(
        62,
        716,
        "2026.12.18   /   小米 Android 15   ·   两个应用   ·   同题顺序执行   ·   每题各一次",
        21,
        ink,
        520,
    )
    label(
        62,
        761,
        "只比较本组完整任务。两端服务入口不同，复位与应用启动不计时。样本不足以估计总体成功率。",
        20,
        muted,
    )
    output.write_text("".join(s) + "</g></svg>", encoding="utf-8")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("report", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    render(json.loads(args.report.read_text()), args.output)
