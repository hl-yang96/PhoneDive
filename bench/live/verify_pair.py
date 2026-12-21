"""Offline double-feature answer key. Feed independently transcribed evidence after the run."""

import argparse
import json
from decimal import Decimal
from itertools import combinations
from pathlib import Path


def solve(rows, *, start=19 * 60, end=23 * 60 + 30, gap=15):
    if len(rows) != 8 or any(len(row) != 2 for row in rows):
        raise ValueError("expected eight [score, minutes] pairs in rank order")
    choices = []
    for rank, (score, minutes) in enumerate(rows, 1):
        if score is None or minutes is None:
            continue
        value = Decimal(str(score))
        if not 0 <= value <= 10 or type(minutes) is not int or minutes < 1:
            raise ValueError("invalid film evidence")
        choices.append((rank, value, minutes))
    options = []

    def clock(t):
        return f"{t // 60:02}:{t % 60:02}"

    for (i, a, m), (j, b, n) in combinations(choices, 2):
        total = m + gap + n
        if start + total <= end:
            options.append(
                {
                    "ranks": [i, j],
                    "sum": str(a + b),
                    "minutes": total,
                    "times": [
                        clock(start),
                        clock(start + m),
                        clock(start + m + gap),
                        clock(start + total),
                    ],
                }
            )
    return sorted(options, key=lambda x: (-Decimal(x["sum"]), x["minutes"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("transcription", type=Path)
    print(json.dumps(solve(json.loads(parser.parse_args().transcription.read_text()))))
