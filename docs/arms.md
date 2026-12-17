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

## How each arm reaches the service

The diagrams play step by step (they are animated SVGs made with [DynamicArchitectViewer](https://github.com/Osg-Junue/DynamicArchitectViewer) from `docs/diagrams/*.dav`). Numbers are medians from the published GitHub run: Claude Code, Claude Fable 5.2, 20 read tasks.

### CLI: one shell, one command

![cli arm: the agent calls a shell tool restricted to gh, which calls the GitHub API](diagrams/cli.svg)

The context holds a single tool, so the first request is about 7k tokens. The model writes the `gh` command it learned in training and gets back a few hundred characters. Its weak spot is the shell itself: a wrong flag or a command outside the allowlist fails and costs a retry.

### MCP: typed tools, listed on every request

![mcp arm: the agent receives about 50 tool schemas, then makes one typed call](diagrams/mcp.svg)

Every request carries every tool schema: 26k tokens for `mcp-full`, 14k for `mcp-scoped`. That looks expensive, but the schemas never change, so after the first run they are read from the prompt cache at a fraction of the price. `mcp-full` sends 4.9x the tokens of `cli` and costs only about 25% more.

### leanproxy-mcp: passthrough vs router

![leanproxy-mcp: passthrough makes one call like mcp-full; router searches, receives large schemas, then invokes](diagrams/proxy.svg)

Both proxy arms put the same upstream server behind leanproxy-mcp. They differ in what the model sees:

| | `mcp-proxy-passthrough` | `mcp-proxy` (router) |
| --- | --- | --- |
| Tools in context | Every upstream tool, renamed `github__list_issues` | Three meta tools: `search_tools`, `invoke_tool`, `read_result` |
| First request | 26k tokens, like `mcp-full` | 6k tokens |
| Calls for a read task | 1 | 2: search, then invoke |
| Tool output per run | about 480 characters | about 18,500 characters |
| Tokens written to the cache | about 4,900 | about 16,000 |
| Cost per run | $0.068 | $0.176 |

### Why the router costs more than the server direct

Fewer tools in context does not mean a cheaper run. Three things add up:

1. **An extra round trip.** The model must search before it can act, so a read task takes 3 turns instead of 2, and every turn re-sends the conversation.
2. **Large search results.** `search_tools` answers with the full schemas of every match, about 18k characters per search. The model reads them once and never needs most of them.
3. **Cache writes, not reads.** A tool list is the same on every run, so it is cached and re-read for $0.20 per million tokens. Search results are new text each time, so they are written to the cache at $10 per million (Claude Fable 5.2): 50 times the price of a read. Cache writes make up most of a router run's cost.

On Postgres the effect is the same (2.37x the tokens of `cli`, $0.267 against $0.114 for `mcp-full`). A router pays off when the upstream tool list is far larger than what one search returns, and when search results stay small; returning names and one-line descriptions first, and a schema only on request, would cut most of this cost.

## The proxy arms need no setup

ifbench writes a leanproxy config per run, with the pair's MCP server as the only upstream. Secrets go through environment variables (`${IFBENCH_UPSTREAM_*}`), never into the file, and leanproxy runs with a private temporary HOME so your own proxy state never leaks into a run. Point `IFBENCH_LEANPROXY_COMMAND` at the binary if it is not on `PATH`.

## Subscription track mapping

| Arm | What the vendor CLI gets |
| --- | --- |
| `cli` / `cli+skill` | Shell restricted to the pair's CLI, credential only in the shell env |
| `mcp-full` / `mcp-scoped` | Built-in tools off, only the pair's MCP server |
| `mcp-proxy` / `mcp-proxy-passthrough` | The MCP server behind leanproxy-mcp (router or passthrough) |

`mcp-scoped` is skipped on the subscription track for servers without server-side tool selection (Postgres MCP Pro), because native CLIs list every tool a server offers.
