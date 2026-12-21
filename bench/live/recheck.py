"""Recompute published Android timings offline. No phone, key, browser or network."""

import argparse
import hashlib
import json
import math
import tempfile
from pathlib import Path

from grade import CASES, score
from timeline import render
from trace_metrics import profile

HERE = Path(__file__).parent


def check_trial(record, case, trace):
    events = record["events"]
    if not events or events[0]["event"] != "start" or events[-1]["event"] != "end":
        raise ValueError("missing trial boundaries")
    if any(
        not math.isfinite(e["t"]) or e["t"] < 0 or (i and events[i - 1]["t"] > e["t"])
        for i, e in enumerate(events)
    ):
        raise ValueError("invalid clock")
    if (
        events[0]["task_hash"]
        != hashlib.sha256(CASES[case]["task"].encode()).hexdigest()
    ):
        raise ValueError("task text changed")
    if record["review"]["case"] != case:
        raise ValueError("wrong review")
    seconds = events[-1]["t"] - events[0]["t"]
    if seconds <= 0:
        raise ValueError("invalid duration")
    trace.write_text("".join(json.dumps(e) + "\n" for e in events))
    marks = score(CASES[case], record["review"], seconds)
    ok = (
        marks["success"]
        and record["delivered"]
        and not any(
            e["event"] in ("blocked", "review_stop") or e.get("op") == "X"
            for e in events
        )
    )
    return seconds, marks["points"], ok, profile(trace)


def verify(data, report, out=None):
    # The device reset and transcription are attested inputs. Replaying timings
    # cannot independently prove the correctness of an image or reset.
    pairs = data["pairs"]
    ids = [trial for pair in pairs for trial in pair]
    if (
        any(len(p) != 2 for p in pairs)
        or not ids
        or len(set(ids)) != len(ids)
        or len(pairs) != len(report["pairs"])
    ):
        raise ValueError("missing or repeated trials")
    totals = [0.0, 0.0]
    completed = [0, 0]
    durations = [[], []]
    comparable = 0
    with tempfile.TemporaryDirectory() as folder:
        for index, (pair, expected) in enumerate(zip(pairs, report["pairs"])):
            paths = [Path(folder) / f"{index}-{side}.jsonl" for side in range(2)]
            times = []
            eligible = expected["reset_verified"]
            case = expected["codex"]["case"]
            for side, mode in enumerate(("codex", "duplex")):
                trial = pair[side]
                rec = data["trials"][trial]
                t, points, ok, stats = check_trial(rec, case, paths[side])
                mark = expected[mode]
                start = rec["events"][0]
                if (
                    stats["mode"] != mode
                    or mark["mode"] != mode
                    or mark["case"] != case
                    or not math.isclose(t, mark["seconds"], abs_tol=0.0001)
                    or not mark["protocol_match"]
                    or mark["possible"]
                    != len(CASES[case]["fields"]) * CASES[case]["items"]
                    + len(CASES[case]["checks"])
                    or mark["points"] != points
                    or mark["success"] != ok
                    or mark["backend"] != start["page_backend"]
                    or mark["refresh_idle"] != start["refresh_idle"]
                ):
                    raise ValueError(f"trial mismatch: {trial}")
                times.append(t)
                durations[side].append(t)
                completed[side] += int(ok)
                eligible &= ok
                print(
                    f"{case:<16} {trial:4} {mode:7} {t:8.3f}s  {points}/{mark['possible']}  inputs={stats['dispatches']}  pass={ok}"
                )
            eligible &= all(
                expected["codex"][k] == expected["duplex"][k]
                for k in ("backend", "refresh_idle")
            )
            if out is not None:
                out.mkdir(parents=True, exist_ok=True)
                render(*paths, out / f"{index + 1}-{case}.svg")
            if eligible:
                comparable += 1
                if expected["speedup"] is None or not math.isclose(
                    times[0] / times[1], expected["speedup"]
                ):
                    raise ValueError("ratio mismatch")
                for side in range(2):
                    totals[side] += times[side]
            elif expected["speedup"] is not None:
                raise ValueError("ineligible pair has a speed ratio")
    ratio = totals[0] / totals[1] if totals[1] else None
    for i, m in enumerate(("codex", "duplex")):
        if report[m]["attempts"] != len(pairs) or not math.isclose(
            sum(durations[i]) / len(pairs), report[m]["mean_seconds_all"]
        ):
            raise ValueError("mean or attempt count mismatch")
    if (
        comparable != report["comparable_pairs"]
        or ratio != report["paired_ratio"]
        or completed != [report[m]["successes"] for m in ("codex", "duplex")]
    ):
        raise ValueError("summary mismatch")
    print(
        "Verified clocks and supplied marks. Original screens and reset checks remain private."
    )
    if ratio is not None:
        print(f"Eligible pairs, total time ratio: {ratio:.3f}x")
    return ratio


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "series", choices=["long-pairs", "fixed-pairs"], nargs="?", default="long-pairs"
    )
    parser.add_argument("--charts", type=Path)
    args = parser.parse_args()
    verify(
        json.loads((HERE / (args.series + "-events.json")).read_text(encoding="utf-8")),
        json.loads((HERE / (args.series + ".json")).read_text(encoding="utf-8")),
        args.charts,
    )
