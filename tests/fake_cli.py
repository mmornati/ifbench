"""Stand-in for claude / codex / agy that prints a canned JSON event stream.

Usage: fake_cli.py <claude-code|codex|antigravity> <the real CLI's arguments...>
It answers "3" after one tool call, which passes task gh-r01.
"""

import json
import os
import sys

kind, argv = sys.argv[1], sys.argv[2:]
mcp = (
    "--mcp-config" in argv
    or os.path.exists(".agents/mcp_config.json")
    or (
        os.path.exists(os.path.join(os.environ.get("CODEX_HOME", "/nonexistent"), "config.toml"))
        and "mcp_servers" in open(os.path.join(os.environ["CODEX_HOME"], "config.toml")).read()
    )
)
drift = os.environ.get("FAKE_DRIFT") == "1"
answer = "There are 3 open bug issues."


def out(obj):
    print(json.dumps(obj), flush=True)


if kind == "claude-code":
    out({"type": "system", "subtype": "init", "model": "claude-sonnet-5-5", "tools": []})
    tool = (
        ("mcp__github__list_issues", {"state": "open"})
        if mcp
        else ("Bash", {"command": "gh issue list"})
    )
    if drift:
        tool = ("Bash", {"command": "gh issue list --label bug"})
    usage = {
        "input_tokens": 50,
        "cache_read_input_tokens": 900,
        "cache_creation_input_tokens": 100,
        "output_tokens": 20,
    }
    out(
        {
            "type": "assistant",
            "message": {
                "usage": usage,
                "content": [
                    {"type": "thinking", "thinking": "I should list the bugs."},
                    {"type": "tool_use", "id": "t1", "name": tool[0], "input": tool[1]},
                ],
            },
        }
    )
    out(
        {
            "type": "user",
            "message": {
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": "t1",
                        "content": [{"type": "text", "text": "#1 #4 #6"}],
                        "is_error": False,
                    }
                ]
            },
        }
    )
    out(
        {
            "type": "assistant",
            "message": {"usage": usage, "content": [{"type": "text", "text": answer}]},
        }
    )
    out(
        {
            "type": "result",
            "subtype": "success",
            "is_error": False,
            "result": answer,
            "num_turns": 2,
            "duration_ms": 4200,
            "total_cost_usd": 0.0123,
            "usage": {
                "input_tokens": 100,
                "cache_read_input_tokens": 1800,
                "cache_creation_input_tokens": 100,
                "output_tokens": 40,
            },
        }
    )
elif kind == "codex":
    out({"type": "thread.started", "thread_id": "x"})
    out({"type": "turn.started"})
    out({"type": "item.completed", "item": {"id": "r", "type": "reasoning", "text": "List bugs."}})
    if mcp and not drift:
        out(
            {
                "type": "item.completed",
                "item": {
                    "id": "m",
                    "type": "mcp_tool_call",
                    "server": "github",
                    "tool": "list_issues",
                    "arguments": {"state": "open"},
                    "result": {"content": [{"type": "text", "text": "#1 #4 #6"}]},
                    "status": "completed",
                },
            }
        )
    else:
        out(
            {
                "type": "item.completed",
                "item": {
                    "id": "c",
                    "type": "command_execution",
                    "command": "bash -lc 'gh issue list'",
                    "aggregated_output": "#1 #4 #6",
                    "exit_code": 0,
                    "status": "completed",
                },
            }
        )
    out({"type": "item.completed", "item": {"id": "a", "type": "agent_message", "text": answer}})
    out(
        {
            "type": "turn.completed",
            "usage": {
                "input_tokens": 2000,
                "cached_input_tokens": 1500,
                "output_tokens": 60,
                "reasoning_output_tokens": 20,
            },
        }
    )
elif kind == "antigravity":
    out({"event": "init", "model": "gemini-3.5-flash", "permission_mode": "always-proceed"})
    if mcp and not drift:
        info = {"name": "github/list_issues", "parameters": {"state": "open"}, "output": "#1 #4 #6"}
    else:
        info = {
            "name": "run_command",
            "parameters": {"CommandLine": "gh issue list"},
            "output": "#1 #4 #6",
        }
    out({"event": "step_update", "step_update": {"step_type": "tool", "tool_info": info}})
    out(
        {
            "event": "step_update",
            "step_update": {"step_type": "agent_response", "text_delta": answer},
        }
    )
    out(
        {
            "event": "result",
            "result": {
                "conversation_id": "c",
                "status": "SUCCESS",
                "response": answer,
                "duration_seconds": 3.5,
                "num_turns": 2,
                "usage": {
                    "input_tokens": 1500,
                    "output_tokens": 30,
                    "thinking_tokens": 10,
                    "cache_read_tokens": 0,
                    "total_tokens": 1540,
                },
            },
        }
    )
else:
    sys.exit(f"unknown kind {kind}")
