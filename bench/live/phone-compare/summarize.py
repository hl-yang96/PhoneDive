"""Recompute the published per-task results, keeping failures visible."""

import json
from pathlib import Path
from statistics import mean

data = json.loads(Path(__file__).with_name("results.json").read_text())
for mode in ["old", "ff", "linger", "final", "deep"]:
    for task in ["trio", "alt", "hold"]:
        rows = [
            r
            for r in data
            if r["mode"] == mode and r["case"] == task and r["group"] == "comparison"
        ]
        passed = [r["seconds"] for r in rows if r["passed"]]
        print(
            mode,
            task,
            f"{len(passed)}/{len(rows)}",
            f"{mean(passed):.2f}s" if passed else "no success",
        )
