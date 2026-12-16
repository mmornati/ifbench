"""Interface arms: how the same service is exposed to the agent.

Every arm gets exactly one way to reach the service, and only that arm's process
receives the service credential, so the agent cannot quietly switch interfaces.
"""

from __future__ import annotations

import os
import shlex
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from inspect_ai.tool import Tool, ToolSource, mcp_server_stdio, mcp_tools

from .tools.shell import make_shell

BASE_PROMPT = (
    "You are an engineering agent. Complete the user's task using only the tools provided. "
    "Do not ask the user questions. When you are done, call submit() with a short final answer "
    "that states the result (for questions, the answer itself)."
)

ARMS = ("cli", "cli+skill", "mcp-full", "mcp-scoped", "mcp+search", "mcp-proxy", "mcp-proxy-raw")
M0_ARMS = ("cli", "cli+skill", "mcp-full", "mcp-scoped")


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
        mcp = pair["mcp"]
        env = {mcp["token_env"]: token}
        if arm == "mcp-scoped":
            env[mcp["toolsets_env"]] = ",".join(mcp["scoped_toolsets"])
        command, args = mcp_command(pair)
        server = mcp_server_stdio(name=pair["name"], command=command, args=args, env=env)
        return ArmSurface(arm, "mcp", [mcp_tools(server)], BASE_PROMPT, {"env_keys": sorted(env)})

    if arm in ARMS:
        raise NotImplementedError(f"arm {arm!r} arrives in a later milestone")
    raise ValueError(f"unknown arm {arm!r}; choose from {', '.join(ARMS)}")
