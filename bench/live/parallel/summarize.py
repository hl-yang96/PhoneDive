"""Audit a probe's numeric JSONL or the bundled set of receipt excerpts."""

import json
import statistics
import sys
from pathlib import Path


def summarize(mode, rows):
    if mode not in {"paired", "delta", "contrast"}:
        raise ValueError("choose paired, delta or contrast")
    pairs = {
        "paired": ("cold", "warm"),
        "delta": ("warm", "delta"),
        "contrast": ("full", "text", "small"),
    }[mode]
    blocks = {}
    for row in rows:
        if not row["quiet"]:
            raise ValueError("nonempty reply changes the comparison")
        kind = row["kind"]
        if kind in {"prime", "reprime"}:
            continue
        if kind not in pairs:
            raise ValueError("unexpected condition")
        block = (row["j"] - 3) // 3 if mode == "contrast" else row["block"]
        group = blocks.setdefault(block, {})
        if kind in group:
            raise ValueError("duplicate condition")
        if (kind == "cold") != (row["cached"] == 0):
            raise ValueError("cache state does not match intended condition")
        group[kind] = row
    if set(blocks) != set(range(6)) or any(
        set(b) != set(pairs) for b in blocks.values()
    ):
        raise ValueError("incomplete blocks")
    result = {}
    for kind in pairs:
        group = [b[kind] for b in blocks.values()]
        result[kind] = {
            "cached_pct": round(
                100 * sum(r["cached"] for r in group) / sum(r["inp"] for r in group), 2
            ),
            "uncached": [r["inp"] - r["cached"] for r in group],
            "median_s": statistics.median(r["done"] for r in group),
            "created_median_s": statistics.median(r["created"] for r in group),
        }
    for variant in pairs[1:]:
        diff = [b[pairs[0]]["done"] - b[variant]["done"] for b in blocks.values()]
        result[variant]["wins_over_" + pairs[0]] = sum(d > 0 for d in diff)
        result[variant]["median_s_saved_vs_" + pairs[0]] = round(
            statistics.median(diff), 5
        )
    return result


if __name__ == "__main__":
    if len(sys.argv) == 1:
        bundle = json.loads(Path(__file__).with_name("receipts.json").read_text())
        for name in ("contrast", "paired", "delta"):
            print(name, json.dumps(summarize(name, bundle[name])))
    elif len(sys.argv) == 3:
        with Path(sys.argv[2]).open() as f:
            print(json.dumps(summarize(sys.argv[1], map(json.loads, f)), indent=2))
    else:
        sys.exit("usage: summarize.py [contrast|paired|delta FILE.jsonl]")
