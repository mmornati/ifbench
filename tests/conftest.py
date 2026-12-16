import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def fake_mcp_command(monkeypatch):
    cmd = f"{sys.executable} {ROOT / 'tests' / 'fake_mcp_server.py'}"
    monkeypatch.setenv("IFBENCH_GITHUB_MCP_COMMAND", cmd)
    return cmd
