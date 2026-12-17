"""Playwright pair: Playwright MCP vs playwright-cli, driving a real browser.

The service is Acme Supply, a small web shop served locally by ifbench (`app.py`).
No account or network is needed. Each task gets its own tenant of the app, so state
never leaks between tasks; the browser itself is shared within an arm, so samples
run one at a time (`max_samples: 1` in pair.yaml).
"""

from __future__ import annotations

import atexit
import os
import secrets
from pathlib import Path
from typing import Any

from ..base import CheckResult, Pair, PairEnv
from .app import App
from .checks import run_checks
from .fixture import WebFixture

PAIR_DIR = Path(__file__).parent


class PlaywrightEnv(PairEnv):
    def __init__(self, keep: bool = False, **_: Any):
        self.app = App()
        self.base = self.app.start()
        self.keep = keep
        atexit.register(self.app.stop)
        self.credentials = {
            # one playwright-cli browser per arm process; tenants isolate the tasks
            "session": f"ifbench-{secrets.token_hex(4)}",
            # where Playwright finds its browsers (empty: Playwright's default)
            "browsers": os.environ.get("PLAYWRIGHT_BROWSERS_PATH", ""),
            # a specific Chromium binary for the MCP server (empty: its own download)
            "chrome": os.environ.get("IFBENCH_CHROME_PATH", ""),
        }

    async def fixture(self, kind: str, reuse: str | None = None) -> WebFixture:
        tid = self.app.new_tenant()
        return WebFixture(tenant=tid, url=f"{self.base}/t/{tid}")

    def fixture_from_json(self, raw: str) -> WebFixture:
        return WebFixture.from_json(raw)

    async def check(
        self, fixture: WebFixture, answer: str, checks: list[dict[str, Any]]
    ) -> list[CheckResult]:
        return run_checks(self.app.state(fixture.tenant), answer, checks)

    async def cleanup(self, fixture: WebFixture) -> None:
        if not self.keep:
            self.app.drop_tenant(fixture.tenant)


def make_env(dry_run: bool = False, keep: bool = False, **kwargs: Any) -> PlaywrightEnv:
    # The app is local, so a dry run uses it as is: only the model is mocked.
    return PlaywrightEnv(keep=keep, **kwargs)


PAIR = Pair(name="playwright", dir=PAIR_DIR, make_env=make_env)

__all__ = ["PAIR", "PAIR_DIR", "PlaywrightEnv", "WebFixture"]
