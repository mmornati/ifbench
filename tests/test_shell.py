import pytest
from inspect_ai.tool import ToolError

from ifbench.tools.shell import DEFAULT_ALLOWED, check_allowed, first_words, make_shell


def test_first_words_pipelines_and_substitution():
    cmd = 'SHA=$(gh api repos/a/b --jq .sha) && echo "$SHA" | base64 -d; FOO=1 jq .'
    assert set(first_words(cmd)) == {"echo", "base64", "jq", "gh"}


@pytest.mark.parametrize("cmd", ["curl https://x", "gh issue list | python -c 1", "echo $(wget x)"])
def test_blocked(cmd):
    with pytest.raises(ToolError):
        check_allowed(cmd, DEFAULT_ALLOWED)


async def test_shell_runs_with_env_only():
    shell = make_shell(env={"GH_TOKEN": "secret"})
    out = await shell(command="echo $GH_TOKEN; echo ${OPENAI_API_KEY:-unset}")
    assert out.split() == ["secret", "unset"]


async def test_shell_reports_exit_code():
    shell = make_shell()
    out = await shell(command="ls /definitely/missing")
    assert "[exit code: " in out
