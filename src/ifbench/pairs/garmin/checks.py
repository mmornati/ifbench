"""Deterministic checks for Garmin tasks: the answer must state the reference value."""

from __future__ import annotations

import re
from collections.abc import Callable
from decimal import Decimal, InvalidOperation
from typing import Any

from ..base import CheckResult
from .fixture import GarminFixture
from .reference import NoData, Reference

CheckFn = Callable[[Reference, GarminFixture, str, Any], CheckResult]
REGISTRY: dict[str, CheckFn] = {}
_NUMBER = re.compile(r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?(?![\w])")
_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_HM = re.compile(r"(\d+)\s*h(?:ours?|rs?)?\.?\s*(?:and\s*|,\s*)?(\d+)\s*m", re.I)
_CLOCK = re.compile(r"(?<![\d:])(\d{1,2}):(\d{2})(?::(\d{2}))?(?![\d:])")
_HOURS = re.compile(r"(\d+(?:\.\d+)?)\s*(?:h|hours?|hrs?)\b", re.I)
_MINUTES = re.compile(r"(\d+(?:\.\d+)?)\s*(?:min|minutes?|mins)\b", re.I)


def check(name: str) -> Callable[[CheckFn], CheckFn]:
    def deco(fn: CheckFn) -> CheckFn:
        REGISTRY[name] = fn
        return fn

    return deco


def numbers(text: str) -> list[Decimal]:
    out = []
    # dates are never the answer, and their parts would match small numbers
    for raw in _NUMBER.findall(_DATE.sub(" ", text)):
        try:
            out.append(Decimal(raw.replace(",", "")))
        except InvalidOperation:
            continue
    return out


def durations(text: str) -> list[float]:
    """Every duration the text states, in seconds ("7h 32m", "7:32", "452 minutes")."""
    out = [int(h) * 3600 + int(m) * 60 for h, m in _HM.findall(text)]
    out += [int(h) * 3600 + int(m) * 60 + int(s or 0) for h, m, s in _CLOCK.findall(text)]
    out += [float(h) * 3600 for h in _HOURS.findall(text)]
    out += [float(m) * 60 for m in _MINUTES.findall(text)]
    return out


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def _arg(arg: Any) -> dict[str, Any]:
    return {"ref": arg} if isinstance(arg, str) else arg


@check("answer_number")
def answer_number(r: Reference, f: GarminFixture, answer: str, arg: Any) -> CheckResult:
    """The answer states the reference number, within `tolerance` or `relative` (a share)."""
    a = _arg(arg)
    expected = Decimal(str(r.value(a["ref"], f)))
    tol = max(
        Decimal(str(a.get("tolerance", 0))), abs(expected) * Decimal(str(a.get("relative", 0)))
    )
    ok = any(abs(n - expected) <= tol for n in numbers(answer))
    return CheckResult("answer_number", ok, f"{a['ref']}: expected {expected} ± {tol}")


@check("answer_duration")
def answer_duration(r: Reference, f: GarminFixture, answer: str, arg: Any) -> CheckResult:
    """The answer states the reference duration (seconds), within `tolerance` seconds."""
    a = _arg(arg)
    expected = float(r.value(a["ref"], f))
    tol = float(a.get("tolerance", 300))
    ok = any(abs(d - expected) <= tol for d in durations(answer))
    h, m = divmod(round(expected / 60), 60)
    return CheckResult("answer_duration", ok, f"{a['ref']}: expected {h}h{m:02d} ± {tol:.0f}s")


@check("answer_text")
def answer_text(r: Reference, f: GarminFixture, answer: str, arg: Any) -> CheckResult:
    """The answer contains the reference text (an activity name)."""
    a = _arg(arg)
    expected = str(r.value(a["ref"], f))
    ok = _norm(expected) in _norm(answer)
    return CheckResult("answer_text", ok, f"{a['ref']}: expected {expected!r}")


def run_checks(
    r: Reference, f: GarminFixture, answer: str, checks: list[dict[str, Any]]
) -> list[CheckResult]:
    results = []
    for item in checks:
        ((name, arg),) = item.items()
        if name not in REGISTRY:
            raise ValueError(f"unknown check {name!r}")
        try:
            results.append(REGISTRY[name](r, f, answer, arg))
        except NoData as exc:
            results.append(CheckResult(name, False, f"no reference: {exc}"))
    return results
