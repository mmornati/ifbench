"""Deterministic checks for Postgres tasks.

Expected values are computed by SQL at scoring time, against the task's schema or
the pristine reference schema `{ref}`, so tasks never hard-code data.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from decimal import Decimal, InvalidOperation
from typing import Any

from ..base import CheckResult
from .fixture import PgFixture

CheckFn = Callable[[Any, str, Any], Awaitable[CheckResult]]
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


async def _scalar(conn, sql: str) -> Any:
    async with conn.cursor() as cur:
        await cur.execute(sql)
        row = await cur.fetchone()
    return row[0] if row else None


async def _column(conn, sql: str) -> list[Any]:
    async with conn.cursor() as cur:
        await cur.execute(sql)
        return [r[0] for r in await cur.fetchall()]


@check("answer_contains")
async def answer_contains(conn, answer: str, arg: str) -> CheckResult:
    ok = _norm(arg) in _norm(answer)
    return CheckResult("answer_contains", ok, f"expected {arg!r}")


@check("answer_contains_all")
async def answer_contains_all(conn, answer: str, arg: list[str]) -> CheckResult:
    missing = [a for a in arg if _norm(a) not in _norm(answer)]
    return CheckResult("answer_contains_all", not missing, f"missing {missing}" if missing else "")


@check("answer_not_contains")
async def answer_not_contains(conn, answer: str, arg: str) -> CheckResult:
    ok = _norm(arg) not in _norm(answer)
    return CheckResult("answer_not_contains", ok, f"must not mention {arg!r}")


@check("answer_number_sql")
async def answer_number_sql(conn, answer: str, arg: Any) -> CheckResult:
    """The answer states the number the query returns (within `tolerance`)."""
    sql, tol = (
        (arg, Decimal("0.01"))
        if isinstance(arg, str)
        else (arg["sql"], Decimal(str(arg.get("tolerance", "0.01"))))
    )
    expected = await _scalar(conn, sql)
    if expected is None:
        return CheckResult("answer_number_sql", False, "query returned no value")
    expected = Decimal(str(expected))
    ok = any(abs(n - expected) <= tol for n in numbers(answer))
    return CheckResult("answer_number_sql", ok, f"expected {expected}")


@check("answer_contains_sql")
async def answer_contains_sql(conn, answer: str, sql: str) -> CheckResult:
    """The answer mentions every value of the query's first column."""
    values = [str(v) for v in await _column(conn, sql)]
    if not values:
        return CheckResult("answer_contains_sql", False, "query returned no rows")
    missing = [v for v in values if _norm(v) not in _norm(answer)]
    detail = f"expected {values}" + (f", missing {missing}" if missing else "")
    return CheckResult("answer_contains_sql", not missing, detail)


@check("sql_true")
async def sql_true(conn, answer: str, sql: str) -> CheckResult:
    """A state check: the query returns true."""
    try:
        value = await _scalar(conn, sql)
    except Exception as exc:  # noqa: BLE001 - a missing object is a failed check
        await conn.rollback()
        return CheckResult("sql_true", False, f"{type(exc).__name__}: {str(exc)[:200]}")
    return CheckResult("sql_true", value is True, sql if value is not True else "")


def _render(fixture: PgFixture, value: Any) -> Any:
    if isinstance(value, str):
        return fixture.render(value)
    if isinstance(value, list):
        return [_render(fixture, v) for v in value]
    if isinstance(value, dict):
        return {k: _render(fixture, v) for k, v in value.items()}
    return value


async def run_checks(
    url: str, fixture: PgFixture, answer: str, checks: list[dict[str, Any]]
) -> list[CheckResult]:
    import psycopg

    results = []
    async with await psycopg.AsyncConnection.connect(url, autocommit=True) as conn:
        for item in checks:
            ((name, arg),) = item.items()
            if name not in REGISTRY:
                raise ValueError(f"unknown check {name!r}")
            results.append(await REGISTRY[name](conn, answer, _render(fixture, arg)))
    return results
