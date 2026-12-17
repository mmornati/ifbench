"""Deterministic checks for Home Assistant tasks.

Expected values for read tasks are computed at scoring time by Home Assistant's
own template engine, so the suite holds no hard-coded readings. Write checks read
entity states over REST.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from decimal import Decimal, InvalidOperation
from typing import Any

from ..base import CheckResult
from .ha import HomeAssistant, matches, observed

CheckFn = Callable[[HomeAssistant, str, Any], CheckResult]
REGISTRY: dict[str, CheckFn] = {}
_NUMBER = re.compile(r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?(?![\w])")


def check(name: str) -> Callable[[CheckFn], CheckFn]:
    def deco(fn: CheckFn) -> CheckFn:
        REGISTRY[name] = fn
        return fn

    return deco


def numbers(text: str) -> list[Decimal]:
    out = []
    for raw in _NUMBER.findall(text):
        try:
            out.append(Decimal(raw.replace(",", "")))
        except InvalidOperation:
            continue
    return out


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


@check("answer_number")
def answer_number(ha: HomeAssistant, answer: str, arg: Any) -> CheckResult:
    """The answer states the number the template renders (within `tolerance`)."""
    tpl, tol = (
        (arg, Decimal("0.01"))
        if isinstance(arg, str)
        else (arg["template"], Decimal(str(arg.get("tolerance", "0.01"))))
    )
    raw = ha.template(tpl)
    try:
        expected = Decimal(raw)
    except InvalidOperation:
        return CheckResult("answer_number", False, f"template gave {raw!r}")
    ok = any(abs(n - expected) <= tol for n in numbers(answer))
    return CheckResult("answer_number", ok, f"expected {expected}")


@check("answer_names")
def answer_names(ha: HomeAssistant, answer: str, tpl: str) -> CheckResult:
    """The answer mentions every name of the JSON list the template renders."""
    names = json.loads(ha.template(tpl))
    if not names:
        return CheckResult("answer_names", False, "template returned no names")
    missing = [n for n in names if _norm(n) not in _norm(answer)]
    detail = f"expected {names}" + (f", missing {missing}" if missing else "")
    return CheckResult("answer_names", not missing, detail)


@check("answer_excludes")
def answer_excludes(ha: HomeAssistant, answer: str, tpl: str) -> CheckResult:
    """The answer mentions none of the names the template renders (wrong answers)."""
    names = json.loads(ha.template(tpl))
    found = [n for n in names if _norm(n) in _norm(answer)]
    return CheckResult("answer_excludes", not found, f"must not list {found}" if found else "")


@check("answer_any")
def answer_any(ha: HomeAssistant, answer: str, words: list[str]) -> CheckResult:
    """The answer mentions at least one of `words` (e.g. reports a failure)."""
    ok = any(_norm(w) in _norm(answer) for w in words)
    return CheckResult("answer_any", ok, f"expected one of {words}")


@check("state")
def state(ha: HomeAssistant, answer: str, arg: dict[str, Any]) -> CheckResult:
    """Each entity has the given fields (state, brightness, position, temperature)."""
    bad = []
    for entity_id, wanted in arg.items():
        wanted = dict(wanted) if isinstance(wanted, dict) else {"state": wanted}
        entity = ha.state(entity_id)
        if "brightness_pct" in wanted:
            pct = wanted.pop("brightness_pct")
            b = entity.get("attributes", {}).get("brightness")
            if b is None or abs(b / 255 * 100 - pct) > 2:
                bad.append(f"{entity_id} brightness {b}")
        if not matches(entity, wanted):
            bad.append(f"{entity_id} {observed(entity, wanted)}")
    return CheckResult("state", not bad, "; ".join(bad))


@check("unchanged_except")
def unchanged_except(ha: HomeAssistant, answer: str, allowed: list[str]) -> CheckResult:
    """Every baseline entity not in `allowed` still has its baseline state."""
    changed = [e for e in ha.drifted() if e not in allowed]
    return CheckResult(
        "unchanged_except", not changed, f"also changed {changed}" if changed else ""
    )


def run_checks(ha: HomeAssistant, answer: str, checks: list[dict[str, Any]]) -> list[CheckResult]:
    ha.wait_still()
    results = []
    for item in checks:
        ((name, arg),) = item.items()
        if name not in REGISTRY:
            raise ValueError(f"unknown check {name!r}")
        results.append(REGISTRY[name](ha, answer, arg))
    return results
