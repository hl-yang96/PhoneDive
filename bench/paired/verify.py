"""Recompute the published paired-run arithmetic using only the standard library."""

import csv
import json
from itertools import pairwise
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parent


def check(row, evidence):
    items = evidence["items"]
    assert len(items) == {"date": 10, "rental": 12}[row["case"]]
    for score, seen, refs in items:
        assert 0 <= score <= seen <= 2 and (not seen or refs)
        assert all(0 <= t <= float(row["elapsed_s"]) for t in refs)
    score = round(sum(points for points, _, _ in items) * 50 / len(items), 1)
    assert score == float(row["completion"])
    times = evidence["actions"]
    assert len(times) == int(row["actions"])
    assert 0 <= times[0] < times[-1] <= float(row["elapsed_s"])
    gaps = [round(b - a, 3) for a, b in pairwise(times)]
    gap = round(median(gaps), 3)
    assert min(gaps) > 0 and gap == float(row["median_gap_s"])
    reads = int(row["cached_tokens"])
    writes = int(row["cache_write_tokens"])
    ordinary = int(row["input_tokens"]) - reads - writes
    output = int(row["output_tokens"])
    assert min(reads, writes, ordinary, output) >= 0
    assert ordinary + writes + reads + output == int(row["tokens"])
    cost = (ordinary + 0.05 * reads + 1.25 * writes + 5 * output) / 1_000_000
    assert abs(cost - float(row["usd"])) < 0.0000001
    bound = ">=" if row["receipts"] != row["requests"] else ""
    print(f"{row['id']:4} {score:5.1f}  {gap:.3f}s  {bound}\u0024{cost:.4f}")
    return score, gap, float(row["elapsed_s"]), cost


def main():
    if not __debug__:
        raise RuntimeError("Run without -O so verification is enabled")
    records = json.loads((ROOT / "checks.json").read_text(encoding="utf-8"))
    with (ROOT / "metrics.csv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(records) == len(rows) == 8
    for case in ("date", "rental"):
        group = [r for r in rows if r["case"] == case]
        assert len({r["hash"] for r in group}) == 1
        assert len({r["name"] for r in group}) == 4
    scores = {r["id"]: check(r, records[r["id"]]) for r in rows}
    assert scores.keys() == records.keys()
    pd, cli = scores["pd2"], scores["cd"]
    print(
        f"Cinema vs CLI: {cli[1] / pd[1]:.2f}x cadence, {cli[2] - pd[2]:.1f}s saved,"
        f" +{pd[0] - cli[0]:g} points, \u0024{pd[3] - cli[3]:.3f} extra"
    )
    for tag in ("fr2", "lr1"):
        print(
            f"Rental vs {tag}: {1 - scores['pr3'][3] / scores[tag][3]:.1%} lower estimate (partial)"
        )


if __name__ == "__main__":
    main()
