#!/usr/bin/env bash
# Install Postgres MCP Pro (crystaldba/postgres-mcp 0.3.0) as a uv tool.
# Its PyPI release pins pglast 7.2 (no longer on PyPI) and predates MCP SDK 2.x,
# so both are overridden.
set -euo pipefail
overrides="$(mktemp)"
printf 'pglast==7.25\nmcp<2\n' > "$overrides"
uv tool install --python 3.12 --overrides "$overrides" postgres-mcp==0.3.0
rm -f "$overrides"
