"""Print all attempts, never infer completion from an answer file."""

import json
import statistics
import sys
from pathlib import Path


def summarize(root):
    groups = {}
    for path in sorted(root.glob("*-*/trace.jsonl")):
        kind, mode, _ = path.parent.name.split("-", 2)
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        end = next((r["t"] for r in rows if r["event"] == "end"), None)
        answer = path.with_name("answer.txt")
        status = "interrupted" if end is None else "no_answer"
        if answer.exists() and end is not None:
            status = (
                "blocked" if answer.read_text().startswith("X ") else "needs_review"
            )
        groups.setdefault((kind, mode), []).append((end, status))
    for group, rows in groups.items():
        times = [t for t, s in rows if s == "needs_review"]
        print(
            *group,
            rows,
            "mean_seconds_with_answer",
            statistics.mean(times) if times else None,
        )


if __name__ == "__main__":
    summarize(Path(sys.argv[1]))
