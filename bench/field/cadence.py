"""Recompute cadence and replay diagnostics from redacted events. No device or API."""

import json
from collections import Counter
from itertools import pairwise
from math import ceil
from pathlib import Path
from statistics import mean, median

ROOT = Path(__file__).parent


def gaps(seq):
    return [round(b - a, 5) for a, b in pairwise(seq)]


def describe(times):
    values = gaps(times)
    if not values:
        return "n/a"
    assert min(values) > 0
    return (
        len(times),
        round(median(values), 4),
        round(mean(values), 4),
        sorted(values)[ceil(0.9 * len(values)) - 1],
        sum(t < 2 for t in values),
    )


def price(row):
    i, c, w, o = row
    return (i - 0.95 * c + 0.25 * w + 5 * o) / 1e6


def verify():
    data = json.loads((ROOT / "cadence.json").read_text())
    runs = json.loads((ROOT / "runs.json").read_text())
    old = json.loads((ROOT.parent / "paired/checks.json").read_text())
    mirror = json.loads((ROOT / "mirror.json").read_text())
    print("samples, median, mean, p90, gaps under 2s")
    for name, group in data["cinema"].items():
        actions = group["operations"]
        proposals = [t for t, _ in group["proposals"]]
        if name == "date_ready":
            assert actions == runs[name]["actions"]
        elif name == "sky":
            assert not actions and len(proposals) == 127
            assert abs(proposals[-1] - (mirror["inactive"] - mirror["active"])) < 0.0001
        else:
            assert [t for t, _ in actions] == old[name]["actions"]
        nonwait = [(t, k) for t, k in actions if k != "W"]
        print(
            name,
            "command",
            describe(proposals),
            "nonwait",
            describe([t for t, k in nonwait]),
        )
        for op in ("T", "N"):
            pairs = [
                round(b - a, 5) for (a, x), (b, y) in pairwise(nonwait) if x == y == op
            ]
            if pairs:
                print(op, len(pairs), median(pairs))
        print("video", {h: describe(ts) for h, ts in group["visual"].items()})
    previews = data["date_control_previews"]
    print(
        "preview",
        Counter(p[3] for p in previews),
        sum(p[4] or 0 for p in previews),
        "ms",
    )
    assert all(p[5] == "discard" for p in previews if p[3] == "review_only")
    assert set(data["withdrawals"]) == set(runs)
    drift = {}
    for name, group in data["withdrawals"].items():
        for row in group["drift"]:
            number, _, send, stop, delta, receipt, again, transport, usage, kind = row
            assert 0 < send < stop <= runs[name]["seconds"]
            assert (name, number) not in drift and number <= group["sent"]
            assert not delta or delta >= stop
            assert not receipt or receipt >= stop
            assert not again or stop < again <= transport
            assert (usage is None) == (receipt is None)
            assert kind in ("http", "socket", None)
            drift[name, number] = row
    print("sent", sum(v["sent"] for v in data["withdrawals"].values()))
    for name in ("date_ready", "date_release", "rental_spec", "all"):
        rows = [r for (task, _), r in drift.items() if name in ("all", task)]
        comparable = [r for r in rows if r[4] and r[7]]
        lead = [r[4] - r[7] for r in comparable if r[4] > r[7]]
        costs = [price(r[8]) for r in rows if r[8]]
        print(
            name,
            len(rows),
            Counter(x[1] for x in rows),
            "cancel p50",
            median(r[3] - r[2] for r in rows),
            "earlier",
            len(lead),
            "of",
            len(comparable),
            round(sum(lead), 4),
            "s",
            len(costs),
            "receipts",
            round(sum(costs), 6),
            "USD",
        )
    wait = [r[7] - r[6] for r in drift.values() if r[9] == "http"]
    print("HTTP after cancellation", len(wait), median(wait), sum(wait))
    for shift in (-0.067, 0, 0.067):
        samples = [r for r in data["sampling"] if r[2] == shift]
        assert len({(r[0], r[1]) for r in samples}) == len(samples) == 189
        for n, req, _, _, _, lag, _ in samples:
            event = drift.get((n, req))
            assert lag == (round(event[3] - event[2], 4) if event else None)
        for timeout in (15, 30, 50):
            for restrict in (False, True):
                selected = [
                    r
                    for r in samples
                    if not restrict
                    or (r[3] < 0.005 * 187 * 144 and r[4] > 0.98 * 187 * 144)
                ]
                flagged = [r for r in selected if r[6] is not None and r[6] <= timeout]
                overlap = [r for r in flagged if r[5]]
                penalty = (
                    sum(
                        min(timeout, r[6] if r[6] is not None else timeout)
                        for r in selected
                        if not r[5]
                    )
                    / 100
                )
                cost = sum(
                    price(drift[r[0], r[1]][8]) for r in overlap if drift[r[0], r[1]][8]
                )
                print(
                    shift,
                    timeout * 10,
                    "ms",
                    "sparse" if restrict else "all",
                    len(selected),
                    len(overlap),
                    "overlap",
                    len(flagged) - len(overlap),
                    "extra",
                    round(penalty, 3),
                    "s on non-cancelled",
                    round(cost, 5),
                    "USD observed",
                )


if __name__ == "__main__":
    verify()
