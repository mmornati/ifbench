"""Validate MCP tool calls against a snapshot of the server's tool schemas."""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator


@cache
def load_snapshot(path: str) -> dict[str, Any]:
    return json.loads(Path(path).read_text())


def check_mcp_call(
    tool: str, arguments: Any, tools: dict[str, dict[str, Any]]
) -> list[dict[str, str]]:
    """Findings for one call: invented tool, unknown or missing parameters, bad values."""
    if tool not in tools:
        return [{"category": "invented_tool", "detail": tool}]
    schema = tools[tool] or {}
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments) if arguments.strip() else {}
        except json.JSONDecodeError:
            return [{"category": "schema_error", "detail": f"{tool}: arguments are not JSON"}]
    arguments = arguments or {}
    if not isinstance(arguments, dict):
        return [{"category": "schema_error", "detail": f"{tool}: arguments are not an object"}]
    findings: list[dict[str, str]] = []
    known = set((schema.get("properties") or {}).keys())
    for name in arguments:
        if known and name not in known:
            findings.append({"category": "unknown_param", "detail": f"{tool}.{name}"})
    checked = {k: v for k, v in arguments.items() if not known or k in known}
    for error in Draft202012Validator(schema).iter_errors(checked):
        if error.validator == "required":
            category = "missing_param"
        elif error.validator == "additionalProperties":
            continue  # reported above as unknown_param
        else:
            category = "schema_error"
        where = ".".join(str(p) for p in error.absolute_path)
        detail = f"{tool}.{where}: {error.message}" if where else f"{tool}: {error.message}"
        findings.append({"category": category, "detail": detail[:200]})
    return findings
