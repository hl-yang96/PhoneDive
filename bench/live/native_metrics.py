"""Offline metrics for native replay logs. Never export transcripts or screenshots."""

import argparse
import json
from itertools import pairwise
from pathlib import Path
from statistics import median


def ms(samples):
    return round(1000 * median(samples)) if samples else None


def inference(rows):
    sends = {e["request"]: e for e in rows if e["kind"] == "send"}
    first = {}
    proposed = {}
    dispatched = {}
    usage = {}
    for e in rows:
        key = e.get("request")
        if key not in sends:
            continue
        if e["kind"] in ("openai_first_delta", "flash_first_delta"):
            first.setdefault(key, e["t"])
        if e["kind"] == "proposal":
            proposed.setdefault(key, e["t"])
        if e["kind"] == "dispatch":
            dispatched.setdefault(key, e["t"])
        if e["kind"] in ("openai_usage", "flash_usage"):
            usage[key] = e

    def group(keys):
        done = [k for k in keys if k in usage]
        deltas = [first[k] - sends[k]["t"] for k in keys if k in first]
        inputs = [
            usage[k]["tokens"] for k in done if usage[k].get("tokens") is not None
        ]
        known = [
            usage[k]
            for k in done
            if usage[k].get("cached") is not None and usage[k].get("tokens")
        ]
        total = sum(e["tokens"] for e in known)
        decisions = [proposed[k] - sends[k]["t"] for k in keys if k in proposed]
        overlap = [usage[k]["t"] - dispatched[k] for k in done if k in dispatched]
        early = [dt for dt in overlap if dt > 0]
        return {
            "sent": len(keys),
            "reported": len(done),
            "proposal_n": len(decisions),
            "proposal_ms": ms(decisions),
            "dispatch_with_usage_n": len(overlap),
            "dispatch_before_usage_n": len(early),
            "dispatch_before_usage_ms": ms(early),
            "first_n": len(deltas),
            "first_ms": ms(deltas),
            "full_ms": ms([usage[k]["t"] - sends[k]["t"] for k in done]),
            "input_median": median(inputs) if inputs else None,
            "input_max": max(inputs, default=None),
            "cache_n": len(known),
            "cache_pct": round(100 * sum(e["cached"] for e in known) / total, 2)
            if total
            else None,
        }

    return {
        lane: group([k for k, e in sends.items() if e.get("lane") == lane])
        for lane in ("actor", "planner", "review", "memory")
    } | {"all": group(list(sends))}


def action_intervals(rows):
    """Attribute only matched actor requests between adjacent dispatches.

    An extra request may represent user speech, a load or a rejected gesture.
    Do not interpret its entire interval as controller overhead.
    """
    positions = [i for i, e in enumerate(rows) if e["kind"] == "dispatch"]
    single, multi = [], []
    for a, b in pairwise(positions):
        segment = rows[a + 1 : b]
        sends = [e for e in segment if e["kind"] == "send" and e.get("lane") == "actor"]
        key = rows[b].get("request")
        if key is None or not any(e.get("request") == key for e in sends):
            continue
        start, end = rows[a]["t"], rows[b]["t"]
        if len(sends) > 1:
            multi.append(end - start)
            continue
        sent = sends[0]["t"]
        prop = next(
            (
                e["t"]
                for e in segment
                if e["kind"] == "proposal" and e.get("request") == key
            ),
            None,
        )
        if prop is not None and start <= sent <= prop <= end:
            single.append((end - start, sent - start, prop - sent, end - prop))
    return {
        "single_n": len(single),
        "single_ms": ms([x[0] for x in single]),
        "before_send_ms": ms([x[1] for x in single]),
        "send_to_proposal_ms": ms([x[2] for x in single]),
        "proposal_to_dispatch_ms": ms([x[3] for x in single]),
        "multi_n": len(multi),
        "multi_ms": ms(multi),
        "unmatched_n": max(0, len(positions) - 1) - len(single) - len(multi),
    }


def profile(rows):
    starts = [i for i, e in enumerate(rows) if e["kind"] == "start"]
    if not starts:
        raise ValueError("No replay start marker")
    cases = []
    for start, limit in zip(starts, starts[1:] + [len(rows)]):
        events = rows[start:limit]
        t = events[0]["t"]
        audio = next((r["t"] for r in events if r["kind"] == "audio_end"), None)
        stop = next(
            (
                i
                for i, r in enumerate(events)
                if audio is not None
                and r["t"] >= audio
                and r["kind"] in ("answer", "question")
            ),
            None,
        )
        if stop is not None:
            late = [
                e
                for e in events[stop + 1 :]
                if e["kind"] in ("openai_usage", "flash_usage")
            ]
            events = events[: stop + 1]
        else:
            late = []
        actions = [e["t"] for e in events if e["kind"] == "dispatch"]
        speech = [e["t"] for e in events if e["kind"] == "asr"]
        gaps = [b - a for a, b in pairwise(actions)]
        quiet = [
            b - a for a, b in pairwise(actions) if not any(a < x <= b for x in speech)
        ]
        post = [b - a for a, b in pairwise(actions) if audio is not None and a >= audio]
        cases.append(
            {
                "outcome": events[-1]["kind"] if stop is not None else "unfinished",
                "elapsed_ms": ms([events[-1]["t"] - t]) if stop is not None else None,
                "dispatches": len(actions),
                "gap_ms": ms(gaps),
                "intervals": action_intervals(events),
                "unchanged_asr_n": len(quiet),
                "unchanged_asr_ms": ms(quiet),
                "post_audio_n": len(post),
                "post_audio_ms": ms(post),
                "post_audio_within_1500": sum(g <= 1.5 for g in post),
                "last_to_reply_ms": ms([events[-1]["t"] - actions[-1]])
                if actions and stop is not None
                else None,
                "inference": inference(events + late),
            }
        )
    return cases


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    with parser.parse_args().trace.open() as f:
        print(
            json.dumps(
                profile([json.loads(line) for line in f if line.strip()]), indent=2
            )
        )
