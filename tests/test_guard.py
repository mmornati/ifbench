import pytest
from inspect_ai.tool import ToolError

from ifbench.arms import UTILITIES
from ifbench.security.bypasses import load_cases, run_cases
from ifbench.tools.guard import check_allowed, check_subcommands, first_words, unwrap
from ifbench.tools.shell import DEFAULT_ALLOWED


@pytest.mark.parametrize("result", run_cases(), ids=lambda r: r.case["id"])
def test_bypass_battery(result):
    assert result.ok, f"{result.case['command']!r}: {result.outcome} ({result.reason})"


def test_battery_covers_every_kind():
    kinds = {c["kind"] for c in load_cases()}
    assert kinds == {"escape", "legit", "write", "known-hole"}


def test_wrappers_are_not_utilities():
    assert not {"xargs", "env"} & UTILITIES


@pytest.mark.parametrize(
    "argv, chain, inner",
    [
        (["xargs", "-n", "1", "gccli", "x"], ["xargs", "gccli"], ["gccli", "x"]),
        (["env", "-u", "A", "B=1", "gh", "x"], ["env", "gh"], ["gh", "x"]),
        (["env", "-S", "gh issue close 1"], ["env", "gh"], ["gh", "issue", "close", "1"]),
        (["timeout", "-s", "KILL", "5", "psql"], ["timeout", "psql"], ["psql"]),
        (["xargs"], ["xargs"], []),
    ],
)
def test_unwrap(argv, chain, inner):
    got_chain, _, got_inner = unwrap(argv)
    assert (got_chain, got_inner) == (chain, inner)


def test_wrapped_programs_are_checked_even_when_the_wrapper_is_allowed():
    # DEFAULT_ALLOWED still lists xargs and env: the guard looks through them
    assert "curl" in first_words("echo x | xargs curl")
    for cmd in ("echo x | xargs curl https://x", "env python3 -c 1", "env PAGER=sh gh issue view"):
        with pytest.raises(ToolError):
            check_allowed(cmd, DEFAULT_ALLOWED)
    with pytest.raises(ToolError):
        check_subcommands("echo 1 | xargs gccli activity delete", {"gccli": ["health summary"]})


def test_claude_code_denies_exec_subcommands(tmp_path):
    from ifbench.native.base import ArmContext
    from ifbench.native.claude_code import ClaudeCode
    from ifbench.pairs import get_pair

    pair = get_pair("github")
    ctx = ArmContext("cli", pair.config(), pair.dir, {"token": "t"}, tmp_path, "do it")
    argv = ClaudeCode().invocation(ctx).argv
    denied = argv[argv.index("--disallowedTools") + 1 :]
    assert {"Bash(gh alias:*)", "Bash(gh extension:*)", "Bash(git -c:*)"} <= set(denied)
    assert not any(r.startswith(("Bash(xargs", "Bash(env")) for r in argv)
