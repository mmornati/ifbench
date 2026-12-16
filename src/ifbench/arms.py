"""Interface arms: how the same service is exposed to the agent.

Every arm gets exactly one way to reach the service, and only that arm's process
receives the service credential, so the agent cannot quietly switch interfaces.
"""

from __future__ import annotations

import os
import shlex
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from inspect_ai.tool import Tool, ToolSource, mcp_server_stdio, mcp_tools

from .tools.search import search_surface
from .tools.shell import make_shell

BASE_PROMPT = (
    "You are an engineering agent. Complete the user's task using only the tools provided. "
    "Do not ask the user questions. When you are done, call submit() with a short final answer "
    "that states the result (for questions, the answer itself)."
)

ARMS = ("cli", "cli+skill", "mcp-full", "mcp-scoped", "mcp+search", "mcp-proxy", "mcp-proxy-raw")
DEFAULT_ARMS = ARMS
LEANPROXY_ENV = "IFBENCH_LEANPROXY_COMMAND"
UPSTREAM_TOKEN_ENV = "IFBENCH_UPSTREAM_TOKEN"


@dataclass
class ArmSurface:
    """What the agent sees for one arm."""

    name: str
    interface: str  # "cli" or "mcp"
    tools: list[Tool | ToolSource] = field(default_factory=list)
    system_prompt: str = BASE_PROMPT
    details: dict[str, Any] = field(default_factory=dict)


def mcp_command(pair: dict[str, Any]) -> tuple[str, list[str]]:
    """The MCP server command, overridable with IFBENCH_<PAIR>_MCP_COMMAND."""
    override = os.environ.get(f"IFBENCH_{pair['name'].upper()}_MCP_COMMAND")
    if override:
        parts = shlex.split(override)
        return parts[0], parts[1:]
    return pair["mcp"]["command"], list(pair["mcp"].get("args", []))


def mcp_env(pair: dict[str, Any], token: str, scoped: bool = False) -> dict[str, str]:
    """Environment for the MCP server: the token plus the full or scoped tool selection."""
    mcp = pair["mcp"]
    selection = mcp.get("scoped_env" if scoped else "full_env") or {}
    clean = {k: "".join(str(v).split()) for k, v in selection.items()}
    return {mcp["token_env"]: token, **clean}


def build_arm(arm: str, pair: dict[str, Any], pair_dir: Path, token: str) -> ArmSurface:
    """Build the tools and system prompt for `arm` of a pair config."""
    if arm in ("cli", "cli+skill"):
        cli = pair["cli"]
        prompt = f"{BASE_PROMPT}\n\n{cli.get('intro', '')}".strip()
        if arm == "cli+skill":
            prompt += "\n\n" + (pair_dir / pair["skill"]).read_text()
        shell = make_shell(env={cli["token_env"]: token})
        return ArmSurface(arm, "cli", [shell], prompt, {"program": cli.get("program")})

    if arm in ("mcp-full", "mcp-scoped"):
        env = mcp_env(pair, token, scoped=arm == "mcp-scoped")
        command, args = mcp_command(pair)
        server = mcp_server_stdio(name=pair["name"], command=command, args=args, env=env)
        return ArmSurface(arm, "mcp", [mcp_tools(server)], BASE_PROMPT, {"env_keys": sorted(env)})

    if arm == "mcp+search":
        command, args = mcp_command(pair)
        server = mcp_server_stdio(
            name=pair["name"], command=command, args=args, env=mcp_env(pair, token)
        )
        return ArmSurface(arm, "mcp", search_surface(server), BASE_PROMPT, {"search": "bm25"})

    if arm in ("mcp-proxy", "mcp-proxy-raw"):
        governor = arm == "mcp-proxy"
        command, args, env = leanproxy_command(pair, token, governor=governor)
        server = mcp_server_stdio(name=f"{pair['name']}-proxy", command=command, args=args, env=env)
        details = {"proxy": "leanproxy-mcp", "exposure": "router", "response_governor": governor}
        return ArmSurface(arm, "mcp", [mcp_tools(server)], BASE_PROMPT, details)

    raise ValueError(f"unknown arm {arm!r}; choose from {', '.join(ARMS)}")


def leanproxy_config(pair: dict[str, Any], governor: bool, max_tokens: int = 4000) -> dict:
    """leanproxy-mcp config with the pair's MCP server as the only upstream."""
    command, args = mcp_command(pair)
    mcp = pair["mcp"]
    upstream_env = [f"{mcp['token_env']}=${{{UPSTREAM_TOKEN_ENV}}}"]
    upstream_env += [f"{k}={v}" for k, v in mcp_env(pair, "").items() if k != mcp["token_env"]]
    return {
        "version": "1",
        "servers": [
            {
                "name": pair["name"],
                "transport": "stdio",
                "stdio": {
                    "command": command,
                    "args": args,
                    "env": upstream_env,
                },
            }
        ],
        "response": {"enabled": governor, "max_tokens": max_tokens},
    }


def leanproxy_command(
    pair: dict[str, Any], token: str, governor: bool, exposure: str = "router"
) -> tuple[str, list[str], dict[str, str]]:
    """Command, args and env to start leanproxy-mcp with a private HOME.

    `exposure` is "router" (search_tools / invoke_tool) or "passthrough" (every
    upstream tool listed, for clients with their own tool search).

    A fresh HOME keeps each evaluation independent of the user's own proxy state
    (pinned tools, caches). Override the binary with IFBENCH_LEANPROXY_COMMAND.
    """
    home = tempfile.mkdtemp(prefix="ifbench-leanproxy-")
    config = os.path.join(home, "leanproxy_servers.yaml")
    with open(config, "w") as fh:
        yaml.safe_dump(leanproxy_config(pair, governor), fh, sort_keys=False)
    binary = shlex.split(os.environ.get(LEANPROXY_ENV, "leanproxy-mcp"))
    args = [*binary[1:], "server", "run", "--stdio", "--config", config, "--exposure", exposure]
    env = {"HOME": home, "XDG_CONFIG_HOME": home, UPSTREAM_TOKEN_ENV: token}
    return binary[0], args, env
