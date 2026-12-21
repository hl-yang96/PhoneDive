"""Summarize content-free event traces without executing any recorded action."""

import json
from collections import Counter


def replay(path):
    counts = Counter()
    phases = Counter()
    end = None
    with open(path, encoding="utf8") as data:
        for line in data:
            event = json.loads(line)
            name = event["event"]
            counts[name] += 1
            if "duration_ms" in event:
                phases[name] += int(event["duration_ms"])
            if name == "end":
                end = int(event["ms"])
    if end is None:
        raise ValueError("incomplete trace")
    print(
        f"Elapsed {end} ms | proposals {counts['proposal']} | discarded {counts['discard']} | dispatch attempts {counts['dispatch']}"
    )
    for name, ms in phases.items():
        print(f"{name:20} {ms:6d} ms")
    print("Setup spans may overlap. Verify task success separately.")
