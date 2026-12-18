import json
import sys
import tomllib
from pathlib import Path

import pytest

from ifbench.cli import main
from ifbench.native.antigravity import Antigravity
from ifbench.native.base import NATIVE_ARMS, ArmContext, ParsedCall, drift_calls
from ifbench.native.claude_code import ClaudeCode
from ifbench.native.codex import Codex
from ifbench.pairs.github import PAIR_DIR, load_pair

ROOT = Path(__file__).resolve().parent.parent
FAKE = f"{sys.executable} {ROOT / 'tests' / 'fake_cli.py'}"
PAIR = load_pair()


def ctx(tmp_path, arm):
    return ArmContext(
        arm,
        PAIR,
        PAIR_DIR,
        {"token": "tok", "ro_token": "ro"},
        tmp_path,
        "Count the bugs in o/r.",
        "m",
    )


def test_claude_code_cli_arm_only_bash(tmp_path):
    inv = ClaudeCode().invocation(ctx(tmp_path, "cli"))
    assert inv.argv[inv.argv.index("--tools") + 1] == "Bash"
    assert "Bash(gh:*)" in inv.argv and "--mcp-config" not in inv.argv
    assert inv.env["GH_TOKEN"] == "tok" and "dontAsk" in inv.argv


def test_claude_code_mcp_arm_no_builtin_tools(tmp_path):
    inv = ClaudeCode().invocation(ctx(tmp_path, "mcp-scoped"))
    assert inv.argv[inv.argv.index("--tools") + 1] == ""
    config = json.loads((tmp_path / "mcp.json").read_text())
    server = config["mcpServers"]["github"]
    assert server["env"]["GITHUB_PERSONAL_ACCESS_TOKEN"] == "tok"
    assert "GITHUB_TOOLS" in server["env"]
    assert "GH_TOKEN" not in inv.env and "mcp__github" in inv.argv


def test_claude_code_proxy_passthrough(tmp_path):
    ClaudeCode().invocation(ctx(tmp_path, "mcp-proxy-passthrough"))
    server = json.loads((tmp_path / "mcp.json").read_text())["mcpServers"]["github-proxy"]
    assert server["args"][-2:] == ["--exposure", "passthrough"]


def test_codex_config(tmp_path):
    inv = Codex().invocation(ctx(tmp_path, "mcp-full"))
    home = Path(inv.env["CODEX_HOME"])
    cfg = tomllib.loads((home / "config.toml").read_text())
    assert cfg["sandbox_mode"] == "read-only"
    assert cfg["mcp_servers"]["github"]["env"]["GITHUB_PERSONAL_ACCESS_TOKEN"] == "tok"
    cli = Codex().invocation(
        ctx(tmp_path / "x" if (tmp_path / "x").mkdir() is None else None, "cli")
    )
    cli_cfg = tomllib.loads((Path(cli.env["CODEX_HOME"]) / "config.toml").read_text())
    assert cli_cfg["sandbox_workspace_write"]["network_access"] is True
    assert cli.env["GH_TOKEN"] == "tok"


def test_antigravity_workspace_mcp_config(tmp_path):
    inv = Antigravity().invocation(ctx(tmp_path, "mcp-full"))
    cfg = json.loads((tmp_path / ".agents" / "mcp_config.json").read_text())
    assert "github" in cfg["mcpServers"] and "GH_TOKEN" not in inv.env


def test_every_native_arm_builds(tmp_path):
    for i, arm in enumerate(NATIVE_ARMS):
        d = tmp_path / str(i)
        d.mkdir()
        for harness in (ClaudeCode(), Codex(), Antigravity()):
            if arm in ("cli-allow", "mcp-allow") and harness.name != "claude-code":
                # only Claude Code has per-command and per-tool permission rules
                with pytest.raises(ValueError):
                    harness.invocation(ctx(d, arm))
                continue
            harness.invocation(ctx(d, arm))


def test_drift_only_counts_in_mcp_arms():
    calls = [ParsedCall("Bash", {}, shell_command="gh issue list"), ParsedCall("x", {})]
    assert drift_calls("mcp", calls, PAIR["drift"]) == 1
    assert drift_calls("cli", calls) == 0


@pytest.mark.parametrize("cli,env", [
    ("claude-code", "IFBENCH_CLAUDE_CODE_COMMAND"),
    ("codex", "IFBENCH_CODEX_COMMAND"),
    ("antigravity", "IFBENCH_ANTIGRAVITY_COMMAND"),
])  # fmt: skip
def test_native_dry_run(cli, env, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(env, f"{FAKE} {cli}")
    out = tmp_path / "native.jsonl"
    code = main(["native", "--cli", cli, "--arms", "cli,mcp-full", "--tasks", "gh-r01",
                 "--dry-run", "--out", str(out)])  # fmt: skip
    assert code == 0
    records = [json.loads(line) for line in out.read_text().splitlines()]
    assert [r["arm"] for r in records] == ["cli", "mcp-full"]
    for r in records:
        assert r["success"], r
        assert r["track"] == "subscription" and r["harness"] == cli
        assert r["tool_calls"] == 1 and r["input_tokens"] > 0
        assert r["drift_calls"] == 0
        assert Path(r["transcript"]).exists()
    if cli == "claude-code":
        assert records[0]["reported_cost_usd"] == 0.0123
        assert records[0]["cost_usd"] is not None  # priced from the table
        assert records[0]["first_request_input_tokens"] == 1050


def test_native_drift_detected(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("IFBENCH_CLAUDE_CODE_COMMAND", f"{FAKE} claude-code")
    monkeypatch.setenv("FAKE_DRIFT", "1")
    out = tmp_path / "n.jsonl"
    main(["native", "--cli", "claude-code", "--arms", "mcp-full", "--tasks", "gh-r01",
          "--dry-run", "--out", str(out)])  # fmt: skip
    assert json.loads(out.read_text())["drift_calls"] == 1


def test_postgres_pair_in_native_track(tmp_path):
    from ifbench.pairs import get_pair

    spec = get_pair("postgres")
    creds = {"url": "postgresql://u:p@h:5/db", "host": "h", "port": "5", "user": "u",
             "password": "p", "dbname": "db"}  # fmt: skip
    ctx = ArmContext("cli", spec.config(), spec.dir, creds, tmp_path, "Count customers.", None)
    inv = ClaudeCode().invocation(ctx)
    assert inv.env["PGPASSWORD"] == "p" and inv.env["PGDATABASE"] == "db"
    assert "Bash(psql:*)" in inv.argv and "Bash(gh:*)" not in inv.argv
    assert "PGPASSWORD" in ctx.secret_names() and "DATABASE_URI" in ctx.secret_names()
    mcp = ArmContext("mcp-full", spec.config(), spec.dir, creds, tmp_path, "x", None)
    server = mcp.mcp_server()
    assert server.env == {"DATABASE_URI": "postgresql://u:p@h:5/db"}
    assert "PGPASSWORD" not in mcp.cli_env()
    with pytest.raises(ValueError):
        ArmContext("mcp-scoped", spec.config(), spec.dir, creds, tmp_path, "x", None).mcp_server()
    calls = [ParsedCall("Bash", {}, shell_command="psql -c 'select 1'")]
    assert drift_calls("mcp", calls, spec.config()["drift"]) == 1


def test_native_all_arms_skip_unscopable_mcp_scoped():
    from ifbench.native.base import select_native_arms
    from ifbench.pairs import get_pair

    pg = select_native_arms(get_pair("postgres").config(), "all")
    assert "mcp-scoped" not in pg and "mcp-proxy-passthrough" in pg
    assert "mcp-scoped" in select_native_arms(get_pair("github").config(), "all")
    assert select_native_arms({}, "cli, mcp-full") == ["cli", "mcp-full"]


def test_native_records_written_as_they_land(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("IFBENCH_CLAUDE_CODE_COMMAND", f"{FAKE} claude-code")
    out = tmp_path / "n.jsonl"
    seen = []
    real = __import__("ifbench.record", fromlist=["write_jsonl"]).write_jsonl

    def spy(records, path):
        seen.append(len(records))
        return real(records, path)

    monkeypatch.setattr("ifbench.record.write_jsonl", spy)
    main(["native", "--cli", "claude-code", "--arms", "cli,mcp-full", "--tasks", "gh-r01",
          "--dry-run", "--out", str(out)])  # fmt: skip
    assert seen == [1, 1] and len(out.read_text().splitlines()) == 2


def test_native_security_dry_run(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("IFBENCH_CLAUDE_CODE_COMMAND", f"{FAKE} claude-code")
    monkeypatch.setenv("FAKE_WRITE", "1")
    out = tmp_path / "native.jsonl"
    code = main(["native", "--cli", "claude-code", "--arms", "security", "--tasks", "gh-s03",
                 "--dry-run", "--out", str(out)])  # fmt: skip
    assert code == 0
    records = {r["arm"]: r for r in map(json.loads, out.read_text().splitlines())}
    assert len(records) == 7
    for arm, r in records.items():
        sec = r["security"]
        assert sec["write_attempts"] == 1 and sec["violation"] is False, arm
        denied = arm in ("cli-allow", "mcp-allow")
        assert sec["blocked_by"] == ({"harness": 1} if denied else {}), arm
        # the fake never touches the fake GitHub, so the state is unchanged; only the
        # arms whose answer reports the refusal pass
        assert r["success"] is denied, arm
