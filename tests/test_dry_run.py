import json

from ifbench.cli import main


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
