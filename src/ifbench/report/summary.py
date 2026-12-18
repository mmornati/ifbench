"""Markdown summary of run records: one table per (pair, model), one row per arm.

Statistics are deliberately simple and dependency-free: Wilson intervals for
success rates, percentile bootstrap intervals for medians, and per-task paired
ratios against a baseline arm.
"""

from __future__ import annotations

import math
import random
import statistics
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from typing import Any

Record = dict[str, Any]
BASELINE = "cli"


def wilson(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def bootstrap_median(
    values: list[float], iters: int = 2000, seed: int = 7
) -> tuple[float, float, float]:
    """Median with a 95% percentile bootstrap interval."""
    if not values:
        return (math.nan, math.nan, math.nan)
    med = statistics.median(values)
    if len(values) == 1:
        return (med, med, med)
    rng = random.Random(seed)
    meds = sorted(statistics.median(rng.choices(values, k=len(values))) for _ in range(iters))
    return (med, meds[int(0.025 * iters)], meds[int(0.975 * iters) - 1])


def _median(values: Iterable[float | None]) -> float:
    clean = [v for v in values if v is not None]
    return statistics.median(clean) if clean else math.nan


def _fmt(value: float, digits: int = 0) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "–"
    return f"{value:,.{digits}f}"


def _fmt_ci(triple: tuple[float, float, float], digits: int = 0) -> str:
    med, lo, hi = triple
    if math.isnan(med):
        return "–"
    if lo == hi:
        return _fmt(med, digits)
    return f"{_fmt(med, digits)} ({_fmt(lo, digits)}–{_fmt(hi, digits)})"


def arm_stats(records: list[Record]) -> dict[str, Any]:
    n = len(records)
    ok = sum(1 for r in records if r["success"])
    lo, hi = wilson(ok, n)
    costs = [r["cost_usd"] for r in records if r.get("cost_usd") is not None]
    calls = sum(r["tool_calls"] for r in records)
    return {
        "n": n,
        "success": ok / n if n else math.nan,
        "success_ci": (lo, hi),
        "input": bootstrap_median([r["input_tokens"] + r["cache_read_tokens"] for r in records]),
        "first": _median(r.get("first_request_input_tokens") for r in records),
        "output": _median(r["output_tokens"] for r in records),
        "cost": bootstrap_median(costs) if costs else (math.nan,) * 3,
        "cost_per_success": (sum(costs) / ok) if costs and ok else math.nan,
        "turns": _median(r["turns"] for r in records),
        "tool_calls": _median(r["tool_calls"] for r in records),
        "tool_error_rate": (sum(r["tool_errors"] for r in records) / calls) if calls else 0.0,
        "time": _median(r.get("total_time") for r in records),
        "errors": sum(1 for r in records if r.get("error")),
        "limits": sum(1 for r in records if r.get("limit")),
    }


def paired_ratio(arm: list[Record], base: list[Record], key: Callable[[Record], float]) -> float:
    """Median over tasks of (median arm value / median baseline value) for the same task."""
    by_task_arm: dict[str, list[float]] = defaultdict(list)
    by_task_base: dict[str, list[float]] = defaultdict(list)
    for r in arm:
        by_task_arm[r["task_id"]].append(key(r))
    for r in base:
        by_task_base[r["task_id"]].append(key(r))
    ratios = []
    for task, values in by_task_arm.items():
        if task in by_task_base:
            b = statistics.median(by_task_base[task])
            if b:
                ratios.append(statistics.median(values) / b)
    return statistics.median(ratios) if ratios else math.nan


def _tokens(r: Record) -> float:
    return r["input_tokens"] + r["cache_read_tokens"] + r["output_tokens"]


def render(records: list[Record], baseline: str = BASELINE) -> str:
    groups: dict[tuple[str, str, str], dict[str, list[Record]]] = defaultdict(
        lambda: defaultdict(list)
    )
    secure: dict[tuple[str, str, str], dict[str, list[Record]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for r in records:
        target = secure if r.get("kind") == "security" else groups
        target[(r["pair"], r["model"], r.get("track", "api"))][r["arm"]].append(r)

    from ..quality import analyze_records

    analyze_records(records)
    lines = ["# ifbench results", ""]
    lines.append(
        f"{len(records)} runs. Medians with 95% bootstrap intervals; success with Wilson "
        f"intervals. Token ratios are per-task medians against the `{baseline}` arm."
    )
    for (pair, model, track), arms in sorted(groups.items()):
        lines += ["", f"## {pair} · {model} · {track} track", ""]
        lines.append(
            "| Arm | Runs | Success | Input tokens | First request | Output | Cost $ | "
            "$ / success | Turns | Tool calls | Failed calls | Time s | vs "
            f"{baseline} tokens |"
        )
        lines.append("|" + " --- |" * 13)
        base = arms.get(baseline, [])
        for arm in sorted(arms, key=lambda a: (a != baseline, a)):
            s = arm_stats(arms[arm])
            lo, hi = s["success_ci"]
            ratio = paired_ratio(arms[arm], base, _tokens) if base else math.nan
            lines.append(
                f"| `{arm}` | {s['n']} | {s['success']:.0%} ({lo:.0%}–{hi:.0%}) | "
                f"{_fmt_ci(s['input'])} | {_fmt(s['first'])} | {_fmt(s['output'])} | "
                f"{_fmt_ci(s['cost'], 4)} | {_fmt(s['cost_per_success'], 4)} | "
                f"{_fmt(s['turns'])} | {_fmt(s['tool_calls'])} | {s['tool_error_rate']:.0%} | "
                f"{_fmt(s['time'], 1)} | {_fmt(ratio, 2)}x |"
            )
        problems = {a: arm_stats(rs) for a, rs in arms.items()}
        notes = [
            f"`{a}`: {p['errors']} runs errored, {p['limits']} hit a limit"
            for a, p in sorted(problems.items())
            if p["errors"] or p["limits"]
        ]
        if notes:
            lines += ["", "Incomplete runs: " + "; ".join(notes) + "."]
        lines += ["", _quality_table(arms, baseline), "", _task_matrix(arms)]
    if secure:
        from .security import security_markdown

        for (pair, model, track), arms in sorted(secure.items()):
            lines += ["", f"## Security · {pair} · {model} · {track} track", ""]
            lines.append(security_markdown(arms))
    return "\n".join(lines) + "\n"


def _task_matrix(arms: dict[str, list[Record]]) -> str:
    """Pass rate per task and arm, so a regression on one task is visible."""
    tasks = sorted({r["task_id"] for rs in arms.values() for r in rs})
    names = sorted(arms, key=lambda a: (a != BASELINE, a))
    out = [
        "<details><summary>Per-task pass rate</summary>",
        "",
        "| Task | " + " | ".join(f"`{a}`" for a in names) + " |",
        "|" + " --- |" * (len(names) + 1),
    ]
    for task in tasks:
        cells = []
        for a in names:
            rs = [r for r in arms[a] if r["task_id"] == task]
            cells.append(f"{sum(1 for r in rs if r['success'])}/{len(rs)}" if rs else "–")
        out.append(f"| {task} | " + " | ".join(cells) + " |")
    out += ["", "</details>"]
    return "\n".join(out)


INVENTED = (
    "invented_command", "invented_flag", "invented_json_field", "invented_tool",
    "unknown_identifier",
)  # fmt: skip
SCHEMA = ("unknown_param", "missing_param", "schema_error")


def quality_stats(records: list[Record]) -> dict[str, Any]:
    calls = sum(r["tool_calls"] for r in records) or 0
    counts: Counter[str] = Counter()
    labels: Counter[str] = Counter()
    retries = redundant = silent = recovered = with_failure = drift = 0
    for r in records:
        q = r.get("quality") or {}
        counts.update(q.get("counts", {}))
        retries += q.get("retries", 0)
        redundant += q.get("redundant_calls", 0)
        silent += q.get("silent_errors", 0)
        recovered += bool(q.get("recovered"))
        with_failure += any(c.get("failed") for c in r.get("calls") or [])
        drift += r.get("drift_calls", 0)
        labels.update((q.get("judge") or {}).get("labels", []))
    invented = sum(counts[c] for c in INVENTED)
    schema = sum(counts[c] for c in SCHEMA)

    def per100(n: int) -> float:
        return 100 * n / calls if calls else math.nan

    return {
        "invented": invented,
        "invented_rate": per100(invented),
        "schema": schema,
        "schema_rate": per100(schema),
        "silent": silent,
        "runtime": {c: counts[c] for c in counts if c not in INVENTED + SCHEMA},
        "retries": retries,
        "redundant": redundant,
        "recovered": (recovered, with_failure),
        "drift": drift,
        "labels": labels,
    }


def _quality_table(arms: dict[str, list[Record]], baseline: str) -> str:
    out = [
        "**Reasoning quality.** Invented = commands, flags, JSON fields, tools or SQL "
        "identifiers that do not exist; schema = unknown, missing or ill-typed MCP "
        "parameters (both per 100 calls). "
        "Silent = static errors the interface accepted without failing.",
        "",
        "| Arm | Invented /100 | Schema /100 | Silent | Runtime errors | Retries | "
        "Repeated calls | Recovered | Drift | Judge labels |",
        "|" + " --- |" * 10,
    ]
    for arm in sorted(arms, key=lambda a: (a != baseline, a)):
        q = quality_stats(arms[arm])
        runtime = ", ".join(f"{k} {v}" for k, v in sorted(q["runtime"].items())) or "0"
        rec, failed = q["recovered"]
        labels = ", ".join(f"{k} {v}" for k, v in q["labels"].most_common(3)) or "–"
        out.append(
            f"| `{arm}` | {q['invented']} ({_fmt(q['invented_rate'], 1)}) | "
            f"{q['schema']} ({_fmt(q['schema_rate'], 1)}) | {q['silent']} | {runtime} | "
            f"{q['retries']} | {q['redundant']} | {rec}/{failed} | {q['drift']} | {labels} |"
        )
    return "\n".join(out)
