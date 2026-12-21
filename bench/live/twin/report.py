"""Offline recomputation. Timings never imply that an answer was correct."""

import json
from math import ceil
from pathlib import Path
from statistics import mean, median

HERE = Path(__file__).parent
OLD = ("b1", "b2r", "b3", "b4")
TWIN = ("f1", "f2r", "f3", "f4")


def summary(values):
    return (
        [
            round(v, 4)
            for v in (
                median(values),
                sorted(values)[ceil(0.95 * len(values)) - 1],
                mean(values),
            )
        ]
        if values
        else None
    )


def measure(runs, ids):
    rows = [runs[k] for k in ids]
    assert all(r[-1]["event"] == "end" and r[0]["event"] == "start" for r in rows)

    def subset(name):
        return [x for r in rows for x in r if x["event"] == name]

    def lag(start, finish, key):
        vals = []
        for r in rows:
            stamps = {}
            for e in r:
                if e["event"] == start:
                    stamps[e[key]] = e["t"]
                if e["event"] == finish and e.get(key) in stamps:
                    vals.append(e["t"] - stamps.pop(e[key]))
        return summary(vals)

    dur = sum(r[-1]["t"] for r in rows)
    sends = subset("send")
    result = {
        "elapsed": round(dur, 4),
        "mean_s": round(dur / len(ids), 4),
        "decoded_hz": round(sum(r[-1]["seq"] - r[0]["seq"] for r in rows) / dur, 4),
        "new_image_hz": round(sum(x["images"] for x in sends) / dur, 4)
        if sends
        else None,
        "first_token_hz": round(len(subset("first_token")) / dur, 4),
        "observe_first": lag("observe", "first_token", "epoch"),
        "send_delta": lag("send", "actor_delta", "request"),
        "send_receipt": lag("send", "usage", "request"),
        "planner_ready": lag("strategy_start", "strategy_ready", "revision"),
        "requests_with_hint": sum(x["planned"] for x in sends) if sends else None,
    }
    for name in (
        "applied",
        "cancel",
        "discard",
        "first_token",
        "actor_delta",
        "send",
        "preview_start",
        "preview_hit",
        "preview_review_accepted",
        "strategy_start",
        "strategy_stale",
        "resume_applied",
    ):
        result[name] = len(subset(name))
    for lane in ("actor", "strategy", "review"):
        receipts = [e for e in subset("usage") if e["lane"] == lane]
        if receipts:
            result[lane] = tokens(receipts)
    pages = []
    for r in rows:
        t = None
        for e in r:
            if e.get("op") not in ("N", "P"):
                continue
            if e["event"] == "dispatch":
                t = e["t"]
            if e["event"] == "applied" and t is not None:
                pages.append(e["t"] - t)
                t = None
    result["page_s"] = summary(pages)
    return result


def tokens(receipts):
    t, c, w, o = (
        sum(x[k] for x in receipts) for k in ("tokens", "cached", "writes", "output")
    )
    assert t >= c + w
    return {
        "receipts": len(receipts),
        "input": t,
        "cached": c,
        "write": w,
        "output": o,
        "hit_rate": round(c / t, 5),
        "usd_estimate": round((t - c - w + 0.05 * c + 1.25 * w + 5 * o) / 1e6, 6),
    }


def main():
    runs = json.loads((HERE / "events.json").read_text())
    frames = json.loads((HERE / "cache.json").read_text())
    for ids in [
        OLD,
        TWIN,
        ("s0", "s4"),
        ("s2", "s3"),
        ("p0",),
        ("p1",),
        *[(k,) for k in OLD + TWIN],
    ]:
        print(" ".join(ids), json.dumps(measure(runs, ids)))
    for n in (1, 3, 6):
        samples = [r for r in frames if r["n"] == n]
        assert len(samples) == 12
        print(
            n,
            tokens(samples),
            summary([s["first"] for s in samples]),
            mean(s["size"] for s in samples),
            sum(s["ok"] for s in samples),
        )
    print("wall ratio", measure(runs, OLD)["elapsed"] / measure(runs, TWIN)["elapsed"])
    for name in ("s2", "s3"):
        trace = runs[name]

        def stamp(kind, trace=trace):
            return next(
                x["t"] for x in trace if x["event"] == kind and x.get("request", 2) == 2
            )

        assert (
            stamp("send")
            < stamp("actor_delta")
            < stamp("readback")
            < stamp("review_start")
        )
        assert len([x for x in trace if x["event"] == "applied"]) == 1
    assert any(x["event"] == "strategy_stale" for x in runs["p1"])
    assert all(any(x["event"] == "review_pass" for x in runs[n]) for n in OLD + TWIN)


if __name__ == "__main__":
    main()
