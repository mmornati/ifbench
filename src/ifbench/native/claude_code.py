"""Claude Code in headless mode (`claude -p --output-format stream-json`)."""

from __future__ import annotations

import json
import os

from .base import (
    RESULT_HEAD,
    ArmContext,
    Invocation,
    NativeHarness,
    ParsedCall,
    ParsedRun,
    load_events,
    text_of,
)

# CLI arms may run only the pair's allowed programs without a permission prompt.
# Anything else is denied (permission mode dontAsk), so the agent cannot touch the machine.

# Subcommands of allowed programs that run other commands; denied whenever the program
# is allowed. Escapes a prefix rule cannot express (awk system(), sed's e flag, psql's
# \!) are listed as known holes by `ifbench guard-check`.
EXEC_ESCAPES = {
    "gh": ["alias", "extension", "ext", "config set"],
    "git": ["-c", "config", "--config-env"],
}


class ClaudeCode(NativeHarness):
    name = "claude-code"
    default_command = "claude"
    command_env = "IFBENCH_CLAUDE_CODE_COMMAND"

    def invocation(self, ctx: ArmContext) -> Invocation:
        argv = [
            *self.command(),
            "-p",
            ctx.full_prompt(),
            "--output-format",
            "stream-json",
            "--verbose",
            "--strict-mcp-config",
            "--setting-sources",
            "project",
            "--permission-mode",
            "dontAsk",
        ]
        if ctx.model:
            argv += ["--model", ctx.model]
        server = ctx.mcp_server()
        if server is None:
            argv += ["--tools", "Bash"]
            limited = ctx.allowed_subcommands()
            rules = [f"Bash({p}:*)" for p in ctx.allowed_programs() if p not in limited]
            denied = []
            for program, prefixes in limited.items():
                rules += [f"Bash({program} {s}:*)" for s in prefixes if not s.startswith("!")]
                rules += [f"Bash({program} --help)", f"Bash({program} help:*)"]
                denied += [f"Bash({program} {s[1:]}:*)" for s in prefixes if s.startswith("!")]
            for program in ctx.allowed_programs():
                denied += [f"Bash({program} {s}:*)" for s in EXEC_ESCAPES.get(program, [])]
            argv += ["--allowedTools", *rules]
            if denied:
                argv += ["--disallowedTools", *denied]
        else:
            config = ctx.workdir / "mcp.json"
            config.write_text(
                json.dumps(
                    {
                        "mcpServers": {
                            server.name: {
                                "type": "stdio",
                                "command": server.command,
                                "args": server.args,
                                "env": server.env,
                            }
                        }
                    }
                )
            )
            os.chmod(config, 0o600)
            argv += ["--tools", "", "--mcp-config", str(config)]
            allowed = ctx.allowed_tools()
            if allowed:
                # mcp-allow: every tool stays listed; calls outside the list are denied
                argv += ["--allowedTools", *(f"mcp__{server.name}__{t}" for t in allowed)]
            else:
                argv += ["--allowedTools", f"mcp__{server.name}"]
        return Invocation(argv=argv, env=ctx.cli_env(), cwd=ctx.workdir)

    def parse(self, lines: list[str]) -> ParsedRun:
        run = ParsedRun()
        pending: dict[str, ParsedCall] = {}
        for ev in load_events(lines):
            kind = ev.get("type")
            if kind == "system" and ev.get("subtype") == "init":
                run.model = ev.get("model")
            elif kind == "assistant":
                msg = ev.get("message", {})
                usage = msg.get("usage") or {}
                if run.first_request_input_tokens is None and usage:
                    run.first_request_input_tokens = (
                        usage.get("input_tokens", 0)
                        + usage.get("cache_read_input_tokens", 0)
                        + usage.get("cache_creation_input_tokens", 0)
                    )
                for block in msg.get("content", []):
                    if block.get("type") == "tool_use":
                        args = block.get("input")
                        call = ParsedCall(
                            tool=block.get("name", ""),
                            arguments=args,
                            shell_command=args.get("command")
                            if block.get("name") == "Bash" and isinstance(args, dict)
                            else None,
                            mcp=block.get("name", "").startswith("mcp__"),
                        )
                        pending[block.get("id", "")] = call
                        run.calls.append(call)
                    elif block.get("type") == "thinking" and block.get("thinking"):
                        run.thinking.append(block["thinking"])
            elif kind == "user":
                for block in ev.get("message", {}).get("content", []):
                    if isinstance(block, dict) and block.get("type") == "tool_result":
                        call = pending.get(block.get("tool_use_id", ""))
                        if call:
                            text = text_of(block.get("content"))
                            call.result_chars = len(text)
                            call.result_head = text[:RESULT_HEAD]
                            if block.get("is_error"):
                                call.failed, call.error = True, text[:500]
            elif kind == "result":
                for denial in ev.get("permission_denials") or []:
                    call = pending.get(denial.get("tool_use_id", ""))
                    if call:
                        call.denied = call.failed = True
                usage = ev.get("usage") or {}
                run.input_tokens = usage.get("input_tokens", 0)
                run.output_tokens = usage.get("output_tokens", 0)
                run.cache_read_tokens = usage.get("cache_read_input_tokens", 0)
                run.cache_write_tokens = usage.get("cache_creation_input_tokens", 0)
                run.turns = ev.get("num_turns", 0)
                run.reported_cost_usd = ev.get("total_cost_usd")
                if ev.get("duration_ms") is not None:
                    run.duration_s = ev["duration_ms"] / 1000
                run.answer = ev.get("result") or ""
                if ev.get("is_error") or ev.get("subtype", "success") != "success":
                    run.error = ev.get("subtype") or "error"
        return run
