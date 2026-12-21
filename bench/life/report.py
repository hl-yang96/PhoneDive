"""Regenerate standalone historical reports from reviewed recordings. Run from repository root."""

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

    tasks = ("date", "rental", "soy", "lake")
    cases = tr(
        [
            "周二约会与末班地铁",
            "元旦异地租 SUV",
            "豆浆机口碑与加购",
            "原旅行题（留档）",
        ],
        [
            "Movie date and last train",
            "One-way SUV rental",
            "Soy milk makers and cart",
            "Sayram trip (archive)",
        ],
    )
    labels = tr(["约会", "租车", "选购", "旅行"], ["Date", "Rental", "Shop", "Trip"])
    lines = [
        tr(
            "### 01 · 传统 Codex 与 PhoneDive",
            "### 01 · Traditional Codex vs PhoneDive",
        ),
        "",
        tr(
            "**先看耗时，再看交付。** 80/100 达标。双方交付即展示用时和分数，配对结果单独标明。3–5 倍仍是目标。",
            "**Time and quality side by side.** The pass mark is 80/100. Both drafts and passing answers are shown. Matched comparisons are labeled. The 3–5× figure remains a goal.",
        ),
        "",
        tr(
            "|端到端任务|Codex CLI|PhoneDive|用时对比|",
            "|End-to-end task|Codex CLI|PhoneDive|Elapsed time comparison|",
        ),
        "|---|---|---|---|",
    ]

    def trials(case, mode):
        return [
            r
            for r in reversed(rows)
            if r["case"] == case
            and r["mode"] == mode
            and r.get("protocol") == "life-v2"
        ]

    def choose(case, mode):
        runs = trials(case, mode)
        graded = [
            r
            for r in runs
            if r.get("completion") is not None and not r.get("interruption")
        ]
        return next(
            (r for r in graded if r.get("delivered")), graded[0] if graded else None
        )

    def value(case, mode):
        runs = trials(case, mode)
        row = choose(case, mode)
        if not runs:
            return "—"
        text = ""
        if row and row.get("delivered"):
            text = f"**{row['elapsed_s']:.1f}s** · {row['completion']:g}/100 ({row['run']})"
        if runs[0] is not row or not text:
            stop = runs[0]
            label = (
                tr("未交付", "no answer")
                if stop.get("completion") is not None and not stop.get("interruption")
                else tr("接入或设备中断", "setup interrupted")
            )
            text += (
                "<br>" if text else ""
            ) + f"{stop['elapsed_s']:.1f}s {label} ({stop['run']})"
        return text

    for task, title in zip(tasks, cases):
        a, b = choose(task, "codex"), choose(task, "phonedive")
        both = a and b and pair(a, b)
        speed = "—"
        if both:
            speed = f"{both['speedup']:g}× " + tr("配对", "matched")
        elif (
            a and b and all(r.get("delivered") and r.get("completion") for r in (a, b))
        ):
            speed = f"{a['elapsed_s'] / b['elapsed_s']:.2f}× " + tr(
                "草案用时比，非受控", "observed ratio, unmatched"
            )
        lines.append(
            f"|{title}|{value(task, 'codex')}|{value(task, 'phonedive')}|{speed}|"
        )
    lines.extend(
        [
            "",
            tr(
                "每题列出最近一次有评分的交付。若最新尝试中断，同格列出停止时间。旅行 p2c 残留两项时段筛选，双方都缺逐日天气与总预算。后续 p2d 误判携程首页轮播，未交付。选购自动试跑未完成加购，后续接手核实三款各一件，单列不计分。",
                "Latest scored answer per task, plus the latest attempt if interrupted. Trip p2c retained two time filters. Both drafts lacked daily weather and a total budget. A later run p2d stopped at a carousel. Three cart additions were verified separately after intervention and excluded from automation scores.",
            ),
        ]
    )
    lines.extend(
        [
            "",
            tr("### 02 · 桌面与手机控制器", "### 02 · Desktop and mobile controllers"),
            "",
            tr(
                "|控制器|接入方式|达标题数 / 已测|交付分（约会 / 租车 / 选购）|用时（秒）|配对延迟分|实收 token（百万）|",
                "|Controller|Integration|Passed / tested|Delivery (date / rental / shop)|Elapsed (s)|Matched latency score|Reported tokens (M)|",
            ),
            "|---|---|---|---|---|---|---|",
        ]
    )
    for mode, kind in zip(
        NAMES,
        tr(
            ["原生 CLI", "Mac 投屏", "Android 移植", "Android 移植", "原生 Android"],
            ["CLI", "Mac mirror", "Android port", "Android port", "Native Android"],
        ),
    ):
        attempts = [choose(t, mode) for t in tasks[:3]]
        present = [r for r in attempts if r]
        status = (
            f"{sum(r['verdict'] == 'pass' for r in present)}/{len(present)}"
            if present
            else "—"
        )
        speed, usage, times = [], [], []
        for name, task, r in zip(labels, tasks, attempts):
            recent = trials(task, mode)
            ref_run = r or (recent[0] if recent else None)
            if ref_run:
                label = "" if r and r.get("delivered") else tr(" 中断", " stop")
                times.append(f"{name} {ref_run['elapsed_s']:.1f}{label}")
            if ref_run and all(
                ref_run.get(k) is not None for k in ("input_tokens", "output_tokens")
            ):
                prefix = (
                    "≥" if ref_run.get("receipts") != ref_run.get("requests") else ""
                )
                usage.append(
                    f"{ref_run['run']} {prefix}{(ref_run['input_tokens'] + ref_run['output_tokens']) / 1e6:.3f}"
                )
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
                        usage.append(
                            f"{name} vs {ref} "
                            + tr("用量分 ", "token score ")
                            + f"{obj['token_cost'][0]:g}"
                        )
        points = " / ".join(f"{r['completion']:g}" if r else "—" for r in attempts)
        lines.append(
            f"|{NAMES[mode]}|{kind}|{status}|{points}|{'<br>'.join(times) or '—'}|{'<br>'.join(speed) or '—'}|{'<br>'.join(usage) or '—'}|"
        )
    lines.extend(
        [
            "",
            tr(
                "用量对应所列轮次，含缓存、输出和中断前消耗。≥ 为下限。回执不全，费用暂不排名。延迟分仅对同条件、双方达标且分差不超过 5 的配对计算，较快者为 100。— 表示无有效结果或无配对。直取手机帧能省去完整桌面的外围像素，裁剪窗口也能减少冗余。实际费用仍取决于重试、缓存和模型价格。",
                "Usage includes cached input, output and work before interruptions. ≥ indicates a lower bound. Incomplete receipts prevent a cost ranking. Latency scores require matched conditions and two passes within five points, with 100 for the faster run. A dash means no eligible result or pair. Mobile capture avoids unrelated desktop pixels. Window cropping can help too. Bills depend on retries, caching and model pricing.",
            ),
            "",
            tr(
                "[528 秒耗时拆解](bench/life/latency.md) · [评分细则](bench/life/README.md) · [逐项记录](bench/life/runs.json)",
                "[528-second audit](bench/life/latency.md) · [Scoring](bench/life/README.md) · [Per-check records](bench/life/runs.json)",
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
        if r.get("interruption"):
            score += tr("（驱动中断，单列）", " (driver interruption, excluded)")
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
        name = "legacy.zh-CN.md" if zh else "legacy.md"
        title = "历史评测" if zh else "Historical benchmark"
        Path("bench/life", name).write_text(
            f"# {title} · Life v2\n\n"
            + tables(rows, zh).replace("](bench/life/", "](").rstrip()
            + "\n",
            encoding="utf-8",
        )


if __name__ == "__main__":
    main()
