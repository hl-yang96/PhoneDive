"""Render the two README tables from reviewed Life Bench counts, from the repo root."""

import json
from pathlib import Path


def main():
    rows = json.loads(Path("bench/life/runs.json").read_text(encoding="utf-8"))
    for lang in ("zh", "en"):
        zh = lang == "zh"
        p = Path("README.zh-CN.md" if zh else "README.md")
        s = p.read_text(encoding="utf-8")

        def update(prefix, fields):
            nonlocal s
            lines = s.splitlines(True)
            for i, line in enumerate(lines):
                if line.startswith("|" + prefix):
                    cells = line.strip().split("|")
                    cells[-len(fields) - 1 : -1] = fields
                    lines[i] = "|".join(cells) + "\n"
                    s = "".join(lines)
                    return
            raise ValueError(prefix)

        for task, label in zip(
            ("date", "lake", "soy"),
            (
                ["周二约会", "赛里木湖", "豆浆机"]
                if zh
                else ["A movie date", "Two New Year", "Community reviews"]
            ),
        ):
            fields = []
            for model in ("codex", "phonedive"):
                selected = [
                    r
                    for r in rows
                    if r["case"] == task
                    and r["mode"] == model
                    and r["verdict"] != "adapter_error"
                ]
                fields.append(
                    " / ".join(
                        str(round(r["elapsed_s"], 1))
                        + "s "
                        + (
                            ("未通过" if zh else "failed")
                            if r["verdict"] != "pass"
                            else ("通过" if zh else "pass")
                        )
                        for r in selected
                    )
                    or ("待验收" if zh else "Pending")
                )
            update(label, fields + ["—"])
        for m, label in zip(
            ("skydive", "freefall", "linger", "phonedive"),
            ("[Skydive]", "[Freefall]", "[Linger-Skydive]", "PhoneDive|"),
        ):
            selected = [
                r for r in rows if r["mode"] == m and r["verdict"] != "adapter_error"
            ]
            if not selected:
                continue
            n = len({r["case"] for r in selected})
            passes = len({r["case"] for r in selected if r["verdict"] == "pass"})
            status = f"{passes}/{n} " + ("已测题" if zh else "tested")
            elapsed = []
            cost = []
            labels = ["约会", "旅行", "选购"] if zh else ["Date", "Trip", "Shop"]
            for task, name in zip(("date", "lake", "soy"), labels):
                trials = [r for r in selected if r["case"] == task]
                if not trials:
                    continue
                elapsed.append(
                    name
                    + " "
                    + " / ".join(str(round(r["elapsed_s"], 1)) + "s" for r in trials)
                )
                cost.append(
                    name
                    + " "
                    + " / ".join(
                        ("≥" if r["requests"] != r["receipts"] else "")
                        + f"{r['input_tokens'] + r['output_tokens']:,}"
                        if r["input_tokens"] and r["output_tokens"] is not None
                        else "—"
                        for r in trials
                    )
                )
            update(label, [status, "<br>".join(elapsed), "<br>".join(cost)])
        p.write_text(s, encoding="utf-8")


if __name__ == "__main__":
    main()
