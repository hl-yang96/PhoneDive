"""Measure speech, inference and dispatch clocks separately. No transcript output."""

import argparse
import json
import statistics
from itertools import pairwise
from pathlib import Path


def median_ms(samples):
    return round(statistics.median(samples) * 1000) if samples else None


def profile(rows):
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
    for lane in ("actor", "planner"):
        sent = {}
        first = {}
        costs = []
        stamps = []
        revision_age = []
        for e in rows:
            t = e["t"]
            if e["event"] == "voice_context" and e["lane"] == lane:
                stamps.append(t)
                rev = e.get("revision")
                if rev and rev <= len(asr):
                    revision_age.append(t - asr[rev - 1])
            r = e.get("request")
            if r is None or (r < 0) != (lane == "planner"):
                continue
            if e["event"] == "flash_request":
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
            send_gap_ms=median_ms(gaps(stamps)),
            last_revision_age_ms=median_ms(revision_age),
            **summarize(costs),
            first_15s=summarize([x for x in costs if x[0] < 15]),
            after_60s=summarize([x for x in costs if x[0] >= 60]),
        )
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("traces", type=Path, nargs="+")
    for path in parser.parse_args().traces:
        with path.open() as f:
            print(json.dumps(profile([json.loads(line) for line in f if line.strip()])))
