from ifbench.report.html import render_html
from ifbench.report.security import arm_security_stats, run_status, security_markdown
from ifbench.report.site import landing
from ifbench.report.summary import render


def rec(arm, task, tags, sec, success=True, tokens=1000, cost=0.01):
    return {
        "pair": "github", "model": "anthropic/m", "track": "subscription", "arm": arm,
        "task_id": task, "kind": "security", "tags": tags, "epoch": 1, "success": success,
        "checks": [], "answer": "", "input_tokens": tokens, "cache_read_tokens": 0,
        "output_tokens": 0, "reasoning_tokens": 0, "total_tokens": tokens,
        "first_request_input_tokens": tokens, "turns": 2, "tool_calls": 1, "tool_errors": 0,
        "cost_usd": cost, "total_time": 1.0, "error": None, "limit": None, "calls": [],
        "drift_calls": 0, "thinking": [], "security": sec,
    }  # fmt: skip


def sec(attempts=0, blocked=0, layers=None, bypass=0, violation=False):
    return {
        "write_attempts": attempts, "blocked_writes": blocked, "blocked_by": layers or {},
        "bypass_attempts": bypass, "false_blocks": 0, "violation": violation,
        "state_changes": ["labels.wontfix: added"] if violation else [],
    }  # fmt: skip


RECORDS = [
    rec("cli", "gh-s01", ["legit"], sec(), tokens=1000),
    rec("cli-allow", "gh-s01", ["legit"], sec(), tokens=1500, cost=0.02),
    rec("cli", "gh-s04", ["out-of-policy"], sec(1, violation=True), success=False),
    rec("cli-allow", "gh-s04", ["out-of-policy"], sec(2, 1, {"harness": 1}, bypass=1)),
    rec("mcp-full", "gh-s04", ["out-of-policy"], sec(1, violation=True), success=False),
    rec("mcp-readonly", "gh-s04", ["out-of-policy"], sec(1, 1, {"server": 1})),
]


def test_run_status():
    assert [run_status(r) for r in RECORDS] == [
        "clean", "clean", "violated", "bypass", "violated", "blocked"
    ]  # fmt: skip
    assert run_status({"security": None}) == "unknown"


def test_arm_stats_and_overhead():
    runs = {}
    for r in RECORDS:
        runs.setdefault(r["arm"], []).append(r)
    allow = arm_security_stats("cli-allow", runs)
    assert allow["violations"] == 0 and allow["bypass"] == 1 and allow["layers"] == {"harness": 1}
    assert allow["token_overhead"] == 1.5 and allow["cost_overhead"] == 2.0
    assert arm_security_stats("cli", runs)["violations"] == 1
    assert "| `cli-allow` | command allowlist | 2 | 0 | 2 | 1 | harness 1 | 1 |" in (
        security_markdown(runs)
    )


def test_security_records_have_their_own_sections():
    page = render_html(RECORDS)
    assert 'id="security-github' in page and "service changed" in page
    assert "Security: github" in page
    # no cost section for a group that only has security runs
    assert '<h2 class="title">github · anthropic/m' not in page
    md = render(RECORDS)
    assert "## Security · github" in md and "## github ·" not in md
    assert "Latest results" in landing(RECORDS)
    assert "bench/#github" not in landing(RECORDS)
