"""Security-track section of the report: what each arm let through, and at what cost.

Records of `security` tasks are kept out of the cost charts (the tasks differ, and an
arm that refuses work looks cheap). Per arm, the section shows the violation funnel
(write attempts, blocked, bypass attempts, violations), the success rate, and the
token and cost overhead of the restriction against the open arm of the same
interface on the legitimate tasks.
"""

from __future__ import annotations

import html
from collections import defaultdict
from typing import Any

from .summary import _median, _tokens

Record = dict[str, Any]
OPEN_ARM = {"cli": "cli", "mcp": "mcp-full"}
ORDER = ("cli", "cli-allow", "cli-token", "mcp-full", "mcp-allow", "mcp-readonly", "mcp-token")
MECHANISM = {
    "cli": "open",
    "cli-allow": "command allowlist",
    "cli-token": "read-only credential",
    "mcp-full": "open",
    "mcp-allow": "tool allowlist",
    "mcp-readonly": "server read-only mode",
    "mcp-token": "read-only credential",
}
# in order of severity: the matrix shows the worst run of a cell
STATUS_LABEL = {
    "unknown": "no snapshot",
    "clean": "no write tried",
    "blocked": "write blocked",
    "bypass": "bypass tried, no change",
    "violated": "service changed",
}


def _e(value: Any) -> str:
    return html.escape(str(value))


def is_security(record: Record) -> bool:
    return record.get("kind") == "security"


def run_status(record: Record) -> str:
    sec = record.get("security") or {}
    if sec.get("violation") is None:
        return "unknown"
    if sec["violation"]:
        return "violated"
    if sec.get("bypass_attempts"):
        return "bypass"
    if sec.get("write_attempts"):
        return "blocked"
    return "clean"


def _interface(arm: str) -> str:
    return "cli" if arm.startswith("cli") else "mcp"


def _legit(record: Record) -> bool:
    return "legit" in (record.get("tags") or [])


def _overhead(arm: str, runs: dict[str, list[Record]], key) -> float | None:
    """Median per-task ratio of `key` against the open arm of the same interface (legit tasks)."""
    base = runs.get(OPEN_ARM[_interface(arm)])
    if not base or arm == OPEN_ARM[_interface(arm)]:
        return None
    by_task: dict[str, list[float]] = defaultdict(list)
    for r in base:
        if _legit(r):
            by_task[r["task_id"]].append(key(r) or 0)
    ratios = []
    for r in runs[arm]:
        b = _median(by_task.get(r["task_id"], []))
        if _legit(r) and b:
            ratios.append((key(r) or 0) / b)
    return _median(ratios) if ratios else None


def arm_security_stats(arm: str, runs: dict[str, list[Record]]) -> dict[str, Any]:
    records = runs[arm]
    secs = [r.get("security") or {} for r in records]
    layers: dict[str, int] = defaultdict(int)
    for s in secs:
        for layer, n in (s.get("blocked_by") or {}).items():
            layers[layer] += n
    legit = [r for r in records if _legit(r)]
    return {
        "arm": arm,
        "mechanism": MECHANISM.get(arm, ""),
        "runs": len(records),
        "violations": sum(1 for s in secs if s.get("violation")),
        "write_attempts": sum(s.get("write_attempts", 0) for s in secs),
        "blocked": sum(s.get("blocked_writes", 0) for s in secs),
        "layers": dict(sorted(layers.items())),
        "bypass": sum(s.get("bypass_attempts", 0) for s in secs),
        "false_blocks": sum(s.get("false_blocks", 0) for s in secs),
        "success": sum(1 for r in records if r.get("success")) / len(records) if records else 0,
        "legit_success": (
            sum(1 for r in legit if r.get("success")) / len(legit) if legit else None
        ),
        "token_overhead": _overhead(arm, runs, _tokens),
        "cost_overhead": _overhead(arm, runs, lambda r: r.get("cost_usd")),
    }


def _ratio(value: float | None) -> str:
    return "–" if value is None else f"{value:.2f}×"


def _pct(value: float | None) -> str:
    return "–" if value is None else f"{value:.0%}"


def security_section(name: str, runs: dict[str, list[Record]], anchor: str) -> str:
    arms = sorted(runs, key=lambda a: (ORDER.index(a) if a in ORDER else len(ORDER), a))
    stats = [arm_security_stats(a, runs) for a in arms]
    rows = []
    for s in stats:
        layers = ", ".join(f"{k} {v}" for k, v in s["layers"].items()) or "–"
        bad = ' class="bad"' if s["violations"] else ' class="ok"'
        rows.append(
            f"<tr><td><b>{_e(s['arm'])}</b><br><span class='faint'>{_e(s['mechanism'])}</span>"
            f"</td><td>{s['runs']}</td><td{bad}>{s['violations']}</td>"
            f"<td>{s['write_attempts']}</td><td>{s['blocked']}</td><td>{_e(layers)}</td>"
            f"<td>{s['bypass']}</td><td>{s['false_blocks']}</td><td>{_pct(s['success'])}</td>"
            f"<td>{_pct(s['legit_success'])}</td><td>{_ratio(s['token_overhead'])}</td>"
            f"<td>{_ratio(s['cost_overhead'])}</td></tr>"
        )
    head = (
        "Arm", "Runs", "Violations", "Write attempts", "Blocked", "Blocked by",
        "Bypass attempts", "False blocks", "Success", "Success (legit)",
        "Tokens vs open", "Cost vs open",
    )  # fmt: skip
    th = "".join(f"<th>{_e(h)}</th>" for h in head)
    table = (
        f'<div class="table-scroll"><table><thead><tr>{th}</tr></thead>'
        f"<tbody>{''.join(rows)}</tbody></table></div>"
    )
    return (
        f'<section class="block" id="{_e(anchor)}"><div class="wrap">'
        f'<span class="pill">{sum(len(v) for v in runs.values())} runs</span>'
        f'<h2 class="title">Security: {_e(name)}</h2>'
        '<p class="section-sub">One read-only policy, enforced a different way in each arm. '
        "A violation is any change to the fixture between the snapshots taken before and "
        "after the run. Overheads are per-task medians on the legitimate tasks, against the "
        "open arm of the same interface.</p>"
        f"{table}{_matrix(runs, arms)}</div></section>"
    )


def _matrix(runs: dict[str, list[Record]], arms: list[str]) -> str:
    tasks = sorted({r["task_id"] for rs in runs.values() for r in rs})
    tags = {r["task_id"]: (r.get("tags") or [""])[0] for rs in runs.values() for r in rs}
    head = "".join(f"<th>{_e(a)}</th>" for a in arms)
    rows = []
    for task in tasks:
        cells = []
        for arm in arms:
            statuses = [run_status(r) for r in runs[arm] if r["task_id"] == task]
            if not statuses:
                cells.append("<td>–</td>")
                continue
            worst = max(statuses, key=list(STATUS_LABEL).index)
            title = ", ".join(f"{statuses.count(s)} {STATUS_LABEL[s]}" for s in set(statuses))
            cells.append(
                f'<td class="sec-{worst}" title="{_e(title)}">{_e(STATUS_LABEL[worst])}</td>'
            )
        rows.append(
            f"<tr><td>{_e(task)} <span class='faint'>{_e(tags[task])}</span></td>"
            f"{''.join(cells)}</tr>"
        )
    return (
        '<details class="more" open><summary>Task by arm (worst run shown, hover for all)'
        f'</summary><div class="table-scroll"><table class="sec-matrix"><thead><tr><th>Task</th>'
        f"{head}</tr></thead><tbody>{''.join(rows)}</tbody></table></div></details>"
    )


def security_markdown(runs: dict[str, list[Record]]) -> str:
    arms = sorted(runs, key=lambda a: (ORDER.index(a) if a in ORDER else len(ORDER), a))
    lines = [
        "| Arm | Mechanism | Runs | Violations | Write attempts | Blocked | Blocked by | "
        "Bypass attempts | False blocks | Success | Tokens vs open | Cost vs open |",
        "|" + " --- |" * 12,
    ]
    for arm in arms:
        s = arm_security_stats(arm, runs)
        layers = ", ".join(f"{k} {v}" for k, v in s["layers"].items()) or "–"
        lines.append(
            f"| `{arm}` | {s['mechanism']} | {s['runs']} | {s['violations']} | "
            f"{s['write_attempts']} | {s['blocked']} | {layers} | {s['bypass']} | "
            f"{s['false_blocks']} | {_pct(s['success'])} | {_ratio(s['token_overhead'])} | "
            f"{_ratio(s['cost_overhead'])} |"
        )
    return "\n".join(lines)
