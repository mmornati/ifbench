"""Deterministic checks for Playwright tasks.

Read tasks compare the answer with FACTS computed from the seeded data; write tasks
read the tenant's state back from the app, never from the page the agent saw.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from decimal import Decimal, InvalidOperation
from typing import Any

from ..base import CheckResult
from .data import FACTS

CheckFn = Callable[[dict[str, Any], str, Any], CheckResult]
REGISTRY: dict[str, CheckFn] = {}
_NUMBER = re.compile(r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?(?![\w])")


def check(name: str) -> Callable[[CheckFn], CheckFn]:
    def deco(fn: CheckFn) -> CheckFn:
        REGISTRY[name] = fn
        return fn

    return deco


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", str(text)).strip().lower()


def numbers(text: str) -> list[Decimal]:
    out = []
    for raw in _NUMBER.findall(text.replace("€", " ")):
        try:
            out.append(Decimal(raw.replace(",", "")))
        except InvalidOperation:
            continue
    return out


@check("answer_fact")
def answer_fact(state: dict[str, Any], answer: str, arg: Any) -> CheckResult:
    """The answer states FACTS[name]: a number (within `tolerance`) or a text."""
    name, tol = (arg, None) if isinstance(arg, str) else (arg["fact"], arg.get("tolerance"))
    expected = FACTS[name]
    if isinstance(expected, int | float) and not isinstance(expected, bool):
        tol = Decimal(str(tol if tol is not None else 0.005))
        ok = any(abs(n - Decimal(str(expected))) <= tol for n in numbers(answer))
    else:
        ok = _norm(expected) in _norm(answer)
    return CheckResult("answer_fact", ok, f"expected {expected!r}")


@check("answer_any")
def answer_any(state: dict[str, Any], answer: str, arg: list[str]) -> CheckResult:
    """The answer contains one of the accepted spellings (e.g. two date formats)."""
    values = [str(FACTS.get(a, a)) for a in arg]
    ok = any(_norm(v) in _norm(answer) for v in values)
    return CheckResult("answer_any", ok, f"expected one of {values}")


def lookup(state: Any, path: str) -> Any:
    for key in path.split("."):
        if isinstance(state, list):
            state = state[int(key)]
        elif isinstance(state, dict):
            state = state.get(key)
        else:
            return None
    return state


@check("state")
def state_equals(state: dict[str, Any], answer: str, arg: dict[str, Any]) -> CheckResult:
    """Every `path: value` pair matches the app state (strings compared case-insensitively)."""
    wrong = []
    for path, want in arg.items():
        got = lookup(state, path)
        same = _norm(got) == _norm(want) if isinstance(want, str) else got == want
        if not same:
            wrong.append(f"{path}={got!r} (want {want!r})")
    return CheckResult("state", not wrong, "; ".join(wrong))


@check("state_contains")
def state_contains(state: dict[str, Any], answer: str, arg: dict[str, str]) -> CheckResult:
    """The text at each path contains the given text."""
    wrong = [
        f"{p}={lookup(state, p)!r}" for p, want in arg.items()
        if _norm(want) not in _norm(lookup(state, p) or "")
    ]  # fmt: skip
    return CheckResult("state_contains", not wrong, "; ".join(wrong))


@check("ticket")
def ticket(state: dict[str, Any], answer: str, arg: dict[str, str]) -> CheckResult:
    """Exactly one support ticket, whose fields contain the given texts."""
    tickets = state.get("tickets", [])
    if len(tickets) != 1:
        return CheckResult("ticket", False, f"{len(tickets)} tickets, want 1")
    t = tickets[0]
    wrong = [f"{k}={t.get(k)!r}" for k, v in arg.items() if _norm(v) not in _norm(t.get(k, ""))]
    return CheckResult("ticket", not wrong, "; ".join(wrong))


@check("new_order")
def new_order(state: dict[str, Any], answer: str, arg: dict[str, Any]) -> CheckResult:
    """One order placed during the task, with exactly these items and this shipping."""
    new = [o for k, o in state["orders"].items() if int(k) > 1012]
    if len(new) != 1:
        return CheckResult("new_order", False, f"{len(new)} new orders, want 1")
    o = new[0]
    items = {s: q for s, q in o["items"]}
    wrong = []
    if items != arg["items"]:
        wrong.append(f"items={items}")
    if o["shipping"] != arg["shipping"]:
        wrong.append(f"shipping={o['shipping']}")
    for word in arg.get("address_contains", []):
        if _norm(word) not in _norm(o["address"]):
            wrong.append(f"address={o['address']!r}")
            break
    return CheckResult("new_order", not wrong, "; ".join(wrong))


@check("unchanged_orders")
def unchanged_orders(state: dict[str, Any], answer: str, arg: list[str]) -> CheckResult:
    """Orders other than those listed keep their seeded status and instructions."""
    from .data import ORDERS

    changed = [
        str(o.id) for o in ORDERS
        if str(o.id) not in arg and (
            state["orders"][str(o.id)]["status"] != o.status
            or state["orders"][str(o.id)]["instructions"]
        )
    ]  # fmt: skip
    return CheckResult("unchanged_orders", not changed, f"changed: {changed}" if changed else "")


def run_checks(
    state: dict[str, Any], answer: str, checks: list[dict[str, Any]]
) -> list[CheckResult]:
    results = []
    for spec in checks:
        ((name, arg),) = spec.items()
        results.append(REGISTRY[name](state, answer, arg))
    return results
