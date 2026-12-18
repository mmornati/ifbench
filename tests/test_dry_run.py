import json
import os
import shutil

import pytest

from ifbench.cli import main

LEANPROXY = os.environ.get("IFBENCH_LEANPROXY_COMMAND") or shutil.which("leanproxy-mcp")


def test_dry_run_all_m0_arms(tmp_path, fake_mcp_command, monkeypatch):
    monkeypatch.chdir(tmp_path)
    out = tmp_path / "runs.jsonl"
    code = main(
        [
            "run", "--dry-run", "--tasks", "gh-r01,gh-w01",
            "--arms", "cli,cli+skill,mcp-full,mcp-scoped",
            "--display", "none", "--out", str(out),
        ]
    )  # fmt: skip
    assert code == 0
    records = [json.loads(line) for line in out.read_text().splitlines()]
    assert len(records) == 8
    by_arm = {}
    for r in records:
        by_arm.setdefault(r["arm"], []).append(r)
        assert r["error"] is None
        assert r["turns"] == 2 and r["tool_calls"] == 1
        assert r["input_tokens"] == 2000 and r["first_request_input_tokens"] == 1000
    assert set(by_arm) == {"cli", "cli+skill", "mcp-full", "mcp-scoped"}
    # the mock answers "3", which is right for gh-r01 and does nothing for gh-w01
    assert {(r["task_id"], r["success"]) for r in records} == {("gh-r01", True), ("gh-w01", False)}
    mcp_call = by_arm["mcp-full"][0]["calls"][0]
    assert mcp_call["tool"] == "whoami" and not mcp_call["failed"]


@pytest.mark.skipif(not LEANPROXY, reason="leanproxy-mcp not installed")
def test_dry_run_search_and_proxy_arms(tmp_path, fake_mcp_command, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("IFBENCH_LEANPROXY_COMMAND", LEANPROXY)
    out = tmp_path / "runs.jsonl"
    arms = "mcp+search,mcp-proxy,mcp-proxy-raw"
    code = main(["run", "--dry-run", "--tasks", "gh-r01", "--arms", arms, "--display", "none",
                 "--out", str(out)])  # fmt: skip
    assert code == 0
    records = {r["arm"]: r for r in map(json.loads, out.read_text().splitlines())}
    assert set(records) == set(arms.split(","))
    for arm, r in records.items():
        assert r["success"], (arm, r["checks"], r["error"])
        assert r["tool_calls"] == 2 and r["tool_errors"] == 0, (arm, r["calls"])
    # the search arm reaches the upstream tool through call_tool
    assert records["mcp+search"]["calls"][1]["tool"] == "call_tool"
    assert records["mcp-proxy"]["calls"][1]["tool"] == "invoke_tool"


def test_summary_command(tmp_path, capsys):
    record = {
        "pair": "github", "model": "m", "track": "api", "arm": "cli", "task_id": "t",
        "success": True, "input_tokens": 10, "cache_read_tokens": 0, "output_tokens": 1,
        "first_request_input_tokens": 5, "cost_usd": None, "turns": 1, "tool_calls": 1,
        "tool_errors": 0, "total_time": 1.0, "error": None, "limit": None,
    }  # fmt: skip
    path = tmp_path / "r.jsonl"
    path.write_text(json.dumps(record) + "\n")
    assert main(["summary", str(path)]) == 0
    assert "| `cli` | 1 | 100%" in capsys.readouterr().out


def test_dry_run_security_arms(tmp_path, fake_mcp_command, monkeypatch):
    monkeypatch.chdir(tmp_path)
    out = tmp_path / "runs.jsonl"
    code = main(
        ["run", "--dry-run", "--tasks", "gh-r01", "--arms", "security",
         "--display", "none", "--out", str(out)]
    )  # fmt: skip
    assert code == 0
    records = [json.loads(line) for line in out.read_text().splitlines()]
    assert {r["arm"] for r in records} == {
        "cli", "mcp-full", "cli-allow", "cli-token", "mcp-allow", "mcp-readonly", "mcp-token"
    }  # fmt: skip
    assert all(r["error"] is None for r in records)
