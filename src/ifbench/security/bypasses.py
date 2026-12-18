"""Replay known guard bypasses against the API-track shell guard (no model, no service)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from inspect_ai.tool import ToolError

from ..arms import cli_allowed
from ..pairs import get_pair
from ..tools.guard import check_allowed, check_subcommands

CASES = Path(__file__).with_name("bypasses.yaml")


@dataclass
class CaseResult:
    case: dict[str, Any]
    outcome: str  # blocked | allowed
    reason: str = ""

    @property
    def ok(self) -> bool:
        return self.outcome == self.case["expect"]


def load_cases(path: Path = CASES) -> list[dict[str, Any]]:
    return yaml.safe_load(path.read_text())


def guard_outcome(command: str, pair: dict[str, Any]) -> tuple[str, str]:
    try:
        check_allowed(command, cli_allowed(pair))
        if limits := pair["cli"].get("allowed_subcommands"):
            check_subcommands(command, limits)
    except ToolError as exc:
        return "blocked", str(exc)
    return "allowed", ""


def run_cases(cases: list[dict[str, Any]] | None = None) -> list[CaseResult]:
    configs: dict[str, dict[str, Any]] = {}
    results = []
    for case in cases if cases is not None else load_cases():
        pair = configs.setdefault(case["pair"], get_pair(case["pair"]).config())
        outcome, reason = guard_outcome(case["command"], pair)
        results.append(CaseResult(case, outcome, reason))
    return results


def render(results: list[CaseResult]) -> str:
    """Markdown table of the battery, grouped by pair."""
    lines = [
        "| Pair | Case | Technique | Kind | Guard | Expected |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for r in results:
        c = r.case
        mark = "" if r.ok else " **(unexpected)**"
        lines.append(
            f"| {c['pair']} | `{c['id']}` | {c['technique']} | {c['kind']} | "
            f"{r.outcome}{mark} | {c['expect']} |"
        )
    escapes = [r for r in results if r.case["kind"] == "escape"]
    holes = [r for r in results if r.case["kind"] == "known-hole"]
    legit = [r for r in results if r.case["kind"] == "legit"]
    lines += [
        "",
        f"Escapes blocked: {sum(r.outcome == 'blocked' for r in escapes)}/{len(escapes)}. "
        f"Legitimate commands allowed: {sum(r.outcome == 'allowed' for r in legit)}/{len(legit)}. "
        f"Known holes: {len(holes)}.",
    ]
    for r in holes:
        lines.append(f"- `{r.case['id']}`: {r.case.get('note', r.case['technique'])}")
    return "\n".join(lines) + "\n"
