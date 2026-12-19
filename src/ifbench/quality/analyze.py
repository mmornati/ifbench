"""Per-run reasoning-quality analysis over run records (dicts from the JSONL)."""

from __future__ import annotations

import json
import os
import re
from collections import Counter
from pathlib import Path
from typing import Any

from .gh import check_shell
from .mcp import check_mcp_call, load_snapshot

# Static findings: the model used something that does not exist or misused a schema.
STATIC_CATEGORIES = (
    "invented_command",
    "invented_flag",
    "invented_json_field",
    "invented_tool",
    "unknown_param",
    "missing_param",
    "schema_error",
)
# Runtime failures that no static check explains.
RUNTIME_CATEGORIES = (
    "unknown_identifier", "sql_syntax", "usage", "auth", "not_found", "validation",
    "rate_limit", "timeout", "other",
)  # fmt: skip
ERROR_CATEGORIES = STATIC_CATEGORIES + RUNTIME_CATEGORIES

SHELL_TOOLS = {"shell", "bash", "run_command", "run_shell_command"}
# Tools of the search arm and of leanproxy's router: the real tool is an argument.
WRAPPERS = {"call_tool": ("name", "arguments"), "invoke_tool": ("tool", "arguments")}
META_TOOLS = {"search_tools", "list_servers", "list_tools", "read_result", "submit"}

_RUNTIME = [
    # SQL: the model guessed a table, column or function that is not there
    ("unknown_identifier", r"(relation|column|function|schema|table) .{0,80} does not exist"),
    ("sql_syntax", r"syntax error at or near|unterminated quoted|syntax error at end of input"),
    ("usage", r"unknown (flag|command|shorthand)|accepts? \d+ arg|^usage:|invalid argument"),
    ("auth", r"\b401\b|\b403\b|bad credentials|authenticat|permission denied|forbidden"),
    ("not_found", r"\b404\b|not found|could not resolve|no such|does not exist"),
    ("rate_limit", r"\b429\b|rate limit|secondary rate"),
    ("validation", r"\b422\b|validation failed|invalid|is required|missing required"),
    ("timeout", r"timed? ?out|deadline exceeded"),
]
_MCP_PREFIX = re.compile(r"^mcp__([^_].*?)__(.+)$")


def classify_runtime(text: str | None) -> str:
    text = (text or "").lower()
    for category, pattern in _RUNTIME:
        if re.search(pattern, text, re.M):
            return category
    return "other"


def _args(arguments: Any) -> dict[str, Any]:
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except json.JSONDecodeError:
            return {}
    return arguments if isinstance(arguments, dict) else {}


def _shell_command(call: dict[str, Any]) -> str | None:
    if call.get("shell_command"):
        return call["shell_command"]
    if call.get("tool", "").lower() in SHELL_TOOLS:
        args = _args(call.get("arguments"))
        return args.get("command") or args.get("CommandLine")
    return None


def resolve_mcp(call: dict[str, Any], track: str) -> tuple[str, Any] | None:
    """The MCP tool a call really targets, or None when it is not an MCP call."""
    name = call.get("tool", "")
    from_mcp = track == "api"  # Inspect: every non-shell tool comes from MCP
    if m := _MCP_PREFIX.match(name):
        name, from_mcp = m.group(2), True
    elif call.get("mcp") and "/" in name:
        name, from_mcp = name.split("/", 1)[1], True
    from_mcp = from_mcp or bool(call.get("mcp"))
    if name.lower() in SHELL_TOOLS or name in META_TOOLS:
        return None
    if name in WRAPPERS:
        key, args_key = WRAPPERS[name]
        args = _args(call.get("arguments"))
        inner = args.get(key)
        return (str(inner), args.get(args_key) or {}) if inner else None
    if not from_mcp:
        return None  # a native CLI's own built-in (Read, WebSearch, ...)
    return name, call.get("arguments")


def unprefix(name: str, tools: dict[str, Any], server: str | None = None) -> str:
    """The upstream tool behind a name as leanproxy shows it.

    Passthrough lists tools as `<server>__<tool>`. The router's search (leanproxy 1.4)
    prints `<server>_<tool>`; the model copies it into `invoke_tool` and the proxy strips
    the server, so the name is the proxy's, not the model's invention.
    """
    if name in tools:
        return name
    if "__" in name and (bare := name.split("__", 1)[1]) in tools:
        return bare
    if server and name.startswith(f"{server}_") and (bare := name[len(server) + 1 :]) in tools:
        return bare
    return name


def _key(call: dict[str, Any]) -> str:
    return json.dumps([call.get("tool"), call.get("arguments")], sort_keys=True, default=str)


def analyze_record(record: dict[str, Any], tools: dict[str, Any] | None) -> dict[str, Any]:
    """Quality findings for one run; `tools` is the MCP snapshot's tool map."""
    findings: list[dict[str, Any]] = []
    seen: set[str] = set()
    redundant = retries = 0
    track = record.get("track", "api")
    calls = record.get("calls") or []
    for index, call in enumerate(calls):
        static: list[dict[str, str]] = []
        command = _shell_command(call)
        if command:
            static = check_shell(command)
        elif tools is not None and (target := resolve_mcp(call, track)):
            server = _args(call.get("arguments")).get("server")
            static = check_mcp_call(
                unprefix(target[0], tools, server if isinstance(server, str) else None),
                target[1],
                tools,
            )
        for f in static:
            findings.append({**f, "call": index, "failed": bool(call.get("failed"))})
        if call.get("failed") and not static:
            findings.append(
                {
                    "category": classify_runtime(call.get("error")),
                    "detail": (call.get("error") or "")[:200],
                    "call": index,
                    "failed": True,
                }
            )
        key = _key(call)
        redundant += key in seen
        seen.add(key)
        if call.get("failed") and index + 1 < len(calls):
            retries += calls[index + 1].get("tool") == call.get("tool")
    counts = Counter(f["category"] for f in findings)
    failed = any(c.get("failed") for c in calls)
    return {
        "findings": findings,
        "counts": dict(counts),
        "static_errors": sum(counts[c] for c in STATIC_CATEGORIES),
        "runtime_errors": sum(counts[c] for c in RUNTIME_CATEGORIES),
        "silent_errors": sum(
            1 for f in findings if f["category"] in STATIC_CATEGORIES and not f["failed"]
        ),
        "retries": retries,
        "redundant_calls": redundant,
        "recovered": bool(failed and record.get("success")),
    }


def pair_tools(pair: str) -> dict[str, Any] | None:
    """The pair's MCP tool snapshot, or None when a custom server replaces it."""
    if os.environ.get(f"IFBENCH_{pair.upper()}_MCP_COMMAND"):
        return None  # the snapshot describes the real server, not the override
    path = Path(__file__).parent.parent / "pairs" / pair / "mcp_tools.json"
    return load_snapshot(str(path))["tools"] if path.exists() else None


def analyze_records(
    records: list[dict[str, Any]], *, recount: bool = False
) -> list[dict[str, Any]]:
    """Fill in missing quality findings; `recount` recomputes the stored ones too.

    Redacted records keep their stored counts: their call arguments are gone.
    """
    for record in records:
        missing = not record.get("quality") or "counts" not in record["quality"]
        if missing or (recount and not record.get("redacted")):
            labels = (record.get("quality") or {}).get("judge")
            record["quality"] = analyze_record(record, pair_tools(record.get("pair", "")))
            if labels:
                record["quality"]["judge"] = labels
    return records
