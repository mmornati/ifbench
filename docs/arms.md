# Arms: the interfaces under test

An *arm* is one way for the agent to reach the service. Every arm gets the same prompt, the same model and the same loop; only the interface changes. Only the arm's own process receives the service credential, so an agent cannot quietly switch interfaces (and when it tries, the attempt is counted as *drift*).

| Arm | What the agent gets |
| --- | --- |
| `cli` | One `shell` tool, allowlisted to the pair's CLI plus `jq` and coreutils |
| `cli+skill` | Same, plus a short SKILL.md of CLI recipes in the system prompt |
| `mcp-full` | The pair's MCP server as a user would enable it (github: `default,labels` toolsets, about 50 tools; postgres: all 9 tools) |
| `mcp-scoped` | Only the tools the suite needs (github: 16, server-side; postgres: 4, filtered on the client) |
| `mcp+search` | The `mcp-full` tools deferred behind `search_tools` + `call_tool` (BM25), the same for every model |
| `mcp-proxy` | The `mcp-full` server behind [leanproxy-mcp](https://github.com/mmornati/leanproxy-mcp) in router mode, response governor on |
| `mcp-proxy-raw` | Same proxy with the response governor off, to separate schema savings from result trimming |
| `mcp-proxy-passthrough` | Subscription track: the proxy exposing every upstream tool directly |

## Why these arms

- **`cli` vs `mcp-full`** is the headline question: does a model do better with a shell and a CLI it already knows, or with typed tools?
- **`cli+skill`** checks whether a page of recipes closes the gap a CLI has (discoverability).
- **`mcp-scoped`** and **`mcp+search`** measure how much of an MCP server's cost is its tool list.
- **`mcp-proxy*`** test a real-world fix for that cost: an MCP proxy that routes and trims.

## The proxy arms need no setup

ifbench writes a leanproxy config per run, with the pair's MCP server as the only upstream. Secrets go through environment variables (`${IFBENCH_UPSTREAM_*}`), never into the file, and leanproxy runs with a private temporary HOME so your own proxy state never leaks into a run. Point `IFBENCH_LEANPROXY_COMMAND` at the binary if it is not on `PATH`.

## Subscription track mapping

| Arm | What the vendor CLI gets |
| --- | --- |
| `cli` / `cli+skill` | Shell restricted to the pair's CLI, credential only in the shell env |
| `mcp-full` / `mcp-scoped` | Built-in tools off, only the pair's MCP server |
| `mcp-proxy` / `mcp-proxy-passthrough` | The MCP server behind leanproxy-mcp (router or passthrough) |

`mcp-scoped` is skipped on the subscription track for servers without server-side tool selection (Postgres MCP Pro), because native CLIs list every tool a server offers.
