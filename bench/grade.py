"""Independent exhaustive grader. Uses the seed only after agent exit."""

import itertools
import json
import sys
from pathlib import Path

from scenario import data


def grade(path, seed):
    out, ret = data(seed)
    candidates = []
    for a, b in itertools.product(out, ret):
        if a[-1] + b[-1] or not (8 < a[4] < 17 and b[4] > 13) or a[3] != b[3]:
            continue
        candidates.append([2 * (a[1] + a[2] + b[1] + b[2]), a[0], b[0]])
    expected = sorted(candidates)[:3]
    answer = json.loads((path / "answer.json").read_text())
    rows = answer["rows"]
    bad = [
        (r, rows[str(r[0])])
        for r in out + ret
        if str(r[0]) in rows and rows[str(r[0])] != list(r)
    ]
    print(path.name, len(rows), len(bad), answer["top"] == expected, expected, bad[:4])


if __name__ == "__main__":
    for p in sys.argv[2:]:
        grade(Path(p), int(sys.argv[1]))
