"""Produce local, content-free journey metrics. Never pool a resumed run as a pass."""

import itertools
import json
import statistics
import sys
from pathlib import Path


def summarize(*paths):
    legs = []
    gaps = []
    for path in paths:
        events = [
            json.loads(line)
            for line in (Path(path) / "trace.jsonl").read_text().splitlines()
        ]
        first = events[0]
        if first["event"] != "start":
            raise ValueError("missing run start")
        if legs and any(first[k] != legs[0][k] for k in ("mode", "task_hash", "model")):
            raise ValueError("incompatible segments")
        actions = [e["t"] for e in events if e["event"] in ("action", "applied")]
        gaps.extend(b - a for a, b in itertools.pairwise(actions))
        legs.append(
            {
                "mode": first["mode"],
                "task_hash": first["task_hash"],
                "model": first["model"],
                "resumed": bool(first.get("resumed")),
                "seconds": events[-1]["t"],
                "actions": len(actions),
                "screens": sum(e["event"] == "screen" for e in events),
                "cancels": sum(e["event"] == "cancel" for e in events),
                "draft_at": next(
                    (e["t"] for e in events if e["event"] == "draft"), None
                ),
                "saved": any(e["event"] == "note_verified" for e in events),
                "blocked": any(
                    e["event"] == "blocked" or e.get("blocked") for e in events
                ),
                "ended": events[-1]["event"] == "end",
            }
        )
    if not legs:
        raise ValueError("provide at least one run directory")
    return {
        "segments": legs,
        "active_seconds": round(sum(x["seconds"] for x in legs), 3),
        "intervals": len(gaps),
        "mean_gap_s": round(statistics.mean(gaps), 3) if gaps else None,
        "median_gap_s": round(statistics.median(gaps), 3) if gaps else None,
        "eligible_for_content_review": len(legs) == 1
        and legs[0]["ended"]
        and legs[0]["saved"]
        and not legs[0]["resumed"]
        and not legs[0]["blocked"],
    }


if __name__ == "__main__":
    print(json.dumps(summarize(*sys.argv[1:]), indent=2))
