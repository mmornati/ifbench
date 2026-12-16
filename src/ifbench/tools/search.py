"""Deferred MCP tools behind a search step (the `mcp+search` arm).

Providers ship their own tool search (Anthropic, OpenAI), but each works differently
and only for its own models. This arm is a provider-neutral version of the same idea:
the agent starts with two small tools, finds the MCP tools it needs with
`search_tools`, then runs them with `call_tool`. Every model sees the same mechanism.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from typing import Any

from inspect_ai.tool import Tool, ToolDef, ToolError, mcp_tools, tool
from inspect_ai.tool._mcp._types import MCPServer

_WORD = re.compile(r"[a-z0-9]+")


def _tokens(text: str) -> list[str]:
    return _WORD.findall(text.lower().replace("_", " "))


def bm25_rank(query: str, docs: dict[str, str], k1: float = 1.5, b: float = 0.75) -> list[str]:
    """Rank doc ids by BM25 score for the query (highest first, zero scores dropped)."""
    tokenized = {name: _tokens(text) for name, text in docs.items()}
    n = len(tokenized) or 1
    avg = sum(len(t) for t in tokenized.values()) / n or 1.0
    df = Counter(term for toks in tokenized.values() for term in set(toks))
    scores: dict[str, float] = {}
    for name, toks in tokenized.items():
        tf = Counter(toks)
        score = 0.0
        for term in set(_tokens(query)):
            if term not in tf:
                continue
            idf = math.log(1 + (n - df[term] + 0.5) / (df[term] + 0.5))
            score += idf * tf[term] * (k1 + 1) / (tf[term] + k1 * (1 - b + b * len(toks) / avg))
        if score > 0:
            scores[name] = score
    return sorted(scores, key=lambda s: -scores[s])


def search_surface(server: MCPServer, max_results: int = 5) -> list[Any]:
    """Tools for the search arm. The empty `mcp_tools` source keeps the server connected."""
    keepalive = mcp_tools(server, tools=["__ifbench_none__"])

    async def catalog() -> dict[str, Tool]:
        return {ToolDef(t).name: t for t in await server.tools()}

    @tool(name="search_tools")
    def search_tools() -> Tool:
        async def execute(query: str) -> str:
            """Search the available service tools by what you want to do.

            Args:
                query: Plain words describing the action, e.g. "list issues with a label".

            Returns:
                The best matching tools with their descriptions and JSON input schemas.
            """
            tools = await catalog()
            docs = {name: f"{name} {ToolDef(t).description}" for name, t in tools.items()}
            ranked = bm25_rank(query, docs)[:max_results]
            if not ranked:
                return "No matching tools. Try other words."
            out = []
            for name in ranked:
                d = ToolDef(tools[name])
                schema = d.parameters.model_dump(exclude_none=True)
                out.append({"name": name, "description": d.description, "input_schema": schema})
            return json.dumps(out, indent=1)

        return execute

    @tool(name="call_tool")
    def call_tool() -> Tool:
        async def execute(name: str, arguments: dict[str, Any] | None = None) -> str:
            """Run a service tool found with search_tools.

            Args:
                name: Exact tool name from search_tools.
                arguments: The tool's arguments as an object matching its input schema.

            Returns:
                The tool's result.
            """
            tools = await catalog()
            if name not in tools:
                raise ToolError(f"unknown tool {name!r}; use search_tools to find tool names")
            result = await tools[name](**(arguments or {}))
            if isinstance(result, list):
                return "\n".join(getattr(p, "text", None) or str(p) for p in result)
            return str(result)

        return execute

    return [keepalive, search_tools(), call_tool()]
