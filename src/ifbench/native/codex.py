"""Codex CLI in non-interactive mode (`codex exec --json`).

Each run gets its own CODEX_HOME with a generated config.toml (MCP server,
sandbox, shell environment) and a link to the person's auth.json, so their
sign-in is reused but none of their own config or MCP servers leak in.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from .base import (
    ArmContext,
    Invocation,
    NativeHarness,
    ParsedCall,
    ParsedRun,
    load_events,
    text_of,
)


def _toml_str(value: str) -> str:
    return json.dumps(value)  # JSON strings are valid TOML basic strings


def _toml_list(values: list[str]) -> str:
    return "[" + ", ".join(_toml_str(v) for v in values) + "]"


class Codex(NativeHarness):
    name = "codex"
    default_command = "codex"
    command_env = "IFBENCH_CODEX_COMMAND"

    def user_home(self) -> Path:
        return Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))

    def invocation(self, ctx: ArmContext) -> Invocation:
        ctx.require_no_subcommand_limits("codex")
        home = ctx.workdir / ".codex-home"
        home.mkdir(exist_ok=True)
        auth = self.user_home() / "auth.json"
        if auth.exists():
            (home / "auth.json").symlink_to(auth)
        server = ctx.mcp_server()
        lines = []
        if server is None:
            # CLI arms: the shell needs the network and the GH_TOKEN variable,
            # which Codex strips by default because its name contains TOKEN.
            lines += [
                'sandbox_mode = "workspace-write"',
                "[sandbox_workspace_write]",
                "network_access = true",
                "[shell_environment_policy]",
                "ignore_default_excludes = true",
            ]
        else:
            # MCP arms: the shell stays read-only and offline, so the service is
            # reachable only through the MCP server.
            lines += ['sandbox_mode = "read-only"', f"[mcp_servers.{_toml_key(server.name)}]"]
            lines += [f"command = {_toml_str(server.command)}", f"args = {_toml_list(server.args)}"]
            env = ", ".join(f"{_toml_str(k)} = {_toml_str(v)}" for k, v in server.env.items())
            lines += [f"env = {{ {env} }}"]
        config = home / "config.toml"
        config.write_text("\n".join(lines) + "\n")
        os.chmod(config, 0o600)

        argv = [*self.command(), "exec", "--json", "--skip-git-repo-check", "-C", str(ctx.workdir)]
        if ctx.model:
            argv += ["-m", ctx.model]
        argv.append(ctx.full_prompt())
        env = {**ctx.cli_env(), "CODEX_HOME": str(home)}
        return Invocation(argv=argv, env=env, cwd=ctx.workdir)

    def parse(self, lines: list[str]) -> ParsedRun:
        run = ParsedRun()
        messages: list[str] = []
        for ev in load_events(lines):
            kind = ev.get("type")
            if kind == "turn.completed":
                usage = ev.get("usage") or {}
                cached = usage.get("cached_input_tokens", 0)
                run.input_tokens += usage.get("input_tokens", 0) - cached
                run.cache_read_tokens += cached
                run.output_tokens += usage.get("output_tokens", 0)
                run.reasoning_tokens += usage.get("reasoning_output_tokens", 0)
                run.turns += 1
                if run.first_request_input_tokens is None:
                    run.first_request_input_tokens = usage.get("input_tokens", 0)
            elif kind in ("turn.failed", "error"):
                err = ev.get("error") or {}
                run.error = err.get("message") if isinstance(err, dict) else ev.get("message")
                run.error = run.error or kind
            elif kind == "item.completed":
                item = ev.get("item") or {}
                itype = item.get("type") or item.get("item_type")
                if itype == "agent_message":
                    messages.append(item.get("text", ""))
                elif itype == "reasoning":
                    run.thinking.append(item.get("text", ""))
                elif itype == "command_execution":
                    output = item.get("aggregated_output", "")
                    code = item.get("exit_code")
                    run.calls.append(
                        ParsedCall(
                            tool="shell",
                            arguments={"command": item.get("command")},
                            failed=bool(code) or item.get("status") == "failed",
                            error=output[-500:] if code else None,
                            result_chars=len(output),
                            shell_command=item.get("command"),
                        )
                    )
                elif itype == "mcp_tool_call":
                    error = item.get("error")
                    result = text_of((item.get("result") or {}).get("content"))
                    run.calls.append(
                        ParsedCall(
                            tool=item.get("tool", ""),
                            arguments=item.get("arguments"),
                            failed=bool(error) or item.get("status") == "failed",
                            error=text_of(error) if error else None,
                            result_chars=len(result),
                            mcp=True,
                        )
                    )
        run.answer = messages[-1] if messages else ""
        return run


def _toml_key(name: str) -> str:
    return name if name.replace("-", "").replace("_", "").isalnum() else _toml_str(name)
