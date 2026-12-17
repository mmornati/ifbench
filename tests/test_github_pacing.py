"""The GitHub client paces writes and waits out secondary rate limits."""

from __future__ import annotations

import asyncio
import time

import httpx

from ifbench.pairs.github.client import GitHubClient


def client(handler, monkeypatch, interval="0.2") -> GitHubClient:
    monkeypatch.setenv("IFBENCH_GITHUB_WRITE_INTERVAL", interval)
    gh = GitHubClient("t")
    gh._http = httpx.AsyncClient(
        base_url="https://api.test", transport=httpx.MockTransport(handler)
    )
    return gh


def test_writes_are_spaced(monkeypatch):
    stamps = []

    def handler(request):
        stamps.append(time.monotonic())
        return httpx.Response(201, json={"number": 1})

    gh = client(handler, monkeypatch)

    async def go():
        await asyncio.gather(*(gh.create_issue("o/r", f"t{i}", "", []) for i in range(3)))

    asyncio.run(go())
    gaps = [b - a for a, b in zip(stamps, stamps[1:], strict=False)]
    assert all(g >= 0.19 for g in gaps), gaps


def test_secondary_limit_is_retried(monkeypatch):
    calls = []

    def handler(request):
        calls.append(request.method)
        if len(calls) == 1:
            return httpx.Response(
                403,
                headers={"retry-after": "0"},
                json={"message": "You have exceeded a secondary rate limit."},
            )
        return httpx.Response(201, json={"number": 7})

    gh = client(handler, monkeypatch, interval="0")
    assert asyncio.run(gh.create_issue("o/r", "t", "", [])) == 7
    assert calls == ["POST", "POST"]


def test_other_403_is_not_retried(monkeypatch):
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(403, json={"message": "Resource not accessible by integration"})

    gh = client(handler, monkeypatch, interval="0")
    try:
        asyncio.run(gh.create_issue("o/r", "t", "", []))
    except httpx.HTTPStatusError:
        pass
    assert calls == [1]
