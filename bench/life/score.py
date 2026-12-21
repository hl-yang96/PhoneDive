"""Compute delivery scores from timestamped human reviews. No model self-grading."""

from math import isfinite

if __package__:
    from .protocol import PAIRED_CHECKS, TASKS
else:
    from protocol import PAIRED_CHECKS, TASKS

THRESHOLD = 80
TOLERANCE = 5


def grade(row, review):
    result = dict(row)
    result.update(completion=None, coverage=None, verdict="unreviewed")
    if review is None:
        return result
    result["reason"] = review["reason"]
    if review["reason"] in {"adapter_error", "device_error"}:
        result["verdict"] = review["reason"]
        return result
    size = len(
        PAIRED_CHECKS[row["case"]]
        if row.get("protocol") == "paired-300-v1"
        else TASKS[row["case"]]["checks"]
    )
    marks = review["items"]
    if len(marks) != size:
        raise ValueError("Wrong checklist length")
    delivered = review.get("delivered")
    if type(delivered) is not bool:
        raise ValueError("Require final answer inspection")
    complete = covered = 0
    for item in marks:
        points, observed, refs = item
        if (
            type(points) is not int
            or type(observed) is not int
            or not 0 <= points <= observed <= 2
        ):
            raise ValueError("Marks must satisfy 0 <= delivery <= evidence <= 2")
        if (points and not delivered) or (observed and not refs):
            raise ValueError("Unsubstantiated credit")
        if not isinstance(refs, list) or any(
            type(t) not in (int, float)
            or not isfinite(t)
            or not 0 <= t <= row["elapsed_s"]
            for t in refs
        ):
            raise ValueError("Invalid evidence time")
        complete += points
        covered += observed
    result.update(
        delivered=delivered,
        items=marks,
        completion=round(50 * complete / size, 1),
        coverage=round(50 * covered / size, 1),
        verdict="pass"
        if 50 * complete >= size * THRESHOLD
        else "partial"
        if complete
        else "no_delivery",
    )
    return result


def pair(a, b):
    """Relative scores. Do not rank an incomplete run or silently impute cost."""
    if (
        a["case"] != b["case"]
        or a["mode"] == b["mode"]
        or a.get("protocol") != b.get("protocol")
        or not a.get("cohort")
        or a["cohort"] != b.get("cohort")
        or any(
            r.get("interruption")
            or r.get("verdict") != "pass"
            or r.get("completion", 0) < THRESHOLD
            for r in (a, b)
        )
        or abs(a["completion"] - b["completion"]) > TOLERANCE
    ):
        return None

    def relative(x, y):
        if not all(type(v) in (int, float) and isfinite(v) and v > 0 for v in (x, y)):
            raise ValueError("Non-positive measurement")
        return [round(100 * min(x, y) / v, 1) for v in (x, y)]

    result = {
        "runs": [a["run"], b["run"]],
        "latency": relative(a["elapsed_s"], b["elapsed_s"]),
        "speedup": round(a["elapsed_s"] / b["elapsed_s"], 3),
        "token_cost": None,
    }
    if (
        a.get("model")
        and a["model"] == b.get("model")
        and all(
            r.get("requests")
            and r["requests"] == r["receipts"]
            and all(
                type(r.get(k)) is int and r[k] >= 0
                for k in ("input_tokens", "output_tokens")
            )
            for r in (a, b)
        )
    ):
        result["token_cost"] = relative(
            *(r["input_tokens"] + r["output_tokens"] for r in (a, b))
        )
    return result
