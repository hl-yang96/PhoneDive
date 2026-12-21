"""Partition elapsed gaps by foreground wait. Never sum concurrent lane durations."""

import json
import statistics
from collections import Counter
from itertools import pairwise
from pathlib import Path


def intervals(events):
    if any(a["t"] > b["t"] for a, b in pairwise(events)):
        raise ValueError("unordered events")
    markers = {
        "observe": "until_first",
        "first_token": "decode",
        "ready": "dispatch",
        "applied": "feedback",
        "closed": "observe_wait",
        "review_start": "review",
        "closeout": "review",
    }
    stage = "observe_wait"
    op = "other"
    segments = []
    last = 0.0
    for event in events:
        if event["event"] not in markers:
            continue
        now = event["t"]
        if segments:
            row = segments[-1]
            row[stage] += now - last
            if stage == "dispatch":
                row["op_" + op] += now - last
            if event["event"] == "applied":
                row["seconds"] = now - row["start"]
        stage = markers[event["event"]]
        if event["event"] == "ready":
            op = event.get("op", "")
            if op not in ("I", "N", "B", "T", "A", "W", "P", "D"):
                op = "other"
        if event["event"] == "applied":
            segments.append(Counter(start=now))
        last = now
    return segments[:-1]


def audit(events):
    rows = intervals(events)
    if not rows:
        return {"n": 0}
    keys = ("observe_wait", "until_first", "decode", "dispatch", "feedback", "review")
    totals = {k: sum(row[k] for row in rows) for k in keys}
    gaps = [r["seconds"] for r in rows]
    assert abs(sum(totals.values()) - sum(gaps)) < 0.001
    plans = {
        r["objective_id"]
        for r in events
        if r["event"] == "strategy_ready" and r.get("objective_id")
    }
    sent = {r.get("objective_id") for r in events if r["event"] == "send"}
    return {
        "n": len(rows),
        "seconds": round(sum(gaps), 3),
        "median": round(statistics.median(gaps), 3),
        "max": round(max(gaps), 3),
        "stages": {k: round(v, 3) for k, v in totals.items()},
        "dispatch_by_op": {
            k: round(sum(row[k] for row in rows), 3)
            for k in sorted(
                {name for row in rows for name in row if name.startswith("op_")}
            )
        },
        "plans_sent": len(plans & sent),
        "plans": len(plans),
    }


if __name__ == "__main__":
    import sys

    for path in sys.argv[1:]:
        print(
            json.dumps(
                audit(
                    [json.loads(line) for line in Path(path).read_text().splitlines()]
                )
            )
        )
