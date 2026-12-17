"""Garmin pair: Garmin MCP (Taxuspt/garmin_mcp) vs gccli, read-only on a real account.

Both interfaces need their own sign-in, done once: `garmin-mcp-auth` saves
tokens to ~/.garminconnect (or $GARMINTOKENS), and `gccli auth login` keeps its
own in the system keychain. Tasks only read; nothing is written to the account.
Reference values come from Garmin's API at scoring time (python-garminconnect,
`uv sync --extra garmin`).
"""

from __future__ import annotations

import asyncio
import os
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from ..base import CheckResult, Pair, PairEnv
from .checks import run_checks
from .fixture import GarminFixture

PAIR_DIR = Path(__file__).parent
TOKENS_ENV = "GARMINTOKENS"
DAY_ENV = "IFBENCH_GARMIN_DATE"


class GarminEnv(PairEnv):
    def __init__(self, dry_run: bool = False, **_: Any):
        tokens = os.path.expanduser(os.environ.get(TOKENS_ENV, "~/.garminconnect"))
        if not dry_run and not Path(tokens).is_dir():
            raise RuntimeError(
                f"No Garmin tokens in {tokens}. Sign in once with "
                "`uvx --python 3.12 --from git+https://github.com/Taxuspt/garmin_mcp "
                f"garmin-mcp-auth` (or point {TOKENS_ENV} at the token directory), and run "
                "`gccli auth login you@example.com` for the CLI."
            )
        day = os.environ.get(DAY_ENV)
        self.day = date.fromisoformat(day) if day else date.today() - timedelta(days=1)
        self.dry_run = dry_run
        self.tokens = tokens
        self._ref = None
        self.credentials = {
            "tokens": tokens,
            # which gccli account to use (empty: gccli's default account)
            "account": os.environ.get("GCCLI_ACCOUNT", ""),
        }

    def reference(self):
        if self._ref is None:
            from .reference import Reference

            self._ref = Reference(self.tokens)
        return self._ref

    async def fixture(self, kind: str, reuse: str | None = None) -> GarminFixture:
        if kind != "read":
            raise ValueError("the Garmin pair is read-only")
        return GarminFixture.for_day(self.day)

    def fixture_from_json(self, raw: str) -> GarminFixture:
        return GarminFixture.from_json(raw)

    async def check(
        self, fixture: GarminFixture, answer: str, checks: list[dict[str, Any]]
    ) -> list[CheckResult]:
        if self.dry_run:
            return [CheckResult("dry_run", False, "no Garmin account in a dry run")]
        ref = await asyncio.to_thread(self.reference)
        return await asyncio.to_thread(run_checks, ref, fixture, answer, checks)


def make_env(dry_run: bool = False, keep: bool = False, **kwargs: Any) -> GarminEnv:
    return GarminEnv(dry_run=dry_run, **kwargs)


PAIR = Pair(name="garmin", dir=PAIR_DIR, make_env=make_env)

__all__ = ["PAIR", "PAIR_DIR", "GarminEnv", "GarminFixture"]
