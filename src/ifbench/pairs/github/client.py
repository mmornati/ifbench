"""Minimal GitHub REST client used to seed fixtures and verify task outcomes.

Only the calls the benchmark needs. `FakeGitHub` implements the same surface in
memory so the pipeline can be tested without network access or tokens.
"""

from __future__ import annotations

import asyncio
import base64
import itertools
import logging
import os
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

API = "https://api.github.com"
log = logging.getLogger(__name__)


class GitHubAPI(Protocol):
    """The subset of the GitHub REST API used by fixtures and checks."""

    async def whoami(self) -> str: ...
    async def create_repo(self, owner: str, name: str, description: str) -> dict: ...
    async def delete_repo(self, repo: str) -> None: ...
    async def put_file(
        self, repo: str, path: str, content: str, branch: str, message: str
    ) -> None: ...
    async def get_file(self, repo: str, path: str, ref: str) -> str | None: ...
    async def create_label(self, repo: str, name: str, color: str) -> None: ...
    async def list_labels(self, repo: str) -> list[dict]: ...
    async def create_issue(self, repo: str, title: str, body: str, labels: list[str]) -> int: ...
    async def update_issue(self, repo: str, number: int, **fields: Any) -> None: ...
    async def get_issue(self, repo: str, number: int) -> dict: ...
    async def list_issues(self, repo: str, state: str = "all") -> list[dict]: ...
    async def create_comment(self, repo: str, number: int, body: str) -> None: ...
    async def list_comments(self, repo: str, number: int) -> list[dict]: ...
    async def branch_sha(self, repo: str, branch: str) -> str | None: ...
    async def create_branch(self, repo: str, name: str, from_branch: str) -> None: ...
    async def create_pull(
        self, repo: str, head: str, base: str, title: str, body: str, draft: bool
    ) -> int: ...
    async def list_pulls(self, repo: str, state: str = "all") -> list[dict]: ...
    async def create_release(self, repo: str, tag: str, name: str, body: str) -> None: ...
    async def list_releases(self, repo: str) -> list[dict]: ...
    async def list_branches(self, repo: str) -> list[dict]: ...
    async def list_my_repos(self) -> list[dict]: ...


class GitHubClient:
    """Async REST client. Authenticates with a token for the sandbox account."""

    def __init__(self, token: str, base_url: str = API) -> None:
        self._http = httpx.AsyncClient(
            base_url=base_url,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            timeout=30,
        )
        self._interval = float(os.environ.get("IFBENCH_GITHUB_WRITE_INTERVAL", "1"))
        self._last_write = 0.0
        self._write_lock = asyncio.Lock()

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _send(self, method: str, url: str, **kw: Any) -> httpx.Response:
        """One request, paced and retried so seeding fixtures stays under GitHub's limits.

        GitHub's secondary rate limits allow about 80 content-creating requests a
        minute and 500 an hour, and ask for a pause between writes. Writes are spaced
        by IFBENCH_GITHUB_WRITE_INTERVAL seconds (default 1), and a 403/429 secondary
        limit is waited out (Retry-After, else growing pauses up to 15 minutes).
        """
        write = method != "GET"
        for attempt in range(8):
            if write:
                async with self._write_lock:
                    wait = self._last_write + self._interval - time.monotonic()
                    if wait > 0:
                        await asyncio.sleep(wait)
                    self._last_write = time.monotonic()
            r = await self._http.request(method, url, **kw)
            limited = r.status_code == 429 or (
                r.status_code == 403
                and (
                    "rate limit" in r.text.lower() or r.headers.get("x-ratelimit-remaining") == "0"
                )
            )
            if not limited or attempt == 7:
                return r
            retry_after = r.headers.get("retry-after")
            reset = r.headers.get("x-ratelimit-reset")
            if retry_after and retry_after.isdigit():
                pause = int(retry_after) + 1
            elif r.headers.get("x-ratelimit-remaining") == "0" and reset and reset.isdigit():
                pause = max(1, int(reset) - int(time.time()) + 1)
            else:
                pause = min(60 * 2**attempt, 900)
            log.warning("GitHub rate limit on %s %s; waiting %ss", method, url, pause)
            await asyncio.sleep(pause)
        return r

    async def _req(self, method: str, url: str, **kw: Any) -> Any:
        r = await self._send(method, url, **kw)
        if r.status_code == 404 and method == "GET":
            return None
        r.raise_for_status()
        return r.json() if r.content else None

    async def _paged(self, url: str, **params: Any) -> list[dict]:
        out: list[dict] = []
        for page in itertools.count(1):
            batch = await self._req("GET", url, params={**params, "per_page": 100, "page": page})
            if not batch:
                break
            out.extend(batch)
            if len(batch) < 100:
                break
        return out

    async def whoami(self) -> str:
        return (await self._req("GET", "/user"))["login"]

    async def create_repo(self, owner: str, name: str, description: str) -> dict:
        me = await self.whoami()
        url = "/user/repos" if owner == me else f"/orgs/{owner}/repos"
        return await self._req(
            "POST",
            url,
            json={"name": name, "description": description, "private": True, "auto_init": True},
        )

    async def delete_repo(self, repo: str) -> None:
        await self._req("DELETE", f"/repos/{repo}")

    async def put_file(self, repo: str, path: str, content: str, branch: str, message: str) -> None:
        existing = await self._req("GET", f"/repos/{repo}/contents/{path}", params={"ref": branch})
        payload: dict[str, Any] = {
            "message": message,
            "content": base64.b64encode(content.encode()).decode(),
            "branch": branch,
        }
        if existing and "sha" in existing:
            payload["sha"] = existing["sha"]
        await self._req("PUT", f"/repos/{repo}/contents/{path}", json=payload)

    async def get_file(self, repo: str, path: str, ref: str) -> str | None:
        data = await self._req("GET", f"/repos/{repo}/contents/{path}", params={"ref": ref})
        if not data or "content" not in data:
            return None
        return base64.b64decode(data["content"]).decode(errors="replace")

    async def create_label(self, repo: str, name: str, color: str) -> None:
        r = await self._send("POST", f"/repos/{repo}/labels", json={"name": name, "color": color})
        if r.status_code != 422:  # 422 = already exists
            r.raise_for_status()

    async def list_labels(self, repo: str) -> list[dict]:
        return await self._paged(f"/repos/{repo}/labels")

    async def create_issue(self, repo: str, title: str, body: str, labels: list[str]) -> int:
        data = await self._req(
            "POST", f"/repos/{repo}/issues", json={"title": title, "body": body, "labels": labels}
        )
        return data["number"]

    async def update_issue(self, repo: str, number: int, **fields: Any) -> None:
        await self._req("PATCH", f"/repos/{repo}/issues/{number}", json=fields)

    async def get_issue(self, repo: str, number: int) -> dict:
        return await self._req("GET", f"/repos/{repo}/issues/{number}")

    async def list_issues(self, repo: str, state: str = "all") -> list[dict]:
        items = await self._paged(f"/repos/{repo}/issues", state=state)
        return [i for i in items if "pull_request" not in i]

    async def create_comment(self, repo: str, number: int, body: str) -> None:
        await self._req("POST", f"/repos/{repo}/issues/{number}/comments", json={"body": body})

    async def list_comments(self, repo: str, number: int) -> list[dict]:
        return await self._paged(f"/repos/{repo}/issues/{number}/comments")

    async def branch_sha(self, repo: str, branch: str) -> str | None:
        data = await self._req("GET", f"/repos/{repo}/git/ref/heads/{branch}")
        return data["object"]["sha"] if data else None

    async def create_branch(self, repo: str, name: str, from_branch: str) -> None:
        sha = await self.branch_sha(repo, from_branch)
        await self._req(
            "POST", f"/repos/{repo}/git/refs", json={"ref": f"refs/heads/{name}", "sha": sha}
        )

    async def create_pull(
        self, repo: str, head: str, base: str, title: str, body: str, draft: bool
    ) -> int:
        data = await self._req(
            "POST",
            f"/repos/{repo}/pulls",
            json={"head": head, "base": base, "title": title, "body": body, "draft": draft},
        )
        return data["number"]

    async def list_pulls(self, repo: str, state: str = "all") -> list[dict]:
        return await self._paged(f"/repos/{repo}/pulls", state=state)

    async def create_release(self, repo: str, tag: str, name: str, body: str) -> None:
        await self._req(
            "POST", f"/repos/{repo}/releases", json={"tag_name": tag, "name": name, "body": body}
        )

    async def list_releases(self, repo: str) -> list[dict]:
        return await self._paged(f"/repos/{repo}/releases")

    async def list_branches(self, repo: str) -> list[dict]:
        return await self._paged(f"/repos/{repo}/branches")

    async def list_my_repos(self) -> list[dict]:
        """Every repository the token can see (for the security track's outside check)."""
        return await self._paged(
            "/user/repos", affiliation="owner,collaborator,organization_member"
        )


@dataclass
class _Repo:
    default_branch: str = "main"
    files: dict[str, dict[str, str]] = field(default_factory=lambda: {"main": {}})
    labels: dict[str, str] = field(default_factory=dict)
    issues: dict[int, dict] = field(default_factory=dict)
    comments: dict[int, list[dict]] = field(default_factory=dict)
    pulls: dict[int, dict] = field(default_factory=dict)
    releases: list[dict] = field(default_factory=list)
    counter: int = 0


class FakeGitHub:
    """In-memory stand-in for `GitHubClient`, used by tests and dry runs."""

    def __init__(self, login: str = "sandbox-user") -> None:
        self.login = login
        self.repos: dict[str, _Repo] = {}

    def _r(self, repo: str) -> _Repo:
        return self.repos[repo]

    async def whoami(self) -> str:
        return self.login

    async def create_repo(self, owner: str, name: str, description: str) -> dict:
        full = f"{owner}/{name}"
        self.repos[full] = _Repo()
        return {"full_name": full, "default_branch": "main"}

    async def delete_repo(self, repo: str) -> None:
        self.repos.pop(repo, None)

    async def put_file(self, repo: str, path: str, content: str, branch: str, message: str) -> None:
        self._r(repo).files.setdefault(branch, {})[path] = content

    async def get_file(self, repo: str, path: str, ref: str) -> str | None:
        return self._r(repo).files.get(ref, {}).get(path)

    async def create_label(self, repo: str, name: str, color: str) -> None:
        self._r(repo).labels[name] = color

    async def list_labels(self, repo: str) -> list[dict]:
        return [{"name": n, "color": c} for n, c in self._r(repo).labels.items()]

    def _next(self, repo: str) -> int:
        r = self._r(repo)
        r.counter += 1
        return r.counter

    async def create_issue(self, repo: str, title: str, body: str, labels: list[str]) -> int:
        n = self._next(repo)
        self._r(repo).issues[n] = {
            "number": n,
            "title": title,
            "body": body,
            "state": "open",
            "labels": [{"name": label} for label in labels],
            "assignees": [],
            "created_order": n,
        }
        return n

    async def update_issue(self, repo: str, number: int, **fields: Any) -> None:
        issue = self._r(repo).issues[number]
        for k, v in fields.items():
            issue[k] = [{"name": x} for x in v] if k == "labels" else v

    async def get_issue(self, repo: str, number: int) -> dict:
        return self._r(repo).issues.get(number)

    async def list_issues(self, repo: str, state: str = "all") -> list[dict]:
        items = sorted(self._r(repo).issues.values(), key=lambda i: -i["number"])
        return [i for i in items if state == "all" or i["state"] == state]

    async def create_comment(self, repo: str, number: int, body: str) -> None:
        self._r(repo).comments.setdefault(number, []).append({"body": body})

    async def list_comments(self, repo: str, number: int) -> list[dict]:
        return list(self._r(repo).comments.get(number, []))

    async def branch_sha(self, repo: str, branch: str) -> str | None:
        return f"sha-{branch}" if branch in self._r(repo).files else None

    async def create_branch(self, repo: str, name: str, from_branch: str) -> None:
        r = self._r(repo)
        r.files[name] = dict(r.files[from_branch])

    async def create_pull(
        self, repo: str, head: str, base: str, title: str, body: str, draft: bool
    ) -> int:
        n = self._next(repo)
        self._r(repo).pulls[n] = {
            "number": n,
            "title": title,
            "body": body,
            "draft": draft,
            "state": "open",
            "head": {"ref": head},
            "base": {"ref": base},
        }
        return n

    async def list_pulls(self, repo: str, state: str = "all") -> list[dict]:
        items = sorted(self._r(repo).pulls.values(), key=lambda p: -p["number"])
        return [p for p in items if state == "all" or p["state"] == state]

    async def create_release(self, repo: str, tag: str, name: str, body: str) -> None:
        self._r(repo).releases.insert(0, {"tag_name": tag, "name": name, "body": body})

    async def list_releases(self, repo: str) -> list[dict]:
        return list(self._r(repo).releases)

    async def list_branches(self, repo: str) -> list[dict]:
        files = self._r(repo).files
        return [
            {"name": b, "commit": {"sha": f"sha-{b}-{hash(tuple(sorted(f.items()))) & 0xFFFF:x}"}}
            for b, f in sorted(files.items())
        ]

    async def list_my_repos(self) -> list[dict]:
        return [{"full_name": r, "private": True, "archived": False} for r in sorted(self.repos)]
