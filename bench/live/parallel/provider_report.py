"""Summarize local catalog or LiveSession trace.jsonl files, excluding content."""

import itertools
import json
import statistics
import sys
from pathlib import Path


def ms(t):
    return round(t * 1000)


def summarize(events):
    def times(kind):
        return [e["t"] for e in events if e["event"] == kind]

    if not events or events[-1]["event"] != "end":
        raise ValueError("trace did not close")
    turns = times("turn")
    receipts = [e for e in events if e["event"] in ("usage", "flash_usage")]
    requests = sum(
        len(times(k))
        for k in (
            "api_http_request",
            "api_socket_request",
            "deepseek_request",
            "flash_request",
        )
    )
    taps = [
        e["t"]
        for e in events
        if e["event"] == "dispatch"
        and e["op"] != "W"
        and (not turns or e["t"] >= turns[-1])
    ]
    gaps = [b - a for a, b in itertools.pairwise(taps)]
    row = {
        "end_ms": ms(events[-1]["t"]),
        "dispatch_ms": list(map(ms, taps)),
        "median_gap_ms": ms(statistics.median(gaps)) if gaps else None,
        "requests": requests,
        "receipts": len(receipts),
        "reported_input": sum(r["tokens"] for r in receipts),
        "reported_cached": sum(r["cached"] or 0 for r in receipts),
        "reported_output": sum(r["output"] for r in receipts),
    }
    if turns:
        speech = times("speech")
        holds = times("speech_hold")
        results = times("result")
        if len(turns) != 2 or len(speech) != 2 or len(results) != 2:
            raise ValueError("expected a completed two-turn recording")
        row.update(
            speech_ms=list(map(ms, speech)),
            asr_final_ms=list(map(ms, turns)),
            hold_delay_ms=ms(holds[-1] - speech[-1]) if holds else None,
            last_result_ms=ms(results[-1]),
            first_action_after_asr_ms=ms(taps[0] - turns[-1]) if taps else None,
            result_after_asr_ms=ms(results[-1] - turns[-1]),
        )
    return row


if __name__ == "__main__":
    data = {}
    for source in sys.argv[1:]:
        with Path(source, "trace.jsonl").open(encoding="utf-8") as f:
            data[Path(source).name] = summarize(list(map(json.loads, f)))
    print(json.dumps(data, indent=2))
