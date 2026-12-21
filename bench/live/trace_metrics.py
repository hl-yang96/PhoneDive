"""Summarize a trace without exporting screen text, queries, article names or coordinates."""

import argparse
import json
import statistics
from itertools import pairwise
from pathlib import Path


def profile(path):
    events = list(map(json.loads, path.read_text().splitlines()))
    start = next(i for i, e in enumerate(events) if e["event"] == "start")
    events = events[start:]

    def stamps(kind):
        return [e["t"] for e in events if e["event"] == kind]

    def durations(a, b):
        # A later token in a batch may be ready before the previous action.
        # Match each applied event by epoch, opcode and order, never by last stamp.
        times = {}
        result = []
        for e in events:
            if "epoch" not in e:
                continue
            op = e.get("op")
            k = (e["epoch"], ("T" if op == "V" else op) if a == "ready" else None)
            if e["event"] == a:
                times.setdefault(k, []).append(e["t"])
            elif e["event"] == b and times.get(k):
                result.append(e["t"] - times[k].pop(0))
        return result

    def stats(values):
        return {
            "n": len(values),
            "median_ms": round(1000 * statistics.median(values)) if values else None,
            "total_s": round(sum(values), 3),
        }

    actions = stamps("dispatch") or stamps("swipe")
    gaps = [b - a for a, b in pairwise(actions)]
    review_times = {}
    reviews = []
    drafts = {}
    draft_times = []
    for e in events:
        kind, key = e["event"], e.get("epoch")
        if kind == "review_start":
            review_times[key] = e["t"]
        elif (
            kind in ("review_pass", "review_missing", "review_stop")
            and key in review_times
        ):
            reviews.append(e["t"] - review_times.pop(key))
        if kind == "answer_start":
            drafts[key] = e["t"]
        elif kind == "ready" and e.get("op") == "F" and key in drafts:
            draft_times.append(e["t"] - drafts.pop(key))
    return {
        "mode": events[0]["mode"],
        "closed": bool(stamps("end")),
        "elapsed_s": round((stamps("end") or [events[-1]["t"]])[0] - events[0]["t"], 3),
        "first_dispatch_s": actions[0] if actions else None,
        "dispatches": len(actions),
        "long_gaps": stats([t for t in gaps if t > 1]),
        "observations": len(stamps("observe") or stamps("frame")),
        "cancelled": len(stamps("cancel")),
        "rejected": len(stamps("reject")) + len(stamps("discard")),
        "readback_fails": sum(
            e["event"] == "readback" and not e["matched"] for e in events
        ),
        "observe_to_first_token": stats(durations("observe", "first_token")),
        "ready_to_applied": stats(durations("ready", "applied")),
        "applied_to_feedback": stats(durations("applied", "feedback")),
        "residual_note_wait": stats(
            [e["wait_ms"] / 1000 for e in events if e["event"] == "evidence_join"]
        ),
        "verified_returns": sum(
            e.get("guarded") is True and e["event"] == "applied" for e in events
        ),
        "parent_mismatch": len(stamps("parent_mismatch")),
        "wait_commands": sum(
            e["event"] in ("applied", "action") and e.get("op") == "W" for e in events
        ),
        "loading_wait": stats(
            [e["cost_ms"] / 1000 for e in events if e["event"] == "loading_wait"]
        ),
        "loading_resolved": sum(
            e["event"] == "loading_wait" and e["resolved"] for e in events
        ),
        "page_actions": len(stamps("page")),
        "refresh": stats(
            [e["cost_ms"] / 1000 for e in events if e["event"] == "refresh" and e["ok"]]
        ),
        "refresh_timeouts": sum(
            e["event"] == "refresh" and not e["ok"] for e in events
        ),
        "calculations": len(stamps("calculation")),
        "resume_reserved": len(stamps("resume_reserved")),
        "resume_applied": len(stamps("resume_applied")),
        "resume_miss": len(stamps("resume_miss")),
        "revisit_hints": len(stamps("revisit")),
        "hedge_requests": len(stamps("hedge_start")),
        "hedge_backup_wins": sum(
            e["event"] == "hedge_winner" and e["backup"] for e in events
        ),
        "synthesis": events[0].get("synthesize", False),
        "unfinished_reviews": len(review_times),
        "draft_generation": stats(draft_times),
        "review_latency": stats(reviews),
        "review_missing": len(stamps("review_missing")),
        "evidence_images": [
            e["frames"] for e in events if e["event"] == "review_evidence"
        ],
        "answer_stream": stats(durations("answer_start", "finish")),
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("paths", nargs="+", type=Path)
    print(json.dumps([profile(p) for p in ap.parse_args().paths], indent=2))
