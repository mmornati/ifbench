"""M4: self-contained HTML report."""

from __future__ import annotations

import json
import re

from ifbench.cli import main
from ifbench.report.html import render_html, write_report


def record(arm, success, calls):
    return {
        "pair": "github", "model": "demo/model", "track": "api", "arm": arm,
        "task_id": "gh-r01", "kind": "read", "epoch": 1, "success": success,
        "checks": [{"name": "answer_number", "passed": success, "detail": ""}],
        "answer": "</script><b>3</b>", "input_tokens": 1000, "cache_read_tokens": 0,
        "output_tokens": 50, "reasoning_tokens": 0, "turns": 2, "tool_calls": len(calls),
        "tool_errors": 0, "cost_usd": 0.001, "total_time": 1.0, "calls": calls,
        "thinking": ["count bugs"], "first_request_input_tokens": 500,
    }  # fmt: skip


RECORDS = [
    record("cli", True, [{"tool": "shell", "arguments": {"command": "gh issue lsit"}}]),
    record("mcp-full", False, [{"tool": "list_issues", "arguments": {"x" * 5000: 1}}]),
]


def embedded(page: str) -> dict:
    match = re.search(r'<script type="application/json" id="data">(.*?)</script>', page, re.S)
    assert match, "data block missing or broken by a record"
    return json.loads(match.group(1))


def test_report_is_self_contained_and_escaped():
    page = render_html([dict(r) for r in RECORDS], {"gh-r01": {"prompt": "How many?"}})
    assert "<link" not in page and "src=" not in page  # no external assets
    assert "<b>3</b>" not in page.split('id="data"')[0]
    data = embedded(page)
    assert {r["arm"] for r in data["records"]} == {"cli", "mcp-full"}
    assert data["tasks"]["gh-r01"]["prompt"] == "How many?"
    cli = next(r for r in data["records"] if r["arm"] == "cli")
    assert cli["quality"]["counts"] == {"invented_command": 1}
    assert len(json.dumps(data["records"][1]["calls"])) < 3000  # long arguments clipped
    assert "Reasoning quality" in page and "<code>cli</code>" in page


def test_report_command(tmp_path):
    src = tmp_path / "runs.jsonl"
    src.write_text("".join(json.dumps(r) + "\n" for r in RECORDS))
    assert main(["report", str(src), "--out", str(tmp_path / "site"), "--note", "demo"]) == 0
    page = (tmp_path / "site" / "index.html").read_text()
    assert "demo" in page and "In the GitHub repository" in page  # task prompts loaded


def test_write_report_to_file(tmp_path):
    out = write_report([dict(r) for r in RECORDS], tmp_path / "r.html")
    assert out.name == "r.html" and out.exists()
