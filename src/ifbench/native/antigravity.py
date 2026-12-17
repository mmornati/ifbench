"""Antigravity CLI in headless mode (`agy -p --output-format stream-json`).

MCP servers go in the run's own workspace config (`.agents/mcp_config.json`), so
the person's global servers are not touched. Antigravity reports thinking token
counts but not thinking text.
"""

from __future__ import annotations

import json
import os

from .base import (
    ArmContext,
    Invocation,
    NativeHarness,
    ParsedCall,
    ParsedRun,
    load_events,
    text_of,
)

SHELL_TOOLS = {"run_command", "run_shell_command", "shell"}


class Antigravity(NativeHarness):
    name = "antigravity"
    default_command = "agy"
    command_env = "IFBENCH_ANTIGRAVITY_COMMAND"

    def invocation(self, ctx: ArmContext) -> Invocation:
        ctx.require_no_subcommand_limits("antigravity")
        server = ctx.mcp_server()
        if server is not None:
            config_dir = ctx.workdir / ".agents"
            config_dir.mkdir(exist_ok=True)
            config = config_dir / "mcp_config.json"
            config.write_text(
                json.dumps(
                    {
                        "mcpServers": {
                            server.name: {
                                "command": server.command,
                                "args": server.args,
                                "env": server.env,
                            }
                        }
                    }
                )
            )
            os.chmod(config, 0o600)
        argv = [
            *self.command(),
            "-p",
            ctx.full_prompt(),
            "--output-format",
            "stream-json",
            # headless runs cannot answer permission prompts; the run happens in
            # an empty temporary workspace, and gh has no credentials in MCP arms
            "--dangerously-skip-permissions",
        ]
        if ctx.model:
            argv += ["--model", ctx.model]
        return Invocation(argv=argv, env=ctx.cli_env(), cwd=ctx.workdir)

    def parse(self, lines: list[str]) -> ParsedRun:
        run = ParsedRun()
        texts: list[str] = []
        for ev in load_events(lines):
            kind = ev.get("event")
            if kind == "init":
                run.model = ev.get("model") or (ev.get("init") or {}).get("model")
            elif kind == "step_update":
                step = ev.get("step_update") or {}
                if step.get("text_delta") and step.get("step_type") == "agent_response":
                    texts.append(step["text_delta"])
                info = step.get("tool_info")
                if (
                    step.get("step_type") == "tool"
                    and info
                    and step.get("status", "done") != "running"
                ):
                    params = info.get("parameters") or {}
                    output = text_of(info.get("output"))
                    error = info.get("error")
                    name = info.get("name", "")
                    run.calls.append(
                        ParsedCall(
                            tool=name,
                            arguments=params,
                            failed=bool(error),
                            error=text_of(error.get("message"))
                            if isinstance(error, dict)
                            else None,
                            result_chars=len(output),
                            shell_command=params.get("CommandLine") or params.get("command")
                            if name in SHELL_TOOLS
                            else None,
                            mcp="/" in name,
                        )
                    )
            elif kind == "result":
                result = ev.get("result") or ev
                usage = result.get("usage") or {}
                # The docs do not say whether input_tokens includes cached tokens;
                # they are recorded as reported. Thinking is billed as output.
                run.input_tokens = usage.get("input_tokens", 0)
                run.cache_read_tokens = usage.get("cache_read_tokens", 0)
                run.output_tokens = usage.get("output_tokens", 0) + usage.get("thinking_tokens", 0)
                run.reasoning_tokens = usage.get("thinking_tokens", 0)
                run.turns = result.get("num_turns", 0)
                run.duration_s = result.get("duration_seconds")
                run.answer = result.get("response") or "".join(texts)
                if result.get("status", "SUCCESS") != "SUCCESS":
                    run.error = result.get("status")
        if not run.answer:
            run.answer = "".join(texts)
        return run
