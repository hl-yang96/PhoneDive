"""Rebuild the movie-date timing audit from public, numeric-only event extracts."""

import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median


def audit(rows):
    times = Counter()
    epochs = defaultdict(dict)
    actions = Counter()
    apps = Counter()
    requests = {}
    waits = defaultdict(list)
    leads = []
    app = None
    for e in rows:
        key = e["event"]
        t = e["t"]
        if key == "observation":
            app = e["app"]
        if key in ("action", "applied"):
            actions[e["op"]] += 1
            apps[app] += 1
        if "epoch" in e:
            group = epochs[e["epoch"]]
            if key in group:
                raise ValueError("unexpected repeated stage")
            group[key] = t
        if key == "send":
            requests[e["request"]] = e
        if key == "actor_delta":
            sent = requests[e["request"]]
            waits[sent["replay"]].append(t - sent["t"])
        if key == "preview_hit":
            leads.append(e["lead_ms"])
    last = 0
    for group in epochs.values():
        start, end = group["observe"], group["closed"]
        assert last <= start <= end
        last = end
        if "review_start" in group:
            times["review"] += end - group["review_start"]
            end = group["review_start"]
        elif "applied" not in group:
            cause = next(
                (
                    k
                    for k in ("cancel", "discard", "reobserve", "repeat_block")
                    if k in group
                ),
                "other",
            )
            times[cause] += end - start
            continue
        first = group["first_token"]
        ready = group["ready"]
        applied = group.get("applied", end)
        assert start <= first <= ready <= applied <= end
        times["observe_to_first"] += first - start
        times["first_to_ready"] += ready - first
        times["ready_to_apply_or_review"] += applied - ready
        times["after_apply"] += end - applied
    assert rows[-1]["event"] == "end"
    elapsed = rows[-1]["t"]
    if epochs:
        times["outside_epochs"] = elapsed - sum(times.values())
    return dict(
        seconds=elapsed,
        steps=sum(actions.values()),
        ops=dict(actions),
        by_app=dict(apps),
        stages={k: round(t, 4) for k, t in times.items()},
        sends=len(requests),
        replayed_images=sum(r["replay"] for r in requests.values()),
        successful_deltas_by_replay={
            k: [len(v), round(median(v), 3)] for k, v in waits.items()
        },
        previews=sum(e["event"] == "preview_start" for e in rows),
        hits=len(leads),
        lead_ms=sum(leads),
    )


if __name__ == "__main__":
    for name, events in json.loads(
        Path(__file__).with_name("date-timings.json").read_text()
    ).items():
        print(name, json.dumps(audit(events), indent=2))
