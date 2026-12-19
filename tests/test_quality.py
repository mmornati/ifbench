"""M3: reasoning-quality checks (gh validator, MCP schema checks, taxonomy, judge)."""

from __future__ import annotations

import json

import pytest

from ifbench.quality import analyze_record
from ifbench.quality.analyze import analyze_records, classify_runtime, pair_tools, resolve_mcp
from ifbench.quality.gh import check_shell, gh_invocations
from ifbench.quality.judge import judge_prompt, judge_records, parse_labels
from ifbench.quality.mcp import check_mcp_call
from ifbench.report.summary import render

TOOLS = pair_tools("github")


def cats(findings):
    return [f["category"] for f in findings]


@pytest.mark.parametrize(
    "command",
    [
        "gh issue list -R o/r --state open --label bug --json number,title",
        "gh api repos/o/r/issues -X GET -f state=open --paginate | jq length",
        "GH_TOKEN=x gh release view v1.2.0 -R o/r --json tagName,body",
        "gh issue list -sopen -L50 -R o/r",
        "gh pr view 1 -R o/r --json headRefName && echo done",
        "gh search issues crash --repo o/r --json number",
        "gh label create needs-triage -R o/r --color ededed",
        "echo $(gh issue view 1 -R o/r --json title -q .title)",
    ],
)
def test_valid_gh_commands(command):
    assert check_shell(command) == []


@pytest.mark.parametrize(
    "command, category",
    [
        ("gh issue lsit -R o/r", "invented_command"),
        ("gh issues list -R o/r", "invented_command"),
        ("gh pr view 3 --show-diff", "invented_flag"),
        ("gh issue list --labels bug", "invented_flag"),
        ("gh issue list --json number,labls", "invented_json_field"),
        ("ls && gh release list --json tag", "invented_json_field"),
    ],
)
def test_invented_gh_usage(command, category):
    assert category in cats(check_shell(command))


def test_gh_invocations_finds_nested_calls():
    calls = gh_invocations(
        "gh issue list | head; X=1 gh pr list && echo $(gh label list) `gh repo view`"
    )
    assert [c[:2] for c in calls] == [
        ["issue", "list"],
        ["pr", "list"],
        ["label", "list"],
        ["repo", "view"],
    ]


def test_mcp_snapshot_present():
    assert TOOLS and "list_issues" in TOOLS and "issue_write" in TOOLS


def test_mcp_valid_call():
    assert check_mcp_call("list_issues", {"owner": "o", "repo": "r", "state": "OPEN"}, TOOLS) == []


def test_mcp_invented_tool_and_params():
    assert cats(check_mcp_call("get_issue_list", {}, TOOLS)) == ["invented_tool"]
    found = cats(check_mcp_call("list_issues", {"owner": "o", "repository": "r"}, TOOLS))
    assert "unknown_param" in found and "missing_param" in found
    assert "schema_error" in cats(
        check_mcp_call("list_issues", {"owner": "o", "repo": "r", "state": "opened"}, TOOLS)
    )
    assert cats(check_mcp_call("list_issues", "{not json", TOOLS)) == ["schema_error"]


@pytest.mark.parametrize(
    "call, track, expected",
    [
        ({"tool": "list_issues", "arguments": {}}, "api", "list_issues"),
        ({"tool": "shell", "arguments": {"command": "gh"}}, "api", None),
        ({"tool": "search_tools", "arguments": {"query": "x"}}, "api", None),
        ({"tool": "call_tool", "arguments": {"name": "issue_read"}}, "api", "issue_read"),
        (
            {
                "tool": "invoke_tool",
                "arguments": json.dumps({"server": "g", "tool": "list_issues"}),
            },
            "api",
            "list_issues",
        ),
        ({"tool": "mcp__github__list_issues", "arguments": {}}, "subscription", "list_issues"),
        (
            {"tool": "mcp__github-proxy__invoke_tool", "arguments": {"tool": "issue_read"}},
            "subscription",
            "issue_read",
        ),
        ({"tool": "Read", "arguments": {}}, "subscription", None),
        ({"tool": "list_issues", "arguments": {}, "mcp": True}, "subscription", "list_issues"),
        (
            {"tool": "github/list_issues", "arguments": {}, "mcp": True},
            "subscription",
            "list_issues",
        ),
    ],
)
def test_resolve_mcp(call, track, expected):
    target = resolve_mcp(call, track)
    assert (target[0] if target else None) == expected


@pytest.mark.parametrize(
    "text, category",
    [
        ("HTTP 401: Bad credentials", "auth"),
        ("GraphQL: Could not resolve to an Issue with the number of 99.", "not_found"),
        ("unknown flag: --labels", "usage"),
        ("HTTP 422: Validation Failed", "validation"),
        ("API rate limit exceeded", "rate_limit"),
        ("something odd", "other"),
        ('ERROR:  column "totl" does not exist', "unknown_identifier"),
        ('ERROR:  relation "shop.order" does not exist', "unknown_identifier"),
        ('ERROR:  syntax error at or near "FORM"', "sql_syntax"),
    ],
)
def test_runtime_taxonomy(text, category):
    assert classify_runtime(text) == category


def record(arm="cli", calls=(), success=True, **extra):
    base = {
        "pair": "github",
        "model": "m",
        "track": "api",
        "arm": arm,
        "task_id": "gh-r01",
        "success": success,
        "calls": list(calls),
        "tool_calls": len(calls),
        "tool_errors": sum(1 for c in calls if c.get("failed")),
        "input_tokens": 100,
        "cache_read_tokens": 0,
        "output_tokens": 10,
        "turns": 2,
        "cost_usd": 0.01,
        "total_time": 1.0,
        "checks": [],
        "answer": "3",
    }
    return {**base, **extra}


def test_analyze_record_counts_and_behaviour():
    calls = [
        {"tool": "shell", "arguments": {"command": "gh issue list --labels bug"}, "failed": True,
         "error": "unknown flag: --labels"},
        {"tool": "shell", "arguments": {"command": "gh issue list --label bug"}, "failed": False},
        {"tool": "shell", "arguments": {"command": "gh issue list --label bug"}, "failed": False},
        {"tool": "shell", "arguments": {"command": "gh issue view 99"}, "failed": True,
         "error": "Could not resolve to an issue"},
    ]  # fmt: skip
    q = analyze_record(record(calls=calls), TOOLS)
    assert q["counts"] == {"invented_flag": 1, "not_found": 1}
    assert q["static_errors"] == 1 and q["runtime_errors"] == 1
    assert q["retries"] == 1 and q["redundant_calls"] == 1 and q["recovered"]


def test_silent_mcp_error_is_counted():
    calls = [{"tool": "list_issues", "arguments": {"owner": "o", "repo": "r", "labels_": ["bug"]}}]
    q = analyze_record(record(arm="mcp-full", calls=calls), TOOLS)
    assert q["counts"] == {"unknown_param": 1} and q["silent_errors"] == 1


def test_summary_has_quality_table():
    calls = [{"tool": "shell", "arguments": {"command": "gh issue lsit"}, "failed": True}]
    text = render([record(calls=calls), record(arm="mcp-full")])
    assert "Reasoning quality" in text and "| `cli` | 1 (100.0)" in text


def test_judge_prompt_hides_arm_and_parses_labels():
    rec = record(arm="mcp-proxy", success=False, thinking=["I should list issues"])
    prompt = judge_prompt(rec, "How many open bugs?")
    assert "mcp-proxy" not in prompt and "How many open bugs?" in prompt
    assert "I should list issues" in prompt
    out = parse_labels('Sure: {"labels": ["misread_output", "made_up"], "rationale": "x"}')
    assert out["labels"] == ["misread_output"]
    assert parse_labels("no json")["labels"] == []


async def test_judge_records_with_mock_model():
    from inspect_ai.model import ModelOutput, ModelUsage

    def outputs():
        while True:
            out = ModelOutput.from_content(
                "mockllm/model", '{"labels": ["incomplete"], "rationale": "stopped early"}'
            )
            out.usage = ModelUsage(input_tokens=10, output_tokens=5, total_tokens=15)
            yield out

    from inspect_ai.model import get_model

    model = get_model("mockllm/model", custom_outputs=outputs(), memoize=False)
    records = [record(success=False), record(success=True)]
    n = await judge_records(records, {"gh-r01": "task"}, model)
    assert n == 1
    assert records[0]["quality"]["judge"]["labels"] == ["incomplete"]
    assert "quality" not in records[1]


def test_skill_recipes_are_valid_gh():
    import re
    from pathlib import Path

    import ifbench.pairs.github as pair

    text = (Path(pair.__file__).parent / "skill.md").read_text()
    commands = re.findall(r"`([^`]*gh [^`]*)`", text)
    assert len(commands) > 10
    assert {c: check_shell(c) for c in commands if check_shell(c)} == {}


def test_passthrough_prefixed_names_resolve():
    calls = [{"tool": "mcp__github-proxy__github__list_issues", "mcp": True,
              "arguments": {"owner": "o", "repo": "r"}}]  # fmt: skip
    q = analyze_record(
        record(arm="mcp-proxy-passthrough", calls=calls, track="subscription"), TOOLS
    )
    assert q["counts"] == {}


def router_call(tool, server="github", **arguments):
    return {
        "tool": "mcp__github-proxy__invoke_tool",
        "mcp": True,
        "arguments": {"server": server, "tool": tool, "arguments": arguments},
    }


@pytest.mark.parametrize(
    "call, expected",
    [
        (router_call("list_issues", owner="o", repo="r"), {}),
        # the name leanproxy 1.4's search prints, copied by the model
        (router_call("github_list_issues", owner="o", repo="r"), {}),
        # the arguments behind a prefixed name are checked too
        (router_call("github_list_issues", owner="o", repo="r", nope=1), {"unknown_param": 1}),
        (router_call("github_get_issue_list"), {"invented_tool": 1}),
        (router_call("gitlab_list_issues", owner="o", repo="r"), {"invented_tool": 1}),
    ],
)
def test_router_prefixed_names_resolve(call, expected):
    q = analyze_record(record(arm="mcp-proxy", calls=[call], track="subscription"), TOOLS)
    assert q["counts"] == expected


def test_recount_replaces_stored_counts_but_not_redacted_ones():
    stale = {"counts": {"invented_tool": 1}, "judge": ["wrong_tool"]}
    call = router_call("github_list_issues", owner="o", repo="r")
    base = {"arm": "mcp-proxy", "calls": [call], "track": "subscription", "pair": "github"}
    kept = analyze_records([record(**base, quality=dict(stale))])[0]
    fresh = analyze_records([record(**base, quality=dict(stale))], recount=True)[0]
    redacted = analyze_records([record(**base, quality=dict(stale), redacted=True)], recount=True)[
        0
    ]
    assert kept["quality"]["counts"] == redacted["quality"]["counts"] == {"invented_tool": 1}
    assert fresh["quality"]["counts"] == {} and fresh["quality"]["judge"] == ["wrong_tool"]
