"""Summarize observed controller actions relative to the start of a WAV."""

import argparse
import csv
import itertools
import json
import math
import statistics
import wave
from pathlib import Path


def intervals(times):
    # Compute on actual dispatches only. The first late action is not a gap.
    gaps = sorted(round(b - a, 6) for a, b in itertools.pairwise(times))
    if gaps and gaps[0] < 0:
        raise ValueError("action timestamps are not chronological")
    return {
        "actions": len(times),
        "intervals": len(gaps),
        "median_s": round(statistics.median(gaps), 4) if gaps else None,
        "p90_nearest_rank_s": gaps[math.ceil(len(gaps) * 0.9) - 1] if gaps else None,
        "within_1_5_s": sum(t <= 1.5 for t in gaps),
    }


def summarize(events, duration, unit):
    times = [t for t in events if t >= 0]
    return {
        "unit": unit,
        "audio_s": duration,
        "first_s": times[0] if times else None,
        "last_s": times[-1] if times else None,
        "all": intervals(times),
        "after_audio": intervals([t for t in times if t >= duration]),
    }


def native(rows, duration):
    starts = [r["t"] for r in rows if r["kind"] == "ready"]
    if len(starts) != 1:
        raise ValueError("need one voice input per recording")
    dispatch = [r for r in rows if r["kind"] == "dispatch"]
    all_ops = [round(r["t"] - starts[0], 6) for r in dispatch]
    result = summarize(all_ops, duration, "native dispatch")
    result["touch_only"] = intervals(
        [
            t
            for t, r in zip(all_ops, dispatch)
            if t >= 0 and r["op"] in ("T", "D", "L", "S", "N", "P", "K")
        ]
    )
    usage = [r for r in rows if r["kind"] == "flash_usage"]
    result["reported_usage"] = {
        k: sum(r[k] for r in usage)
        if usage and all(r.get(k) is not None for r in usage)
        else None
        for k in ("tokens", "output", "cached")
    }
    result["requests"] = sum(r["kind"] == "send" for r in rows)
    result["usage_receipts"] = len(usage)
    return result


def pointer(rows, duration):
    inputs = [
        (float(r["voice_s"]), int(r["mac_x"]), int(r["mac_y"]))
        for r in rows
        if r["event"] == "down" and float(r["voice_s"]) >= 0
    ]
    result = summarize([t for t, _, _ in inputs], duration, "mouse down")
    groups = []
    for i, (t, x, y) in enumerate(inputs):
        if i:
            prev, px, py = inputs[i - 1]
            if round(t - prev, 6) < 0.65 and max(abs(px - x), abs(py - y)) < 8:
                continue
        groups.append(t)
    result["repeat_groups"] = intervals(groups)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audio", type=Path)
    parser.add_argument("trace", type=Path)
    args = parser.parse_args()
    with wave.open(str(args.audio)) as source:
        duration = source.getnframes() / source.getframerate()
    with args.trace.open(encoding="utf-8") as stream:
        if args.trace.suffix == ".csv":
            data = pointer(csv.DictReader(stream), duration)
        else:
            data = native([json.loads(line) for line in stream], duration)
    print(json.dumps(data, indent=2))


if __name__ == "__main__":
    main()
