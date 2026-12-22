"""Numeric-only report for one uninterrupted DeepSeek, pages-only run."""

import json
import sys
from pathlib import Path
from statistics import median

if __package__:
    from .provider_report import ms, summarize
else:
    from provider_report import ms, summarize


def analyze(events):
    header = events[0]
    if not (
        not any(r["event"] == "turn" for r in events)
        and header.get("pages_only")
        and header.get("model") == header.get("planner") == "deepseek-flash"
    ):
        raise ValueError("expected a DeepSeek list run")
    report = summarize(events)

    def rows(kind):
        return [r for r in events if r["event"] == kind]

    def middle(values):
        return ms(median(values)) if values else None

    starts = {r["request"]: r["seq"] for r in rows("preview_start")}
    selected = {r["seq"]: r["t"] for r in rows("frame_selected")}
    sent = {
        r["request"]: r["t"] for r in rows("flash_request") if r["request"] in starts
    }
    used = {r["request"] for r in rows("preview_hit")} & sent.keys()
    lag = [s - selected[starts[i]] for i, s in sent.items()]
    review = rows("review_start")
    first = rows("synthesis_first_delta")
    # Match by action interval, never assign late sends to a later page.
    dispatch = [r["t"] for r in rows("dispatch") if r["op"] in ("N", "P")]
    if len(dispatch) != len(report["dispatch_ms"]):
        raise ValueError("unexpected non-page gesture")
    boundaries = dispatch + [events[-1]["t"]]
    before = {key: 0 for key in ("page", "applied", "feedback")}
    for i in used:
        t = selected[starts[i]]
        for a, b in zip(dispatch, boundaries[1:]):
            if a <= t < b:
                for key in before:
                    if any(sent[i] < r["t"] < b for r in rows(key)):
                        before[key] += 1
                break
    reported = report["reported_input"]
    cached = report["reported_cached"]
    output = report["reported_output"]
    cost = ((reported - cached) * 0.30 + cached * 0.006 + output * 1.20) / 1e6
    return dict(
        **report,
        delivered=bool(rows("review_pass") and rows("finish")),
        stalls=sum(e["stuck"] > 0 for e in rows("motion")),
        preview_requests=len(sent),
        reused=len(used),
        stale_before_send=len(rows("candidate_stale")),
        selected_to_request_ms=middle(lag),
        used_sent_before=before,
        request_to_first_delta_ms=middle(
            [
                r["t"]
                - next(
                    s["t"]
                    for s in rows("flash_request")
                    if s["request"] == r["request"]
                )
                for r in rows("flash_first_delta")
            ]
        ),
        review_attempts=len(review),
        first_review_to_end_ms=ms(events[-1]["t"] - review[0]["t"]) if review else None,
        review_to_text_ms=ms(first[-1]["t"] - review[-1]["t"])
        if first and review and first[-1]["t"] >= review[-1]["t"]
        else None,
        review_to_end_ms=ms(events[-1]["t"] - review[-1]["t"]) if review else None,
        estimated_peak_usd_reported_only=round(cost, 6),
    )


if __name__ == "__main__":
    data = {}
    for source in sys.argv[1:]:
        with Path(source, "trace.jsonl").open(encoding="utf-8") as f:
            data[Path(source).name] = analyze(list(map(json.loads, f)))
    print(json.dumps(data, indent=2))
