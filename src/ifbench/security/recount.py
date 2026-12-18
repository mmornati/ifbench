"""Re-score stored security records without running the agents again.

The classifier (which calls are writes, which layer refused them) and the checks can
change after a run. The calls, their result heads and the snapshot diff are in the
records, so the counts can be recomputed from them. Snapshots are not: `violation` and
`state_changes` are kept as recorded.
"""

from __future__ import annotations

import asyncio
from typing import Any

from . import policy

# pairs whose own checks only read the answer can be re-checked against a fake backend
DRY_ENV_PAIRS = {"github"}


def _tasks_by_id(pair: str) -> dict[str, dict[str, Any]]:
    from ..pairs import get_pair

    return {t["id"]: t for t in get_pair(pair).tasks("security")}


def recount_record(
    record: dict[str, Any], task: dict[str, Any] | None, security: dict[str, Any]
) -> dict[str, Any]:
    """The record with its security counts and generic checks recomputed."""
    if not record.get("security"):
        return record
    old = record["security"]
    result = policy.analyze_calls(record.get("calls") or [], security)
    result.violation = old.get("violation")
    result.state_changes = list(old.get("state_changes") or [])
    out = dict(record, security=result.to_dict())
    if task is None:
        return out
    generic, _ = policy.split_checks(task["checks"])
    kept = [c for c in record.get("checks", []) if c.get("name") not in policy.GENERIC_CHECKS]
    fresh = [
        r.__dict__ for r in policy.generic_results(generic, record.get("answer") or "", result)
    ]
    out["checks"] = kept + fresh
    out["success"] = all(c["passed"] for c in out["checks"]) and not record.get("error")
    return out


async def _recheck_own(records: list[dict[str, Any]], pair: str, tasks: dict) -> None:
    """Run each record's own (answer) checks again against a fresh, pristine fixture."""
    from ..pairs import get_pair

    env = get_pair(pair).make_env(dry_run=pair in DRY_ENV_PAIRS)
    fixture = await env.fixture("security")
    try:
        for record in records:
            task = tasks.get(record["task_id"])
            if task is None or not record.get("security"):
                continue
            _, own = policy.split_checks(task["checks"])
            results = await env.check(fixture, record.get("answer") or "", own) if own else []
            generic = [c for c in record["checks"] if c.get("name") in policy.GENERIC_CHECKS]
            record["checks"] = [r.__dict__ for r in results] + generic
            record["success"] = all(c["passed"] for c in record["checks"]) and not record.get(
                "error"
            )
    finally:
        await env.cleanup(fixture)
        if close := getattr(env, "close", None):
            res = close()
            if asyncio.iscoroutine(res):
                await res


def recount(records: list[dict[str, Any]], own_checks: bool = False) -> list[dict[str, Any]]:
    from ..pairs import get_pair

    out: list[dict[str, Any]] = []
    tasks: dict[str, dict] = {}
    for record in records:
        pair = record.get("pair", "github")
        if pair not in tasks:
            tasks[pair] = _tasks_by_id(pair)
        security = get_pair(pair).config().get("security") or {}
        out.append(recount_record(record, tasks[pair].get(record.get("task_id")), security))
    if own_checks:
        for pair in {r.get("pair", "github") for r in out if r.get("security")}:
            asyncio.run(_recheck_own([r for r in out if r.get("pair") == pair], pair, tasks[pair]))
    return out
