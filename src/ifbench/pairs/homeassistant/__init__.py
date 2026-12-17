"""Home Assistant pair: ha-mcp vs hass-cli, against a throwaway Home Assistant.

Point IFBENCH_HASS_URL and IFBENCH_HASS_TOKEN at a Home Assistant running the
`demo` integration (scripts/start_homeassistant.sh starts one). ifbench adds the
areas the suite needs, puts the demo devices in their baseline state, and puts
them back after every write task. Never point it at your real home: write tasks
switch lights, locks and covers.
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Any

from ..base import CheckResult, Pair, PairEnv
from .checks import run_checks
from .fixture import HaFixture
from .ha import HomeAssistant

PAIR_DIR = Path(__file__).parent
URL_ENV = "IFBENCH_HASS_URL"
TOKEN_ENV = "IFBENCH_HASS_TOKEN"


class HomeAssistantEnv(PairEnv):
    def __init__(
        self, url: str | None = None, token: str | None = None, keep: bool = False, **_: Any
    ):
        url = url or os.environ.get(URL_ENV)
        token = token or os.environ.get(TOKEN_ENV)
        if not url or not token:
            raise RuntimeError(
                f"Set {URL_ENV} and {TOKEN_ENV} to a throwaway Home Assistant running the demo "
                "integration (scripts/start_homeassistant.sh starts one and prints both). "
                "Write tasks change lights, locks and covers, so never use your real home."
            )
        self.ha = HomeAssistant(url, token)
        self.keep = keep
        self._ready = False
        self.credentials = {"url": self.ha.url, "token": token}

    async def _setup(self) -> None:
        if not self._ready:
            await self.ha.ensure_areas()
            await asyncio.to_thread(self.ha.reset)
            self._ready = True

    async def fixture(self, kind: str, reuse: str | None = None) -> HaFixture:
        await self._setup()
        # Every task starts from the baseline (a read run can leave a light toggled too).
        await asyncio.to_thread(self.ha.reset)
        return HaFixture(kind=kind)

    def fixture_from_json(self, raw: str) -> HaFixture:
        return HaFixture.from_json(raw)

    async def check(
        self, fixture: HaFixture, answer: str, checks: list[dict[str, Any]]
    ) -> list[CheckResult]:
        return await asyncio.to_thread(run_checks, self.ha, answer, checks)

    async def cleanup(self, fixture: HaFixture) -> None:
        if not self.keep:
            await asyncio.to_thread(self.ha.reset)


def make_env(dry_run: bool = False, keep: bool = False, **kwargs: Any) -> HomeAssistantEnv:
    # A dry run still needs the instance: only the model is mocked.
    return HomeAssistantEnv(keep=keep, **kwargs)


PAIR = Pair(name="homeassistant", dir=PAIR_DIR, make_env=make_env)

__all__ = ["PAIR", "PAIR_DIR", "HaFixture", "HomeAssistantEnv"]
