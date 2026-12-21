"""Measure planner delivery and retries without printing prompt contents."""

import argparse
import itertools
import json
from collections import Counter
from pathlib import Path


def analyze(events):
    if (
        not events
        or events[0]["event"] != "start"
        or events[0].get("mode") != "phonedive"
        or events[-1]["event"] != "end"
    ):
        raise ValueError("Expected a finished PhoneDive run")
    if any(a["t"] > b["t"] for a, b in itertools.pairwise(events)):
        raise ValueError("Out of order events")
    tally = Counter(e["event"] for e in events)
    sends = [e for e in events if e["event"] == "send"]
    objectives = {
        e["objective_id"]
        for e in events
        if e["event"] == "strategy_ready" and e.get("objective_id") is not None
    }
    delivered = {e.get("objective_id") for e in sends} & objectives
    active = {}
    waits = Counter()
    spent = Counter()
    for e in events:
        name = e["event"]
        if name == "observe":
            active[e["epoch"]] = e["t"]
        elif name == "closed":
            active.pop(e["epoch"], None)
        elif name in ("reobserve", "discard", "cancel"):
            start = active.get(e.get("epoch"))
            if start is not None:
                waits[name] += e["t"] - start
        elif name == "usage" and all(
            type(e.get(k)) is int for k in ("tokens", "output")
        ):
            spent[e["lane"]] += e["tokens"] + e["output"]
    return {
        "requests": len(sends),
        "with_advice": sum(bool(e.get("planned")) for e in sends),
        "with_progress": sum(e["memory"] for e in sends)
        if sends and all("memory" in e for e in sends)
        else None,
        "phase_plans": len(objectives)
        if any("objective_id" in e for e in events)
        else None,
        "distinct_phase_plans_sent": len(delivered)
        if any("objective_id" in e for e in events)
        else None,
        "plans": tally["strategy_start"],
        "plans_ready": tally["strategy_ready"],
        "plans_stale": tally["strategy_stale"],
        "plans_for_review": sum(
            e["event"] == "strategy_ready" and bool(e.get("review")) for e in events
        ),
        "review_handoffs": tally["strategy_review"],
        "review_refreshes": tally["review_refreshed"],
        "stale_answers": sum(e.get("reason") == "stale_answer" for e in events),
        "reported_tokens_by_lane": dict(spent),
        "elapsed_to_retry_s": {
            k: round(waits[k], 3) for k in ("cancel", "discard", "reobserve")
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", nargs="+", type=Path)
    for folder in parser.parse_args().folders:
        rows = (folder / "trace.jsonl").read_text(encoding="utf-8").splitlines()
        print(json.dumps(analyze([json.loads(row) for row in rows]), indent=2))
