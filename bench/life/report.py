"""Regenerate both READMEs from reviewed recordings. Run from repository root."""

import json
from pathlib import Path

if __package__:
    from .score import grade, pair
else:
    from score import grade, pair


NAMES = {
    "codex": "Codex CLI",
    "skydive": "[Skydive](https://openai.com/index/meet-skydive/)",
    "freefall": "[Freefall](https://github.com/walidboulanouar/freefall)",
    "linger": "[Linger-Skydive](https://github.com/simplexai-labs/linger-skydive)",
    "phonedive": "PhoneDive",
}


def read_rows():
    rows = json.loads(Path("bench/life/runs.json").read_text(encoding="utf-8"))
    for row in rows:
        expected = grade(row, row if "reason" in row else None)
        for key in ("verdict", "completion", "coverage"):
            if expected[key] != row.get(key):
                raise ValueError(f"Inconsistent {key} for {row['run']}")
    return rows


def tables(rows, zh):
    def tr(cn, en):
        return cn if zh else en

    tasks = ("date", "lake", "soy")
    cases = tr(
        ["周二约会与末班地铁", "元旦赛里木湖", "豆浆机口碑与加购"],
        [
            "Movie date and last train",
            "New Year at Sayram Lake",
            "Soy milk makers and cart",
        ],
    )
    labels = tr(["约会", "旅行", "选购"], ["Date", "Trip", "Shop"])
    lines = [
        tr(
            "### 01 · 传统 Codex 与 PhoneDive",
            "### 01 · Traditional Codex vs PhoneDive",
        ),
        "",
        tr(
            "**完成度满分 100，80 分达标。** 只对同题、同条件、双方达标且分差不超过 5 分的结果计时排名。3–5 倍是目标。",
            "**Completion is scored out of 100. The pass mark is 80.** Timing comparisons require matched conditions, two passes and a gap of at most five points. The 3–5× figure is a target.",
        ),
        "",
        tr(
            "|端到端任务|Codex CLI|PhoneDive|同题提速|",
            "|End-to-end task|Codex CLI|PhoneDive|Paired speedup|",
        ),
        "|---|---|---|---|",
    ]

    def eligible(row):
        return row.get("completion") is not None and row.get("protocol") == "life-v2"

    def choose(case, mode):
        return next(
            (
                r
                for r in reversed(rows)
                if eligible(r) and r["case"] == case and r["mode"] == mode
            ),
            None,
        )

    def value(row, comparable):
        if row is None:
            return tr("待复测", "Awaiting run")
        points = f"{row['completion']:g} / 100"
        if comparable:
            return f"{points} · {row['elapsed_s']:.1f}s"
        if not row.get("delivered"):
            return (
                tr("未交付", "No answer")
                + tr(" · 已查 ", " · evidence ")
                + f"{row['coverage']:g}%"
            )
        return points + (" · " + tr("达标", "Pass") if row["verdict"] == "pass" else "")

    for task, title in zip(tasks, cases):
        a, b = choose(task, "codex"), choose(task, "phonedive")
        both = a and b and pair(a, b)
        speed = f"{both['speedup']:g}×" if both else "—"
        lines.append(f"|{title}|{value(a, both)}|{value(b, both)}|{speed}|")
    lines.extend(
        [
            "",
            tr("### 02 · 桌面与手机控制器", "### 02 · Desktop and mobile controllers"),
            "",
            tr(
                "|控制器|接入方式|达标题数 / 已测|交付分（约会 / 旅行 / 选购）|延迟分|用量分|",
                "|Controller|Integration|Passed / tested|Delivery (date / trip / shop)|Latency score|Token score|",
            ),
            "|---|---|---|---|---|---|",
        ]
    )
    for mode, kind in zip(
        NAMES,
        tr(
            ["原生 CLI", "Mac 投屏", "Android 移植", "Android 移植", "原生 Android"],
            ["CLI", "Mac mirror", "Android port", "Android port", "Native Android"],
        ),
    ):
        attempts = [choose(t, mode) for t in tasks]
        present = [r for r in attempts if r]
        status = (
            f"{sum(r['verdict'] == 'pass' for r in present)}/{len(present)}"
            if present
            else "—"
        )
        speed, cost = [], []
        for name, task, r in zip(labels, tasks, attempts):
            if not r:
                continue
            peers = (
                [m for m in NAMES if m != mode]
                if mode == "phonedive"
                else ["phonedive"]
            )
            for peer in peers:
                other = choose(task, peer)
                obj = other and pair(r, other)
                if obj:
                    ref = NAMES[peer].split("]")[0].lstrip("[")
                    speed.append(f"{name} vs {ref} {obj['latency'][0]:g}")
                    if obj["token_cost"] is not None:
                        cost.append(f"{name} vs {ref} {obj['token_cost'][0]:g}")
                    else:
                        cost.append(
                            f"{name} vs {ref} "
                            + tr("回执不全或口径不同", "incomplete or incompatible")
                        )
        points = " / ".join(f"{r['completion']:g}" if r else "—" for r in attempts)
        lines.append(
            f"|{NAMES[mode]}|{kind}|{status}|{points}|{'<br>'.join(speed) or '—'}|{'<br>'.join(cost) or '—'}|"
        )
    lines.extend(
        [
            "",
            tr(
                "表中列出第二版题面每组最近一次已评分结果。未配对的停止用时仅在下方试跑记录中展示。— 表示无有效结果或不满足比较条件。延迟和用量按配对中较低值计 100 分。仅完整同模型回执可比较 token，用量不等同于账单。直取手机帧能省去完整桌面的外围像素，裁剪窗口也能减少冗余。实际费用仍取决于重试、缓存和模型价格。",
                "Tables show the latest reviewed attempt per controller on the second brief. Unpaired times appear only in the diagnostic log below. A dash means no eligible result or comparison. The lower time or usage in each pair scores 100. Token scores require complete receipts for the same model. Mobile capture avoids unrelated desktop pixels. Window cropping can help too. Bills depend on retries, caching and model pricing.",
            ),
            "",
            tr(
                "[评分细则](bench/life/README.md) · [逐项记录](bench/life/runs.json)",
                "[Scoring](bench/life/README.md) · [Per-check records](bench/life/runs.json)",
            ),
            "",
            tr(
                "<details><summary>开发试跑与中断记录，含旧题面</summary>",
                "<details><summary>Development trials and interruptions, including the original brief</summary>",
            ),
            "",
            tr(
                "|轮次|任务|用时|证据覆盖 / 交付分|输入（未缓存 / 缓存）及输出|复核结论|",
                "|Run|Case|Time|Coverage / delivery|Uncached / cached / output|Review|",
            ),
            "|---|---|---|---|---|---|",
        ]
    )
    for r in rows:
        score = (
            f"{r['coverage']:g} / {r['completion']:g}"
            if r.get("completion") is not None
            else "—"
        )
        tokens = "—"
        if all(
            r.get(k) is not None
            for k in ("input_tokens", "cached_tokens", "output_tokens")
        ):
            tokens = (
                ("≥ " if r["requests"] != r["receipts"] else "")
                + f"{r['input_tokens'] - r['cached_tokens']:,} / {r['cached_tokens']:,} / {r['output_tokens']:,}"
            )
        name = NAMES[r["mode"]].split("]")[0].lstrip("[")
        lines.append(
            f"|{r['run']} · {name}|{labels[tasks.index(r['case'])]}|{r['elapsed_s']:.1f}s|{score}|{tokens}|{r['zh' if zh else 'en']}|"
        )
    lines.extend(
        [
            "",
            tr(
                "时间含中断等待。≥ 表示回执不全。用量从左到右为未缓存输入、命中缓存的输入、输出。旧题面按新规则回看，限诊断。接入和设备中断不计分。",
                "Times include waits before stops. ≥ marks partial receipts. Retrospective scores are diagnostic. Adapter and device interruptions are unscored.",
            ),
            "",
            "</details>",
            "",
        ]
    )
    return "\n".join(lines) + "\n"


def main():
    rows = read_rows()
    for zh in (True, False):
        p = Path("README.zh-CN.md" if zh else "README.md")
        text = p.read_text(encoding="utf-8")
        p.write_text(
            text[: text.index("### 01")]
            + tables(rows, zh)
            + text[text.index("## 项目亮点" if zh else "## Highlights") :],
            encoding="utf-8",
        )


if __name__ == "__main__":
    main()
