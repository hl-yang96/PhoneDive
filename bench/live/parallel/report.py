"""Extract numeric telemetry from twin/run.py directories. No screenshots or response text."""

import itertools
import json
import statistics as s
import sys
from pathlib import Path


def med(x):
    return round(s.median(x) * 1000) if x else None


def report(n):
    with (Path(n) / "events").open(encoding="utf8") as log:
        e = list(map(json.loads, log))

    def rows(k):
        return [r for r in e if r["event"] == k]

    def count(k):
        return len(rows(k))

    receipts = rows("usage")
    t, c, w, o = [
        sum(r[k] or 0 for r in receipts)
        for k in ("tokens", "cached", "writes", "output")
    ]
    ds = [r["t"] for r in rows("dispatch") if r["op"] != "W"]
    applied = [r["t"] for r in rows("applied") if r["op"] != "W"]

    def gaps(d):
        return med([b - a for a, b in itertools.pairwise(d)])

    starts = {r["request"]: r["t"] for r in rows("send")}
    hits = {r["request"] for r in rows("preview_hit")}
    acks = [r for r in rows("actor_delta") if r["request"] in starts]
    selects = {r["seq"]: r["t"] for r in rows("frame_selected")}
    valid = [r for r in rows("send") if r["request"] in hits and r["seq"] in selects]
    lag = []
    pending = None
    moving = False
    before_up = 0
    for r in e:
        if r["event"] == "ready":
            pending = r["t"] if r["op"] == "N" else None
        elif r["event"] == "dispatch":
            moving = r["op"] in ("N", "P")
            if pending is not None and r["op"] == "N":
                lag.append(r["t"] - pending)
            pending = None
        elif r["event"] in ("page", "applied", "closed"):
            moving = False
        elif moving and r["event"] == "frame_selected" and r["op"] in ("N", "P"):
            before_up += 1
    return {
        "run": Path(n).name,
        "seconds": e[-1]["t"],
        "actions": len(applied),
        "median_applied_gap_ms": gaps(applied),
        "dispatch_events": len(ds),
        "median_dispatch_gap_ms": gaps(ds),
        "actor_requests": len(starts),
        "first_delta_ms": med([r["t"] - starts[r["request"]] for r in acks]),
        "picks": count("frame_selected"),
        "previews": count("preview_start"),
        "hits": len(hits),
        "hit_lead_ms": [r["lead_ms"] for r in rows("preview_hit")],
        "pick_to_send_ms": med([r["t"] - selects[r["seq"]] for r in valid]),
        "before_up": before_up,
        "ready_pairs": len(lag),
        "unused_previews": count("preview_start") - len(hits),
        "pages": count("page"),
        "ready_to_page_dispatch_ms": med(lag),
        "waits": count("model_wait"),
        "revoked": count("preview_revoked"),
        "miss": count("preview_miss"),
        "drift": count("cancel"),
        "requests": count("api_socket_request") + count("api_http_request"),
        "receipts": len(receipts),
        "input": t,
        "cached": c,
        "written": w,
        "output": o,
        "estimated_usd": round((t - 0.95 * c + 0.25 * w + 5 * o) * 1e-6, 6),
        "audit_overlapped": count("review_overlap"),
        "review_at": [r["t"] for r in rows("review_start")],
        "halt": count("device_halt"),
    }


if __name__ == "__main__":
    print(json.dumps([report(n) for n in sys.argv[1:]], indent=2))
