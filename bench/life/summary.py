"""Share only a fixed set of counts. Never export app text, task hashes or user inputs."""

import argparse
import itertools
import json
import statistics
from collections import Counter
from pathlib import Path


def summarize(folder):
    events = [
        json.loads(x)
        for x in (folder / "trace.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    if not events or events[0]["event"] != "start" or events[-1]["event"] != "end":
        raise ValueError("Require start and end records")
    mode, case = events[0]["mode"], events[0]["case"]
    if mode not in (
        "codex",
        "phonedive",
        "freefall",
        "linger",
        "skydive",
    ) or case not in ("date", "lake", "soy", "rental"):
        raise ValueError("Unknown mode or case")
    if any(b["t"] < a["t"] for a, b in itertools.pairwise(events)):
        raise ValueError("Out of order events")
    counts = Counter(x["event"] for x in events)
    bills = [
        x for x in events if x["event"] == "usage" and type(x.get("tokens")) is int
    ]
    requests = (
        counts["codex_request"]
        + counts["api_http_request"]
        + counts["api_socket_request"]
        or None
    )
    if mode == "codex":
        requests = 1
        for s in (folder / "codex.jsonl").read_text(encoding="utf-8").splitlines():
            item = json.loads(s)
            u = item.get("usage")
            if item.get("type") == "turn.completed" and u:
                bills.append(
                    {
                        "tokens": u.get("input_tokens"),
                        "cached": u.get("cached_input_tokens"),
                        "writes": u.get("cache_write_input_tokens"),
                        "output": u.get("output_tokens"),
                    }
                )

    def total(k):
        return (
            sum(x[k] for x in bills)
            if bills and all(type(x.get(k)) is int for x in bills)
            else None
        )

    actions = [x for x in events if x["event"] in ("action", "applied")]
    gaps = [round(b["t"] - a["t"], 3) for a, b in itertools.pairwise(actions)]
    return {
        "mode": mode,
        "case": case,
        "protocol": events[0].get("protocol", "life-v1"),
        "model": events[0].get("model"),
        "provider": events[0].get("provider"),
        "elapsed_s": round(events[-1]["t"] - events[0]["t"], 3),
        "actions": len(actions) if mode != "skydive" else None,
        "median_gap_s": round(statistics.median(gaps), 3) if gaps else None,
        "observations": (counts["frame"] or counts["observation"]) or None,
        "requests": requests,
        "receipts": len(bills) or None,
        "input_tokens": total("tokens"),
        "cached_tokens": total("cached"),
        "cache_write_tokens": total("writes"),
        "api_continuations": sum(
            1 for e in events if e["event"] == "api_socket_request" and e["continued"]
        ),
        "api_socket_failures": counts["api_socket_failure"],
        "output_tokens": total("output"),
        "expired_hints": sum(x.get("reason") == "expired_hint" for x in events)
        if mode == "phonedive"
        else None,
        "supervised_wait_s": round(
            sum(x["seconds"] for x in events if x["event"] == "supervision"), 3
        ),
        "verdict": "unreviewed",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folders", type=Path, nargs="+")
    print(
        json.dumps(
            [summarize(p) for p in parser.parse_args().folders],
            ensure_ascii=False,
            indent=2,
        )
    )
