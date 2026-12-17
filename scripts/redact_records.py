#!/usr/bin/env python3
"""Write redacted copies of run records: numbers only, no text from the service.

Use it for pairs that read personal data (the Garmin pair reads your own health data):
the copies keep tokens, cost, timing, success and the shape of each call, and drop the
answer, transcripts, thinking, call arguments, error text and check details.

    python scripts/redact_records.py in.jsonl [more.jsonl ...] --out results/x.jsonl
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

KEEP = (
    "schema", "eval_id", "created", "pair", "arm", "interface", "track", "harness", "model",
    "task_id", "kind", "tags", "epoch", "success",
    "input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens",
    "reasoning_tokens", "total_tokens", "first_request_input_tokens",
    "turns", "tool_calls", "tool_errors", "tool_result_chars",
    "total_time", "working_time", "model_time", "tool_time", "time_to_first_tool",
    "cost_usd", "reported_cost_usd", "limit", "drift_calls",
)  # fmt: skip
IDENT = re.compile(r"^[a-z][a-z0-9_]*$")


def _number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, str)


def redact_quality(quality: object) -> dict | None:
    """Numeric quality fields only; free-text findings are dropped."""
    if not isinstance(quality, dict):
        return None
    out: dict = {k: v for k, v in quality.items() if IDENT.match(k) and _number(v)}
    counts = quality.get("counts")
    if isinstance(counts, dict) and all(
        isinstance(k, str) and IDENT.match(k) and _number(v) for k, v in counts.items()
    ):
        out["counts"] = dict(counts)
    return out


def redact(record: dict) -> dict:
    out = {k: record.get(k) for k in KEEP}
    out["calls"] = [
        {
            "tool": c.get("tool"),
            "failed": bool(c.get("failed")),
            "result_chars": c.get("result_chars"),
        }
        for c in record.get("calls") or []
    ]
    out["checks"] = [
        {"name": c.get("name"), "passed": bool(c.get("passed"))} for c in record.get("checks") or []
    ]
    out["quality"] = redact_quality(record.get("quality"))
    out["redacted"] = True
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("records", nargs="+", type=Path)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    n = 0
    with args.out.open("w") as fh:
        for path in args.records:
            for line in path.read_text().splitlines():
                if line.strip():
                    fh.write(json.dumps(redact(json.loads(line))) + "\n")
                    n += 1
    print(f"wrote {args.out}: {n} redacted records")


if __name__ == "__main__":
    main()
