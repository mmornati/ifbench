"""Reasoning-quality analysis of recorded runs (milestone M3).

Static checks replay every recorded tool call against a snapshot of the real
interface: `gh` subcommands, flags and JSON fields for the CLI, tool names and
input schemas for the MCP server. Runtime failures are sorted into an error
taxonomy, and an optional LLM judge labels what went wrong in failed runs.
"""

from .analyze import ERROR_CATEGORIES, analyze_record, analyze_records

__all__ = ["ERROR_CATEGORIES", "analyze_record", "analyze_records"]
