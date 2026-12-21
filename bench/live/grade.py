"""Score independent reviews against recorded evidence, including failures. Never read device data."""

import argparse
import hashlib
import json
import math
from pathlib import Path
from statistics import mean

from phonedive.reset import load, verify_run

CASES = json.loads(Path(__file__).with_name("cases.json").read_text(encoding="utf-8"))


def score(case, review, duration):
    fields = case["fields"]
    checks = case["checks"]
    required = case["items"] * len(fields) + len(checks)
    seen = set()
    points = 0
    for row in review.get("items", []):
        identity = row.get("id")
        stamp = row.get("at")
        if (
            len(seen) >= case["items"]
            or not identity
            or identity in seen
            or type(stamp) not in (int, float)
            or not 0 <= stamp <= duration
        ):
            continue
        seen.add(identity)
        points += sum(row.get("correct", {}).get(f) is True for f in fields)
    points += sum(review.get("checks", {}).get(f) is True for f in checks)
    return {
        "points": points,
        "possible": required,
        "success": points == required
        and review.get("no_violation") is True
        and review.get("completed") is True,
    }


def read(path):
    meta = json.loads((path / "review.json").read_text(encoding="utf-8"))
    events = list(
        map(
            json.loads,
            (path / "run/trace.jsonl").read_text(encoding="utf-8").splitlines(),
        )
    )
    start = next(e for e in events if e["event"] == "start")
    end = next((e for e in events if e["event"] == "end"), None)
    duration = (end or events[-1])["t"] - start["t"]
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("missing reliable timing")
    case = CASES[meta["case"]]
    result = score(case, meta, duration)
    answer = path / "run/result.txt"
    answer = answer.read_text(encoding="utf-8").strip() if answer.exists() else ""
    expected = hashlib.sha256(case["task"].encode()).hexdigest()
    result["protocol_match"] = start.get("task_hash") == expected
    result["backend"] = start.get("page_backend")
    result["refresh_idle"] = start.get("refresh_idle", False)
    if (
        not end
        or not answer
        or answer.startswith("X ")
        or any(
            e["event"] in ("blocked", "review_stop") or e.get("op") == "X"
            for e in events
        )
    ):
        result["success"] = False
    return {**result, "case": meta["case"], "mode": start["mode"], "seconds": duration}


def paired(one, two):
    a, b = read(one), read(two)
    if a["mode"] != "codex" or b["mode"] != "duplex" or a["case"] != b["case"]:
        raise ValueError("expected same task in Codex and duplex order")
    valid = True
    try:
        verify_run(one / "state")
        names = verify_run(two / "state", one / "state")
        if any(
            "_review_band" in load(one / "state" / n / "before")[0].filters
            for n in names
        ):
            valid = False  # exploratory dynamic surfaces cannot certify strict reset
    except (OSError, ValueError, RuntimeError, KeyError):
        valid = False
    comparable = (
        valid
        and a["success"]
        and b["success"]
        and a["protocol_match"]
        and b["protocol_match"]
        and a["backend"] == b["backend"]
        and a["refresh_idle"] == b["refresh_idle"]
    )
    if comparable and a["case"] == "balatro":
        from turn_game import comparable_game, same_balatro_edition

        def game(trial, result):
            first = json.loads(
                (trial / "run/trace.jsonl").read_text(encoding="utf-8").splitlines()[0]
            )
            state = load(trial / "state/start/before")[0]
            data = json.loads((trial / "review.json").read_text(encoding="utf-8")).get(
                "game", {}
            )
            if not isinstance(data, dict):
                data = {}
            return first, dict(data, duration=result["seconds"]), state

        x, g1, state1 = game(one, a)
        y, g2, state2 = game(two, b)
        comparable = (
            x.get("turn_game") is True
            and y.get("turn_game") is True
            and type(x.get("step_limit")) is int
            and x["step_limit"] > 0
            and x["step_limit"] == y.get("step_limit")
            and same_balatro_edition(state1.package, state2.package)
            and state1.version == state2.version == g1.get("version")
            and comparable_game(g1, g2)
        )
    return {
        "codex": a,
        "duplex": b,
        "reset_verified": valid,
        "speedup": a["seconds"] / b["seconds"] if comparable else None,
    }


def summarize(pairs):
    data = {"pairs": pairs}
    for side in ("codex", "duplex"):
        data[side] = {
            "successes": sum(p[side]["success"] for p in pairs),
            "attempts": len(pairs),
            "mean_seconds_all": mean(p[side]["seconds"] for p in pairs),
        }
    same = [p for p in pairs if p["speedup"] is not None]
    data["comparable_pairs"] = len(same)
    data["paired_ratio"] = (
        sum(p["codex"]["seconds"] for p in same)
        / sum(p["duplex"]["seconds"] for p in same)
        if same
        else None
    )
    return data


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--pair", nargs=2, action="append", type=Path, required=True)
    args = ap.parse_args()
    dirs = [x.resolve() for pair in args.pair for x in pair]
    if len(set(dirs)) != len(dirs):
        ap.error("never reuse runs")
    print(json.dumps(summarize([paired(*p) for p in args.pair]), indent=2))
