"""A tiny stdio MCP server used by the dry-run tests in place of github-mcp-server."""

import os

from mcp.server.mcpserver import MCPServer

app = MCPServer("fake-github")


@app.tool()
def list_issues(repo: str, state: str = "open", label: str | None = None) -> str:
    """List issues in a repository."""
    toolsets = os.environ.get("GITHUB_TOOLSETS", "default")
    tools = os.environ.get("GITHUB_TOOLS", "")
    return (
        f"repo={repo} state={state} label={label} toolsets={toolsets} tools={tools} issues=[1,4,6]"
    )


@app.tool()
def whoami() -> str:
    """Return the authenticated user, proving the token reached the server."""
    return "token-set" if os.environ.get("GITHUB_PERSONAL_ACCESS_TOKEN") else "no-token"


if __name__ == "__main__":
    app.run()
