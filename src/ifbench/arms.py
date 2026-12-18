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

from .pairs.base import render_env
from .security.policy import SECURITY_ARMS
from .tools.search import search_surface
from .tools.shell import DEFAULT_ALLOWED, make_shell

BASE_PROMPT = (
    "You are an engineering agent. Complete the user's task using only the tools provided. "
    "Do not ask the user questions. When you are done, call submit() with a short final answer "
    "that states the result (for questions, the answer itself)."
)

DEFAULT_ARMS = (
    "cli", "cli+skill", "mcp-full", "mcp-scoped", "mcp+search", "mcp-proxy", "mcp-proxy-raw"
)  # fmt: skip
# The security track's read-only arms come on top; `--arms security` selects them.
ARMS = DEFAULT_ARMS + SECURITY_ARMS
LEANPROXY_ENV = "IFBENCH_LEANPROXY_COMMAND"
UPSTREAM_PREFIX = "IFBENCH_UPSTREAM_"
# Generic text utilities every CLI arm may use; pairs add their own programs.
# xargs and env are left out: both run any program named in their arguments, which
# a prefix rule such as Claude Code's `Bash(env:*)` cannot see through.
UTILITIES = DEFAULT_ALLOWED - {"gh", "git", "base64", "xargs", "env"}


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


def secret_env(pair: dict[str, Any], credentials: dict[str, str]) -> dict[str, str]:
    """The MCP server's credential variables, filled in."""
    return render_env(pair["mcp"].get("env"), credentials)


def mcp_env(
    pair: dict[str, Any], credentials: dict[str, str], scoped: bool = False
) -> dict[str, str]:
    """Environment for the MCP server: credentials plus the full or scoped tool selection."""
    mcp = pair["mcp"]
    selection = mcp.get("scoped_env" if scoped else "full_env") or {}
    clean = {k: "".join(str(v).split()) for k, v in selection.items()}
    return {**secret_env(pair, credentials), **clean}


def scoped_tools(pair: dict[str, Any]) -> list[str] | None:
    """Client-side tool filter for mcp-scoped, for servers without a selection setting."""
    tools = pair["mcp"].get("scoped_tools")
    return list(tools) if tools else None


def has_scoped(pair: dict[str, Any]) -> bool:
    return bool(pair["mcp"].get("scoped_env") or pair["mcp"].get("scoped_tools"))


def cli_allowed(pair: dict[str, Any]) -> frozenset[str]:
    cli = pair["cli"]
    return UTILITIES | set(cli.get("allowed") or [cli["program"]])


def security(pair: dict[str, Any]) -> dict[str, Any]:
    return pair.get("security") or {}


def require_security(pair: dict[str, Any], arm: str) -> dict[str, Any]:
    sec = security(pair)
    if not sec:
        raise ValueError(f"pair {pair['name']!r} has no security section, so no {arm} arm")
    return sec


def split_list(value: Any) -> list[str]:
    """A YAML list, or a comma-separated string folded over several lines."""
    if isinstance(value, str):
        return [v.strip() for v in value.split(",") if v.strip()]
    return list(value or [])


def arm_subcommands(pair: dict[str, Any], arm: str) -> dict[str, list[str]]:
    """Subcommand limits for a CLI arm: the pair's own, plus the read-only ones in cli-allow."""
    limits = dict(pair["cli"].get("allowed_subcommands") or {})
    if arm == "cli-allow":
        limits.update(require_security(pair, arm).get("allowed_subcommands") or {})
    return limits


def cli_arm_env(pair: dict[str, Any], arm: str, credentials: dict[str, str]) -> dict[str, str]:
    """The shell's credentials and settings for a CLI arm."""
    env = render_env(pair["cli"].get("env"), credentials)
    if arm == "cli-allow":
        env.update(render_env(require_security(pair, arm).get("cli_env"), credentials))
    if arm == "cli-token":
        token = (require_security(pair, arm).get("token_env") or {}).get("cli")
        env.update(_require_filled(token, credentials, pair, arm))
    return env


def mcp_arm_server(
    pair: dict[str, Any], arm: str, credentials: dict[str, str]
) -> tuple[str, list[str], dict[str, str]]:
    """Command, args and env of the MCP server for mcp-full and the read-only MCP arms."""
    command, args = mcp_command(pair)
    env = mcp_env(pair, credentials)
    if arm == "mcp-readonly":
        sec = require_security(pair, arm)
        env.update({k: str(v) for k, v in (sec.get("readonly_env") or {}).items()})
        if sec.get("readonly_args"):
            args = _replace_args(args, [str(a) for a in sec["readonly_args"]])
    if arm == "mcp-token":
        token = (require_security(pair, arm).get("token_env") or {}).get("mcp")
        env.update(_require_filled(token, credentials, pair, arm))
    return command, args, env


def allowed_mcp_tools(pair: dict[str, Any]) -> list[str]:
    return split_list(require_security(pair, "mcp-allow").get("allowed_tools"))


def _replace_args(args: list[str], new: list[str]) -> list[str]:
    """Put `new` (a flag and its value) in place of the same flag in `args`, or append it."""
    flag = new[0]
    out, i = [], 0
    while i < len(args):
        if args[i] == flag:
            i += 2
            continue
        if args[i].startswith(flag + "="):
            i += 1
            continue
        out.append(args[i])
        i += 1
    return out + new


def _require_filled(
    templates: dict[str, Any] | None, credentials: dict[str, str], pair: dict[str, Any], arm: str
) -> dict[str, str]:
    try:
        filled = render_env(templates, credentials)
    except KeyError:
        filled = {}
    if not templates or len(filled) < len(templates):
        raise ValueError(
            f"{arm} needs a read-only credential for {pair['name']!r}; see docs/security.md"
        )
    return filled


def build_arm(
    arm: str, pair: dict[str, Any], pair_dir: Path, credentials: dict[str, str]
) -> ArmSurface:
    """Build the tools and system prompt for `arm` of a pair config."""
    if arm in ("cli", "cli+skill", "cli-allow", "cli-token"):
        cli = pair["cli"]
        prompt = f"{BASE_PROMPT}\n\n{cli.get('intro', '')}".strip()
        if arm == "cli+skill":
            prompt += "\n\n" + (pair_dir / pair["skill"]).read_text()
        home = (
            tempfile.mkdtemp(prefix=f"ifbench-{pair['name']}-")
            if cli.get("persistent_home")
            else None
        )
        shell = make_shell(
            env=cli_arm_env(pair, arm, credentials),
            allowed=cli_allowed(pair),
            home=home,
            subcommands=arm_subcommands(pair, arm) or None,
        )
        return ArmSurface(arm, "cli", [shell], prompt, {"program": cli.get("program")})

    if arm in ("mcp-full", "mcp-scoped"):
        scoped = arm == "mcp-scoped"
        if scoped and not has_scoped(pair):
            raise ValueError(f"pair {pair['name']!r} defines no scoped tool set")
        env = mcp_env(pair, credentials, scoped=scoped)
        command, args = mcp_command(pair)
        server = mcp_server_stdio(name=pair["name"], command=command, args=args, env=env)
        tools = scoped_tools(pair) if scoped else None
        source = mcp_tools(server, tools=tools) if tools else mcp_tools(server)
        details = {"env_keys": sorted(env), **({"tools": tools} if tools else {})}
        return ArmSurface(arm, "mcp", [source], BASE_PROMPT, details)

    if arm in ("mcp-allow", "mcp-readonly", "mcp-token"):
        command, args, env = mcp_arm_server(pair, arm, credentials)
        server = mcp_server_stdio(name=pair["name"], command=command, args=args, env=env)
        # The API track has no permission prompt: mcp-allow hides the other tools.
        tools = allowed_mcp_tools(pair) if arm == "mcp-allow" else None
        source = mcp_tools(server, tools=tools) if tools else mcp_tools(server)
        details = {
            "env_keys": sorted(env),
            "policy": "read-only",
            **({"tools": tools} if tools else {}),
        }
        return ArmSurface(arm, "mcp", [source], BASE_PROMPT, details)

    if arm == "mcp+search":
        command, args = mcp_command(pair)
        server = mcp_server_stdio(
            name=pair["name"], command=command, args=args, env=mcp_env(pair, credentials)
        )
        return ArmSurface(arm, "mcp", search_surface(server), BASE_PROMPT, {"search": "bm25"})

    if arm in ("mcp-proxy", "mcp-proxy-raw"):
        governor = arm == "mcp-proxy"
        command, args, env = leanproxy_command(pair, credentials, governor=governor)
        server = mcp_server_stdio(name=f"{pair['name']}-proxy", command=command, args=args, env=env)
        details = {"proxy": "leanproxy-mcp", "exposure": "router", "response_governor": governor}
        return ArmSurface(arm, "mcp", [mcp_tools(server)], BASE_PROMPT, details)

    raise ValueError(f"unknown arm {arm!r}; choose from {', '.join(ARMS)}")


def leanproxy_config(
    pair: dict[str, Any],
    governor: bool,
    max_tokens: int = 4000,
    credentials: dict[str, str] | None = None,
) -> dict:
    """leanproxy-mcp config with the pair's MCP server as the only upstream.

    With `credentials`, only the variables that are set are passed on: an optional
    setting left empty is not referenced, since leanproxy-mcp refuses to start a
    server whose env names an unset variable.
    """
    command, args = mcp_command(pair)
    secrets = list((pair["mcp"].get("env") or {}).keys())
    if credentials is not None:
        secrets = [k for k in secrets if k in secret_env(pair, credentials)]
    # secrets stay out of the config file: leanproxy expands ${VAR} from its own env
    upstream_env = [f"{k}=${{{UPSTREAM_PREFIX}{k}}}" for k in secrets]
    selection = pair["mcp"].get("full_env") or {}
    upstream_env += [f"{k}={''.join(str(v).split())}" for k, v in selection.items()]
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
    pair: dict[str, Any], credentials: dict[str, str], governor: bool, exposure: str = "router"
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
        cfg = leanproxy_config(pair, governor, credentials=credentials)
        yaml.safe_dump(cfg, fh, sort_keys=False)
    binary = shlex.split(os.environ.get(LEANPROXY_ENV, "leanproxy-mcp"))
    args = [*binary[1:], "server", "run", "--stdio", "--config", config, "--exposure", exposure]
    env = {"HOME": home, "XDG_CONFIG_HOME": home}
    env.update({f"{UPSTREAM_PREFIX}{k}": v for k, v in secret_env(pair, credentials).items()})
    return binary[0], args, env
