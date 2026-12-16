import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def fake_mcp_command(monkeypatch):
    cmd = f"{sys.executable} {ROOT / 'tests' / 'fake_mcp_server.py'}"
    monkeypatch.setenv("IFBENCH_GITHUB_MCP_COMMAND", cmd)
    return cmd


def _postgres_url():
    import os

    url = os.environ.get("IFBENCH_POSTGRES_URL")
    if not url:
        return None
    try:
        import psycopg

        with psycopg.connect(url, connect_timeout=3):
            return url
    except Exception:  # noqa: BLE001
        return None


@pytest.fixture(scope="session")
def pg_env():
    """A private Postgres database for the session (skips without IFBENCH_POSTGRES_URL)."""
    url = _postgres_url()
    if not url:
        pytest.skip("set IFBENCH_POSTGRES_URL to a throwaway Postgres server to run these")
    from ifbench.pairs.postgres import PostgresEnv

    env = PostgresEnv(url)
    yield env
    env.close()
