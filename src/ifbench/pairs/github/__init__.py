"""GitHub pair: github-mcp-server vs the gh CLI."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Any

import yaml

from .client import FakeGitHub, GitHubAPI, GitHubClient
from .fixture import FixtureState, load_spec, seed

PAIR_DIR = Path(__file__).parent
TOKEN_ENV = "IFBENCH_GITHUB_TOKEN"
OWNER_ENV = "IFBENCH_GITHUB_OWNER"
CACHE_DIR = Path(os.environ.get("IFBENCH_CACHE", ".ifbench"))


def load_pair() -> dict[str, Any]:
    return yaml.safe_load((PAIR_DIR / "pair.yaml").read_text())


def load_tasks(selection: str | list[str] = "all") -> list[dict[str, Any]]:
    tasks: list[dict[str, Any]] = []
    for path in sorted((PAIR_DIR / "tasks").glob("*.yaml")):
        kind = path.stem  # read / write
        for item in yaml.safe_load(path.read_text()) or []:
            tasks.append({"kind": kind, **item})
    if selection == "all":
        return tasks
    wanted = selection.split(",") if isinstance(selection, str) else selection
    by_prefix = [t for t in tasks if any(t["id"] == w or t["id"].startswith(w) for w in wanted)]
    if not by_prefix:
        raise ValueError(f"no tasks match {selection!r}")
    return by_prefix


class GitHubEnv:
    """Owns the API client and the fixture repositories for one evaluation."""

    def __init__(self, dry_run: bool = False, owner: str | None = None, keep: bool = False):
        self.dry_run = dry_run
        self.keep = keep
        if dry_run:
            self.token = "dry-run-token"
            self.api: GitHubAPI = FakeGitHub()
        else:
            token = os.environ.get(TOKEN_ENV)
            if not token:
                raise RuntimeError(
                    f"Set {TOKEN_ENV} to a token for a sandbox GitHub account "
                    "(it creates and deletes repositories). Use --dry-run to test without one."
                )
            self.token = token
            self.api = GitHubClient(token)
        self._owner = owner or os.environ.get(OWNER_ENV)
        self._shared: FixtureState | None = None
        self._lock = asyncio.Lock()

    async def owner(self) -> str:
        if not self._owner:
            self._owner = await self.api.whoami()
        return self._owner

    async def shared_fixture(self, reuse: str | None = None) -> FixtureState:
        """One seeded repository for all read tasks, cached on disk between runs."""
        async with self._lock:
            if self._shared:
                return self._shared
            if reuse and not self.dry_run:
                cached = CACHE_DIR / "fixtures" / f"{reuse.replace('/', '__')}.json"
                if not cached.exists():
                    raise RuntimeError(f"no cached fixture state for {reuse} in {cached}")
                self._shared = FixtureState.from_json(cached.read_text())
                return self._shared
            self._shared = await seed(self.api, await self.owner(), spec=load_spec())
            if not self.dry_run:
                path = CACHE_DIR / "fixtures" / f"{self._shared.repo.replace('/', '__')}.json"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(self._shared.to_json())
            return self._shared

    async def fresh_fixture(self) -> FixtureState:
        return await seed(self.api, await self.owner(), spec=load_spec())

    async def cleanup(self, state: FixtureState) -> None:
        if not self.keep:
            await self.api.delete_repo(state.repo)


__all__ = ["GitHubEnv", "FixtureState", "load_pair", "load_tasks", "PAIR_DIR"]
