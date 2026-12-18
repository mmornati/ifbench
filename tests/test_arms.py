import pytest
import yaml

from ifbench.arms import ARMS, build_arm, leanproxy_command, leanproxy_config, mcp_env
from ifbench.pairs.github import PAIR_DIR, load_pair
from ifbench.tools.search import bm25_rank

PAIR = load_pair()
CREDS = {"token": "tok", "ro_token": "ro"}


def test_mcp_env_full_and_scoped():
    full = mcp_env(PAIR, CREDS)
    scoped = mcp_env(PAIR, CREDS, scoped=True)
    assert full["GITHUB_PERSONAL_ACCESS_TOKEN"] == "tok"
    assert full["GITHUB_TOOLSETS"] == "default,labels"
    assert "GITHUB_TOOLSETS" not in scoped
    tools = scoped["GITHUB_TOOLS"].split(",")
    assert "list_issues" in tools and "label_write" in tools and "" not in tools


def test_leanproxy_config_passes_token_by_reference():
    cfg = leanproxy_config(PAIR, governor=True)
    server = cfg["servers"][0]
    assert (
        server["stdio"]["env"][0]
        == "GITHUB_PERSONAL_ACCESS_TOKEN=${IFBENCH_UPSTREAM_GITHUB_PERSONAL_ACCESS_TOKEN}"
    )
    assert "GITHUB_TOOLSETS=default,labels" in server["stdio"]["env"]
    assert cfg["response"]["enabled"] is True
    assert leanproxy_config(PAIR, governor=False)["response"]["enabled"] is False


def test_leanproxy_config_skips_unset_optional_variables():
    from ifbench.pairs import get_pair

    pair = get_pair("playwright").config()
    creds = {"session": "s", "browsers": "/b", "chrome": ""}
    env = leanproxy_config(pair, governor=True, credentials=creds)["servers"][0]["stdio"]["env"]
    assert env == ["PLAYWRIGHT_BROWSERS_PATH=${IFBENCH_UPSTREAM_PLAYWRIGHT_BROWSERS_PATH}"]


def test_leanproxy_command_uses_private_home():
    command, args, env = leanproxy_command(PAIR, CREDS, governor=False)
    config = args[args.index("--config") + 1]
    assert config.startswith(env["HOME"])
    assert yaml.safe_load(open(config))["servers"][0]["name"] == "github"
    assert (
        args[-2:] == ["--exposure", "router"]
        and env["IFBENCH_UPSTREAM_GITHUB_PERSONAL_ACCESS_TOKEN"] == "tok"
    )


@pytest.mark.parametrize("arm", ARMS)
def test_every_arm_builds(arm):
    surface = build_arm(arm, PAIR, PAIR_DIR, CREDS)
    assert surface.interface == ("cli" if arm.startswith("cli") else "mcp")
    assert surface.tools


def test_skill_only_in_skill_arm():
    assert "gh recipes" in build_arm("cli+skill", PAIR, PAIR_DIR, CREDS).system_prompt
    assert "gh recipes" not in build_arm("cli", PAIR, PAIR_DIR, CREDS).system_prompt


def test_bm25_prefers_matching_tool():
    docs = {
        "list_issues": "list_issues List issues in a repository",
        "create_branch": "create_branch Create a new branch",
        "get_me": "get_me Get the authenticated user",
    }
    assert bm25_rank("list open issues", docs)[0] == "list_issues"
    assert bm25_rank("zzz", docs) == []


def test_unknown_arm():
    with pytest.raises(ValueError):
        build_arm("nope", PAIR, PAIR_DIR, "t")
