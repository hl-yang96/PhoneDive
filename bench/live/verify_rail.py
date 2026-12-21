"""Reference arithmetic from a human transcription. Never give this to either controller."""

import argparse
import json
import re
from decimal import Decimal
from pathlib import Path


def minutes(text):
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", text):
        raise ValueError("expected a 24-hour time")
    h, m = map(int, text.split(":"))
    return 60 * h + m


def solve(rows):
    if len(rows) != 8 or len({r[0] for r in rows}) != 8:
        raise ValueError("eight different trains required")
    options = []
    durations = {}
    for number, depart, arrive, price, available in rows:
        a, b = minutes(depart), minutes(arrive)
        price = Decimal(str(price))
        if (
            not re.fullmatch("G[0-9]+", number)
            or not price.is_finite()
            or price <= 0
            or not a < b
            or type(available) is not bool
        ):
            raise ValueError("invalid train, fare, evidence or same-day time")
        durations[number] = b - a
        if available and b <= 15 * 60:
            options.append((2 * price, b, number))
    options.sort()
    result = {"durations": durations, "eligible": [x[2] for x in options]}
    if len(options) < 2:
        return result
    first = options[0]
    second = min(options, key=lambda r: (r[1], r[0]))
    if second == first:
        second = options[1]
    result.update(
        choice=[first[2], second[2]],
        totals=[str(first[0]), str(second[0])],
        difference=str(second[0] - first[0]),
        minutes_apart=abs(second[1] - first[1]),
    )
    return result


def conference(rows):
    """Only assists the independent reviewer with arithmetic and ranking."""
    if len(rows) != 12 or len({r[0] for r in rows}) != 12:
        raise ValueError("expected twelve distinct numbers")
    eligible = []
    for number, start, end, price, available, stations_match in rows:
        fare = Decimal(str(price))
        if (
            not re.fullmatch("G[0-9]+", number)
            or not fare.is_finite()
            or fare <= 0
            or type(available) is not bool
            or type(stations_match) is not bool
        ):
            raise ValueError("invalid train or condition")
        t = minutes(end)
        duration = t - minutes(start)
        if duration <= 0:
            raise ValueError("expected same-day trip")
        if available and stations_match and t <= 14 * 60 + 30:
            eligible.append((2 * fare, t, duration, number))
    under = [r for r in eligible if r[0] <= 1400]
    cheap = min(eligible, default=None)
    first = min(under, key=lambda r: (r[1], r[0]), default=None)
    shortest = min(under, key=lambda r: r[2], default=None)
    result = {
        "cheap": cheap[-1] if cheap else None,
        "earliest": first[-1] if first else None,
        "shortest": [r[-1] for r in under if r[2] == shortest[2]],
    }
    if first:
        result.update(
            totals=[str(cheap[0]), str(first[0])],
            difference=str(first[0] - cheap[0]),
            earlier=cheap[1] - first[1],
        )
    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("transcription", type=Path)
    ap.add_argument("--conference", action="store_true")
    a = ap.parse_args()
    print(
        json.dumps(
            (conference if a.conference else solve)(
                json.loads(a.transcription.read_text())
            )
        )
    )
