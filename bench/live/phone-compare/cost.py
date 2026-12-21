"""Count HTTP body bytes and receipts. Missing receipts must stay visible."""

import json
import sys
from pathlib import Path


def summarize(rows):
    sent = [r["bytes"] for r in rows if r["event"] == "http_request"]
    receipts = [
        r
        for r in rows
        if r["event"] == "usage"
        and all(
            isinstance(r.get(k), int) for k in ("tokens", "cached", "writes", "output")
        )
    ]
    if not sent:
        return {"status": "unmetered"}
    dollars = 0
    for r in receipts:
        new = r["tokens"] - r["cached"] - r["writes"]
        if new < 0:
            raise ValueError("inconsistent usage")
        dollars += (
            new + 0.05 * r["cached"] + 1.25 * r["writes"] + 5 * r["output"]
        ) / 1e6
    return {
        "requests": len(sent),
        "json_bytes": sum(sent),
        "receipts": len(receipts),
        "status": "complete" if len(sent) == len(receipts) else "partial",
        "reported_usd_estimate": round(dollars, 6) if receipts else None,
    }


if __name__ == "__main__":
    for filename in sys.argv[1:]:
        rows = [json.loads(line) for line in Path(filename).read_text().splitlines()]
        if not any(r.get("model") == "gpt-6.1-terra" for r in rows):
            raise SystemExit("expected Terra run")
        print(Path(filename).parent.name, summarize(rows))
