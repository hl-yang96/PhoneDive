"""Enumerate book-club choices from post-run, independent transcriptions."""

import argparse
import json
from decimal import Decimal
from itertools import combinations
from pathlib import Path


def solve(rows):
    if len(rows) != 10:
        raise ValueError("ten ranks required")
    choices = []
    for i, (author, pages, price) in enumerate(rows, 1):
        if not author or pages is None or price is None:
            continue
        price = Decimal(str(price))
        if not price.is_finite() or price <= 0 or type(pages) is not int or pages <= 0:
            raise ValueError("bad transcription")
        choices.append((i, author, pages, price))
    pairs = []
    for (i, a, m, p), (j, b, n, q) in combinations(choices, 2):
        cost = 2 * (p + q)
        if cost > 300 or a == b:
            continue
        pairs.append(
            {
                "ranks": [i, j],
                "pages": m + n,
                "cost": str(cost),
                "balance": str(300 - cost),
            }
        )
    return sorted(pairs, key=lambda x: (-x["pages"], Decimal(x["cost"])))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("path", type=Path)
    print(json.dumps(solve(json.loads(ap.parse_args().path.read_text()))))
