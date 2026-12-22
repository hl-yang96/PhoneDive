"""Measure speech, inference and dispatch clocks separately. No transcript output."""

import argparse
import json
import math
import statistics
from collections import defaultdict
from itertools import pairwise
from pathlib import Path


def median_ms(samples):
    return round(statistics.median(samples) * 1000) if samples else None


def dispatch_timeline(rows):
    """Trace all gaps, including stalled model calls, speech and review.

    Bucket by timing only. An ASR revision in the gap does not establish
    that speech was the cause. Never write transcripts or action labels.
    """
    result = []
    gap = None
    start = 0.0
    for row in rows:
        kind = row["event"]
        if kind == "dispatch":
            if gap is not None:
                gap["gap_ms"] = round(1000 * (row["t"] - start))
                result.append(gap)
            start = row["t"]
            gap = {
                "at_ms": round(1000 * start),
                "asr": 0,
                "sends": 0,
                "waits": 0,
                "rejected": 0,
                "reviews": 0,
                "next_send_ms": None,
            }
        elif gap is not None:
            if kind in ("send", "home_send", "speech_preview"):
                gap["sends"] += 1
                if gap["next_send_ms"] is None:
                    gap["next_send_ms"] = round((row["t"] - start) * 1000)
            elif kind == "propose" and row.get("line", "").strip(" ;；") in ("W", "F"):
                gap["waits"] += 1
            elif kind in (
                "invalid_target",
                "not_dispatched",
                "target_refused",
                "speech_stale",
            ):
                gap["rejected"] += 1
            elif kind in ("speech_resumed", "wait_update_end"):
                # Absent on older traces. Only account for measured blocking,
                # never subtract speech duration or ASR cadence from raw gaps.
                key = "speech_wait_ms" if kind == "speech_resumed" else "update_wait_ms"
                gap[key] = gap.get(key, 0) + row["elapsed_ms"]
            elif kind == "review_start":
                gap["reviews"] += 1
            elif kind == "asr":
                gap["asr"] += 1
    return result


def launch_profile(rows, zero):
    """Report one launch, without retaining any transcript, app label or pixels."""
    stats = {"requests": 0, "waits": 0}
    choice = send = dispatch = None
    for row in rows:
        kind, t = row["event"], row["t"]
        if kind == "launch_catalog":
            stats["candidates"] = row["candidates"]
        elif kind == "home_send" and dispatch is None:
            send = t
            choice = None
            stats["requests"] += 1
        elif kind == "propose" and row.get("step") == -1 and send is not None:
            line = row.get("line", "").strip(" ;；")
            if line == "W":
                stats["waits"] += 1
            elif line.startswith("A "):
                choice = t
        elif kind == "dispatch" and row.get("op") == "A" and dispatch is None:
            dispatch = t
            stats["dispatch_ms"] = round(1000 * (t - zero))
            if choice is not None:
                stats["decision_ms"] = round(1000 * (choice - send))
                stats["pre_dispatch_ms"] = round(1000 * (t - choice))
        elif kind == "launch_blocked" and row.get("reason") == "system_permission":
            stats["blocked"] = "system_permission"
            stats["blocked_ms"] = round(1000 * (t - zero))
            break
        elif kind == "opened" and dispatch is not None:
            stats["opened_ms"] = round(1000 * (t - zero))
            stats["switch_ms"] = round(1000 * (t - dispatch))
            break
    return stats


def delivery_timeline(rows):
    """Use hand-off events, including repeated reviews and incomplete runs."""
    turn = result = None
    reviews = []
    for row in rows:
        t = row["t"]
        if row["event"] == "turn":
            turn, result, reviews = t, None, []
        elif row["event"] == "review_start" and turn is not None:
            reviews.append(t)
        elif row["event"] == "result":
            result = t
            break
    data = {"reviews_after_final": len(reviews)}
    if reviews:
        data["final_to_first_review_ms"] = round(1000 * (reviews[0] - turn))
        if result is not None:
            data["last_review_to_result_ms"] = round(1000 * (result - reviews[-1]))
            data["between_reviews_ms"] = round(1000 * (reviews[-1] - reviews[0]))
    return data


def profile(rows, *, timeline=False):
    def times(event):
        return [e["t"] for e in rows if e["event"] == event]

    def gaps(values):
        return [y - x for x, y in pairwise(values)]

    speech, final, result = map(times, ("speech", "turn", "result"))
    zero = speech[0] if speech else rows[0]["t"]
    asr = times("asr")
    actions = times("dispatch")
    intervals = gaps(actions)
    summary = {
        "speech_to_result_ms": median_ms([result[-1] - zero]) if result else None,
        "final_asr_to_result_ms": median_ms([result[-1] - final[-1]])
        if final and result
        else None,
        "dispatches": len(actions),
        "median_dispatch_gap_ms": median_ms(intervals),
        "under_2s": sum(x < 2 for x in intervals),
        "intervals": len(intervals),
        "max_gap_ms": round(max(intervals) * 1000) if intervals else None,
        "asr_events": len(asr),
        "asr_gap_ms": median_ms(gaps(asr)),
        "speech_stale": len(times("speech_stale")),
        "dispatch_vetoes": len(times("dispatch_veto")),
        "background_guides": len(times("plan_background")),
        "loading_wait_ms": sum(
            e["cost_ms"] for e in rows if e["event"] == "loading_wait"
        ),
    }
    stops = [
        r
        for r in rows
        if r["event"] in {"read_only_stop", "handoff_stop", "action_limit"}
    ]
    if stops:
        stop = stops[0]
        summary["stop_event"] = stop["event"]
        if final and stop["t"] < final[-1]:
            summary["stop_to_final_ms"] = round((final[-1] - stop["t"]) * 1000)
    if previews := times("speech_preview"):
        accepted = [r for r in rows if r["event"] == "preview_accepted"]
        summary["speech_overlap"] = {
            "attempts": len(previews),
            "accepted": len(accepted),
            "dropped": len(times("preview_dropped")),
            "action_proposals": sum(r["op"] in ("T", "N", "P", "B") for r in accepted),
            "median_overlap_ms": round(
                statistics.median(r["overlap_ms"] for r in accepted)
            )
            if accepted
            else None,
        }
    if times("incomplete"):
        summary["incomplete"] = True
    if times("launch_catalog"):
        summary["launch"] = launch_profile(rows, zero)
    summary["idle_image_reuses"] = len(times("idle_image_reuse"))
    summary["review_refreshes"] = len(times("review_refresh"))
    if timeline:
        summary["dispatch_timeline"] = dispatch_timeline(rows)
        summary["delivery"] = delivery_timeline(rows)
    for lane in ("actor", "planner"):
        uploaded = 0
        sent = {}
        first = {}
        costs = []
        stamps = []
        revision_age = []
        phase = "unknown"
        last_cut = 0
        cut = None
        contexts = {}
        for e in rows:
            t = e["t"]
            if e["event"] == "voice_context" and e["lane"] == lane:
                boundary = e.get("archived")
                cut = None if boundary is None else boundary != last_cut
                if boundary is not None:
                    last_cut = boundary
                stamps.append(t)
                uploaded += e.get("image_bytes", 0)
                rev = e.get("revision")
                if rev and rev <= len(asr):
                    revision_age.append(t - asr[rev - 1])
            if lane == "planner" and e["event"] == "plan_send":
                phase = "review" if e.get("final") else "background"
            r = e.get("request")
            if r is None or (r < 0) != (lane == "planner"):
                continue
            if e["event"] == "flash_request":
                if lane == "actor":
                    phase = "launch" if r == 0 else "in_app"
                contexts[r] = (phase, cut)
                sent[r] = t
                first.pop(r, None)
            elif e["event"] == "flash_first_delta" and r in sent:
                first[r] = t - sent[r]
            elif e["event"] == "flash_usage" and r in first:
                costs.append(
                    (
                        sent[r] - zero,
                        first[r],
                        t - sent[r],
                        e["tokens"],
                        e.get("cached") or 0,
                        *contexts[r],
                    )
                )

        def summarize(samples):
            tokens = sum(x[3] for x in samples)
            return {
                "n": len(samples),
                "first_ms": median_ms([x[1] for x in samples]),
                "full_ms": median_ms([x[2] for x in samples]),
                "input_tokens": tokens,
                "cache_pct": round(100 * sum(x[4] for x in samples) / tokens, 1)
                if tokens
                else None,
            }

        summary[lane] = dict(
            image_url_bytes=uploaded,
            send_gap_ms=median_ms(gaps(stamps)),
            last_revision_age_ms=median_ms(revision_age),
            **summarize(costs),
            first_15s=summarize([x for x in costs if x[0] < 15]),
            after_60s=summarize([x for x in costs if x[0] >= 60]),
        )
        if timeline:
            # Terminal responses often generate much more text. Do not
            # attribute them or launcher selection to an older context.
            slices = defaultdict(list)
            for sample in costs:
                elapsed, _, _, _, _, role, moved = sample
                slices[role].append(sample)
                if role in ("in_app", "background"):
                    start = 20 * int(elapsed // 20)
                    slices[f"seconds_{start}_{start + 20}"].append(sample)
                    if moved is not None:
                        slices["window_shift" if moved else "window_stable"].append(
                            sample
                        )
            summary[lane]["breakdown"] = {
                name: {
                    **summarize(group),
                    "p90_full_ms": round(
                        1000
                        * sorted(x[2] for x in group)[math.ceil(len(group) * 0.9) - 1]
                    ),
                }
                for name, group in slices.items()
            }
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("traces", type=Path, nargs="+")
    parser.add_argument(
        "--timeline",
        action="store_true",
        help="Include each dispatch gap with observation and model counts",
    )
    args = parser.parse_args()
    for path in args.traces:
        with path.open() as f:
            print(
                json.dumps(
                    profile(
                        [json.loads(line) for line in f if line.strip()],
                        timeline=args.timeline,
                    )
                )
            )
