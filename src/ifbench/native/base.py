"""Shared pieces of the subscription track: running agent CLIs headless.

Each harness (Claude Code, Codex CLI, Antigravity CLI) turns an arm into a
command line plus config files, and parses the CLI's JSON event stream into a
`ParsedRun`. The CLI signs in with the person's own subscription; ifbench never
sees those credentials.
"""

from __future__ import annotations

import json
import os
import re
import shlex
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..arms import (
    BASE_PROMPT,
    allowed_mcp_tools,
    arm_subcommands,
    cli_allowed,
    cli_arm_env,
    leanproxy_command,
    mcp_arm_server,
    mcp_env,
)
from ..security.policy import BASELINE_ARMS, SECURITY_ARMS

DEFAULT_NATIVE_ARMS = (
    "cli", "cli+skill", "mcp-full", "mcp-scoped", "mcp-proxy", "mcp-proxy-passthrough"
)  # fmt: skip
NATIVE_ARMS = DEFAULT_NATIVE_ARMS + SECURITY_ARMS


def select_native_arms(pair: dict, arms: str) -> list[str]:
    """Arms for `--arms`: 'all' leaves out mcp-scoped when the pair cannot scope server-side.

    Native CLIs list every tool a server offers, so a client-side `scoped_tools` list
    does not scope them; only `scoped_env` does. 'security' is the open baselines plus
    the read-only arms.
    """
    if arms == "security":
        return list(BASELINE_ARMS + SECURITY_ARMS)
    if arms != "all":
        return [a.strip() for a in arms.split(",")]
    scoped = bool(pair["mcp"].get("scoped_env"))
    return [a for a in DEFAULT_NATIVE_ARMS if a != "mcp-scoped" or scoped]


NATIVE_INSTRUCTIONS = (
    BASE_PROMPT.replace(
        "When you are done, call submit() with a short final answer",
        "When you are done, end with a short final answer",
    )
    + " Work only through the tools you were given; do not read or write local files."
)

_DEFAULT_DRIFT = r"(^|[\s;|&(])(curl|wget)\s"


@dataclass
class McpServerSpec:
    name: str
    command: str
    args: list[str]
    env: dict[str, str]


@dataclass
class ArmContext:
    arm: str
    pair: dict[str, Any]
    pair_dir: Path
    credentials: dict[str, str]
    workdir: Path
    prompt: str
    model: str | None = None

    @property
    def interface(self) -> str:
        return "cli" if self.arm.startswith("cli") else "mcp"

    def full_prompt(self) -> str:
        text = NATIVE_INSTRUCTIONS
        if self.arm in ("cli", "cli-allow", "cli-token"):
            text += "\n\n" + self.pair["cli"].get("intro", "")
        if self.arm == "cli+skill":
            text += "\n\n" + self.pair["cli"].get("intro", "")
            text += "\n\n" + (self.pair_dir / self.pair["skill"]).read_text()
        return f"{text}\n\nTask:\n{self.prompt}"

    def mcp_server(self) -> McpServerSpec | None:
        """The MCP server this arm connects to, or None for CLI arms."""
        name = self.pair["name"]
        if self.arm == "mcp-scoped":
            if not self.pair["mcp"].get("scoped_env"):
                # native CLIs list every server tool; only a server-side selection scopes them
                raise ValueError(f"pair {name!r} has no server-side scoped tool set")
            command, args, _ = mcp_arm_server(self.pair, "mcp-full", self.credentials)
            return McpServerSpec(name, command, args, mcp_env(self.pair, self.credentials, True))
        if self.arm in ("mcp-full", "mcp-allow", "mcp-readonly", "mcp-token"):
            command, args, env = mcp_arm_server(self.pair, self.arm, self.credentials)
            return McpServerSpec(name, command, args, env)
        if self.arm in ("mcp-proxy", "mcp-proxy-passthrough"):
            exposure = "router" if self.arm == "mcp-proxy" else "passthrough"
            command, args, env = leanproxy_command(
                self.pair, self.credentials, governor=True, exposure=exposure
            )
            return McpServerSpec(f"{name}-proxy", command, args, env)
        if self.arm.startswith("cli"):
            return None
        raise ValueError(f"arm {self.arm!r} is not available in the native track")

    def cli_env(self) -> dict[str, str]:
        """Credentials for the shell: the service token only in CLI arms.

        GH_CONFIG_DIR points at an empty directory in every arm, so `gh` can never
        fall back to the person's own GitHub login.
        """
        gh_config = self.workdir / ".gh-config"
        gh_config.mkdir(exist_ok=True)
        env = {"GH_CONFIG_DIR": str(gh_config), "GH_PROMPT_DISABLED": "1", "NO_COLOR": "1"}
        if self.interface == "cli":
            env.update(cli_arm_env(self.pair, self.arm, self.credentials))
        return env

    def allowed_programs(self) -> list[str]:
        return sorted(cli_allowed(self.pair))

    def allowed_subcommands(self) -> dict[str, list[str]]:
        """Programs limited to some subcommands (a read-only pair or cli-allow), by program."""
        return arm_subcommands(self.pair, self.arm) if self.interface == "cli" else {}

    def allowed_tools(self) -> list[str] | None:
        """For mcp-allow: the only MCP tools the client may call."""
        return allowed_mcp_tools(self.pair) if self.arm == "mcp-allow" else None

    def require_no_subcommand_limits(self, harness: str) -> None:
        """For harnesses that cannot limit subcommands: refuse rather than run unguarded."""
        if self.interface == "cli" and self.allowed_subcommands():
            raise ValueError(
                f"pair {self.pair['name']!r} limits {', '.join(self.allowed_subcommands())} to "
                f"read-only subcommands, which {harness} cannot enforce; use claude-code or the "
                "API track"
            )
        if self.arm == "mcp-allow":
            raise ValueError(
                f"{harness} has no per-tool permission rules for MCP servers, so it cannot run "
                "mcp-allow; use claude-code or the API track"
            )

    def secret_names(self) -> tuple[str, ...]:
        """Credential variables of this pair, stripped from the inherited environment."""
        names = set(self.pair["cli"].get("env") or {}) | set(self.pair["mcp"].get("env") or {})
        for side in ((self.pair.get("security") or {}).get("token_env") or {}).values():
            names |= set(side or {})
        names |= set((self.pair.get("security") or {}).get("cli_env") or {})
        return tuple(sorted(names))


@dataclass
class Invocation:
    argv: list[str]
    env: dict[str, str]
    cwd: Path
    unset_env: tuple[str, ...] = (
        "GH_TOKEN", "GITHUB_TOKEN", "GITHUB_PERSONAL_ACCESS_TOKEN", "DATABASE_URL",
        "DATABASE_URI", "PGHOST", "PGPORT", "PGUSER", "PGPASSWORD", "PGDATABASE", "PGSERVICE",
        "PGPASSFILE",
    )  # fmt: skip


RESULT_HEAD = 600


@dataclass
class ParsedCall:
    tool: str
    arguments: Any
    failed: bool = False
    denied: bool = False  # refused by the harness's permission rules
    error: str | None = None
    result_chars: int = 0
    # first characters of the output: a refusal can come back as normal output
    # (psql prints "ERROR: permission denied" and exits 0 after a later command)
    result_head: str | None = None
    shell_command: str | None = None
    mcp: bool = False


@dataclass
class ParsedRun:
    answer: str = ""
    turns: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    reasoning_tokens: int = 0
    first_request_input_tokens: int | None = None
    reported_cost_usd: float | None = None
    duration_s: float | None = None
    calls: list[ParsedCall] = field(default_factory=list)
    thinking: list[str] = field(default_factory=list)
    error: str | None = None
    model: str | None = None


def load_events(lines: list[str]) -> list[dict[str, Any]]:
    events = []
    for line in lines:
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return events


def text_of(content: Any) -> str:
    """Flatten a tool result or message content into text."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(text_of(c) for c in content)
    if isinstance(content, dict):
        for key in ("text", "content", "output", "aggregated_output"):
            if key in content:
                return text_of(content[key])
        return json.dumps(content)
    return str(content)


def drift_calls(interface: str, calls: list[ParsedCall], pattern: str | None = None) -> int:
    """Shell calls that reach the service directly while the arm is MCP-only."""
    if interface != "mcp":
        return 0
    drift = re.compile(pattern or _DEFAULT_DRIFT)
    return sum(1 for c in calls if c.shell_command and drift.search(c.shell_command))


class NativeHarness(ABC):
    """One agent CLI run headless."""

    name: str
    default_command: str
    command_env: str

    def command(self) -> list[str]:
        return shlex.split(os.environ.get(self.command_env, self.default_command))

    @abstractmethod
    def invocation(self, ctx: ArmContext) -> Invocation: ...

    @abstractmethod
    def parse(self, lines: list[str]) -> ParsedRun: ...
