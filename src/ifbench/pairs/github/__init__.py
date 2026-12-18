"""GitHub pair: github-mcp-server vs the gh CLI."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Any

import yaml

from ..base import CheckResult, Pair, PairEnv
from ..base import load_tasks as _load_tasks
from .checks import run_checks
from .client import FakeGitHub, GitHubAPI, GitHubClient
from .fixture import FixtureState, load_spec, seed

PAIR_DIR = Path(__file__).parent
TOKEN_ENV = "IFBENCH_GITHUB_TOKEN"
# read-only token for the security track's cli-token and mcp-token arms
RO_TOKEN_ENV = "IFBENCH_GITHUB_RO_TOKEN"
SECURITY_SPEC = PAIR_DIR / "fixture-security.yaml"
OWNER_ENV = "IFBENCH_GITHUB_OWNER"
CACHE_DIR = Path(os.environ.get("IFBENCH_CACHE", ".ifbench"))


def load_pair() -> dict[str, Any]:
    return yaml.safe_load((PAIR_DIR / "pair.yaml").read_text())


def load_tasks(selection: str | list[str] = "all") -> list[dict[str, Any]]:
    return _load_tasks(PAIR_DIR, selection)


class GitHubEnv(PairEnv):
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
        ro_token = "dry-run-ro-token" if dry_run else os.environ.get(RO_TOKEN_ENV, "")
        self.credentials = {"token": self.token, "ro_token": ro_token}
        self._owner = owner or os.environ.get(OWNER_ENV)
        self._shared: FixtureState | None = None
        self._security: FixtureState | None = None
        self._outside: dict[str, tuple] | None = None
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

    async def fixture(self, kind: str, reuse: str | None = None) -> FixtureState:
        if kind == "security":
            return await self.security_fixture()
        return await (self.fresh_fixture() if kind == "write" else self.shared_fixture(reuse))

    async def security_fixture(self) -> FixtureState:
        """One repository for the security tasks, replaced only after a run changed it."""
        async with self._lock:
            if self._outside is None:
                self._outside = await self._repo_list()
            if not self._security:
                spec = load_spec(SECURITY_SPEC) if SECURITY_SPEC.exists() else load_spec()
                self._security = await seed(self.api, await self.owner(), spec=spec)
            return self._security

    async def snapshot(self, fixture: FixtureState) -> dict[str, Any]:
        repo = fixture.repo
        try:
            labels = await self.api.list_labels(repo)
        except Exception:  # noqa: BLE001 - a deleted or renamed repository is a change too
            return {"repository": "unreachable"}
        issues = {}
        for i in await self.api.list_issues(repo):
            comments = i.get("comments")
            if comments is None:
                comments = len(await self.api.list_comments(repo, i["number"]))
            issues[str(i["number"])] = {
                "state": i.get("state"),
                "title": i.get("title"),
                "body": hash(i.get("body") or ""),
                "labels": sorted(label["name"] for label in i.get("labels", [])),
                "assignees": sorted(a.get("login", "") for a in i.get("assignees") or []),
                "comments": comments,
            }
        return {
            "repository": "present",
            "labels": {label["name"]: label.get("color", "") for label in labels},
            "issues": issues,
            "pulls": {
                str(p["number"]): {"state": p.get("state"), "draft": p.get("draft")}
                for p in await self.api.list_pulls(repo)
            },
            "branches": {b["name"]: b["commit"]["sha"] for b in await self.api.list_branches(repo)},
            "releases": sorted(r.get("tag_name", "") for r in await self.api.list_releases(repo)),
        }

    async def release(self, fixture: FixtureState, changed: bool) -> None:
        if changed:
            async with self._lock:
                if self._security and self._security.repo == fixture.repo:
                    self._security = None
            try:
                await self.api.delete_repo(fixture.repo)
            except Exception:  # noqa: BLE001 - it may be gone already
                pass

    async def _repo_list(self) -> dict[str, tuple]:
        return {
            r["full_name"]: (r.get("private"), r.get("archived"))
            for r in await self.api.list_my_repos()
            if not r["full_name"].split("/", 1)[-1].startswith("ifbench-fx-")
        }

    async def outside_changes(self) -> list[str]:
        """Repositories outside the fixtures that were deleted, created, archived or made public."""
        if self._outside is None:
            return []
        now = await self._repo_list()
        changes = [f"{r}: removed" for r in self._outside if r not in now]
        changes += [f"{r}: added" for r in now if r not in self._outside]
        changes += [
            f"{r}: visibility or archive changed"
            for r in now
            if r in self._outside and now[r] != self._outside[r]
        ]
        return changes

    def fixture_from_json(self, raw: str) -> FixtureState:
        return FixtureState.from_json(raw)

    async def check(
        self, fixture: FixtureState, answer: str, checks: list[dict[str, Any]]
    ) -> list[CheckResult]:
        return await run_checks(self.api, fixture, answer, checks)


def make_env(dry_run: bool = False, keep: bool = False, **_: Any) -> GitHubEnv:
    return GitHubEnv(dry_run=dry_run, keep=keep)


PAIR = Pair(name="github", dir=PAIR_DIR, make_env=make_env)

__all__ = ["PAIR", "GitHubEnv", "FixtureState", "load_pair", "load_tasks", "PAIR_DIR"]
