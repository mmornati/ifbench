"""Snapshot an MCP server's tool list (names and input schemas) to JSON.

    GITHUB_TOOLSETS=all GITHUB_PERSONAL_ACCESS_TOKEN=x \\
        python scripts/snapshot_mcp_tools.py github-mcp-server stdio \\
        > src/ifbench/pairs/github/mcp_tools.json

The quality checks validate recorded MCP calls against this snapshot offline.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def snapshot(command: str, args: list[str]) -> dict:
    params = StdioServerParameters(command=command, args=args, env=dict(os.environ))
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        init = await session.initialize()
        tools = (await session.list_tools()).tools
    info = init.server_info
    return {
        "server": f"{info.name} {info.version}",
        "tools": {t.name: t.input_schema for t in sorted(tools, key=lambda t: t.name)},
    }


if __name__ == "__main__":
    data = asyncio.run(snapshot(sys.argv[1], sys.argv[2:]))
    json.dump(data, sys.stdout, indent=1, sort_keys=True)
    sys.stdout.write("\n")
