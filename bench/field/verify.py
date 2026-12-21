"""Verify public aggregates without access to account data or a device."""

import csv
import hashlib
import json
from itertools import combinations, pairwise
from pathlib import Path
from statistics import mean, median

ROOT = Path(__file__).resolve().parent


def check_lists():
    series = json.loads((ROOT / "lists.json").read_text(encoding="utf8"))
    tasks = json.loads((ROOT.parent / "live/cases.json").read_text(encoding="utf8"))
    assert (
        series["brief"]
        == hashlib.sha256(tasks["double_feature"]["task"].encode()).hexdigest()
    )
    rows = series["rows"]
    assert len(rows) == 8
    pairs = []
    for a, b in combinations(range(8), 2):
        total = rows[a][1] + 15 + rows[b][1]
        if total <= 270:
            pairs.append((-round(10 * (rows[a][0] + rows[b][0])), total, a + 1, b + 1))
    assert sorted(pairs)[:2] == [(-170, 238, 1, 3), (-169, 192, 3, 5)]
    for name, r in series["runs"].items():
        stamps = [t for t, op in r["actions"] if op in "TBWNP"]
        assert len(stamps) == len(r["actions"])
        assert 0 < stamps[0] < stamps[-1] < r["seconds"]
        gaps = [round(b - a, 3) for a, b in pairwise(stamps)]
        assert min(gaps) > 0
        assert abs(sum(r["stage_s"].values()) - (stamps[-1] - stamps[0])) < 0.005
        assert r["marks"] == [6] * 8 + [4] and len(r["sheets"]) == 8
        assert all(0 < a < b < r["seconds"] for a, b in pairwise(r["sheets"]))
        i, c, w, o = r["usage"]
        assert (
            min(i - c - w, c, w, o) >= 0
            and 0 < r["actor"] <= r["receipts"] <= r["requests"]
        )
        bound = "" if r["receipts"] == r["requests"] else "≥"
        under = sum(x < 2 for x in gaps)
        cost = (i - 0.95 * c + 0.25 * w + 5 * o) / 1e6
        print(
            name,
            r["seconds"],
            "median",
            round(median(gaps), 3),
            "under 2s",
            under,
            len(gaps),
            "actor",
            r["actor"],
            "USD",
            bound,
            round(cost, 6),
        )
        if name == "dou_evidence":
            assert under == 26 and round(median(gaps), 3) == 1.155
        if name == "dou_pointer":
            assert under == 24 and round(median(gaps), 4) == 1.1435


def main():
    check_lists()
    with (ROOT.parent / "paired" / "metrics.csv").open(encoding="utf8") as old:
        reference = {r["case"]: r["hash"] for r in csv.DictReader(old)}
    runs = json.loads((ROOT / "runs.json").read_text(encoding="utf8"))
    print("trial             points    sec   n    gap   tokens   est USD   receipts")
    scores = {}
    for key, r in runs.items():
        assert r["brief"] == reference[r["task"]]
        points = r["points"]
        assert len(points) == {"date": 10, "rental": 12}[r["task"]]
        assert all(n in (0, 1, 2) for n in points)
        score = 50 * sum(points) / len(points)
        scores[key] = score
        actions = r["actions"]
        elapsed = r["seconds"]
        gaps = [round(b[0] - a[0], 3) for a, b in pairwise(actions)]
        assert 0 < min(gaps) and 0 <= actions[0][0] < actions[-1][0] <= elapsed
        assert all(0 <= t <= elapsed for t in r["anchors_s"])
        assert all(op in set("TBNPAIWD") for _, op in actions)
        i, c, w, o = r["usage"]
        assert min(i - c - w, c, w, o) >= 0
        lanes = r["lanes"]
        assert [sum(series) for series in zip(*lanes.values(), strict=True)] == [
            r["receipts"],
            i,
            c,
            w,
            o,
        ]
        for count, total, hits, written, output in lanes.values():
            assert count > 0 and total >= hits + written >= 0 and output >= 0
        if key == "date_ready":
            assert round(c / i * 100, 2) == 83.58
            assert round(median(gaps), 3) == 2.287
            print(
                f"  gap mean {mean(gaps):.3f}s, under 2s {sum(v < 2 for v in gaps)}/{len(gaps)}"
            )
            for name, (count, total, hits, _, _) in lanes.items():
                print(
                    f"  {name} {count} receipts, cache {hits}/{total} = {hits / total:.2%}"
                )
        usd = (i - c - w + 0.05 * c + 1.25 * w + 5 * o) / 1e6
        assert 0 < r["receipts"] <= r["requests"]
        bound = " " if r["receipts"] == r["requests"] else "≥"
        print(
            f"{key:16} {score:6.1f} {elapsed:7.2f} {len(actions):3} {median(gaps):6.3f} {bound}{i + o:7} {bound}{usd:8.5f} {r['receipts']:4}/{r['requests']}"
        )
    release = runs["date_release"]
    assert scores["date_release"] == 95
    assert release["requests"] == release["receipts"] == 52
    assert runs["date_stage"]["events"]["staged_scan_miss"] == 51
    assert not runs["date_stage"]["events"].get("staged_scan_hit")
    sky = json.loads((ROOT / "mirror.json").read_text(encoding="utf8"))
    assert sky["brief"] == reference["date"]
    assert round(sky["inactive"] - sky["active"], 3) == sky["duration"]
    assert all(0 < t <= sky["duration"] for t in sky["frames_s"])
    assert sky["state"] == "done" and sky["reason"] == "success"
    assert len(sky["points"]) == 10 and all(v in (0, 1, 2) for v in sky["points"])
    assert 5 * sum(sky["points"]) == sky["score"]
    print("Skydive active interval", sky["duration"], "s. Score", sky["score"])
    with (ROOT.parent / "paired" / "metrics.csv").open(encoding="utf8") as old:
        rows = {r["id"]: r for r in csv.DictReader(old)}
    run = runs["date_ready"]
    assert run["receipts"] == run["requests"]
    for key in ("pd2", "cd", "fd5", "ld1", "date_control"):
        baseline = (
            float(rows[key]["elapsed_s"]) if key in rows else runs[key]["seconds"]
        )
        saved_release = 100 * (1 - release["seconds"] / baseline)
        print(f"date_release vs {key} elapsed reduction {saved_release:.1f}%")
        saved = 100 * (1 - run["seconds"] / baseline)
        print(f"date_ready vs {key} elapsed reduction {saved:.1f}%")
    for key in ("cd", "fd5", "ld1"):
        row = rows[key]
        print(
            key,
            "recorded cached share",
            f"{int(row['cached_tokens']) / int(row['input_tokens']):.2%}",
        )
    assert scores["date_ready"] == 100 and sky["score"] == 95
    assert round(run["seconds"], 1) == 163.7 and round(sky["duration"], 1) == 203.6


if __name__ == "__main__":
    main()
