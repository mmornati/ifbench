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

The diagrams play step by step (they are animated SVGs made with [DynamicArchitectViewer](https://github.com/Osg-Junue/DynamicArchitectViewer) from `docs/diagrams/*.dav`). Numbers are medians from the published GitHub run: Claude Code, Claude Opus 5.5, leanproxy-mcp 1.4, 20 read tasks.

### CLI: one shell, one command

![cli arm: the agent calls a shell tool restricted to gh, which calls the GitHub API](diagrams/cli.svg)

The context holds a single tool, so the first request is about 6k tokens. The model writes the `gh` command it learned in training and gets back a few hundred characters. Its weak spot is the shell itself: a wrong flag or a command outside the allowlist fails and costs a retry.

### MCP: typed tools, listed on every request

![mcp arm: the agent receives about 50 tool schemas, then makes one typed call](diagrams/mcp.svg)

Every request carries every tool schema: 25k tokens for `mcp-full`, 13k for `mcp-scoped`. That looks expensive, but the schemas never change, so after the first run they are read from the prompt cache at a fraction of the price. `mcp-full` sends 5.5x the tokens of `cli` and costs about 50% more.

### leanproxy-mcp: passthrough vs router

![leanproxy-mcp: passthrough makes one call like mcp-full; router searches, receives compact matches, then invokes](diagrams/proxy.svg)

Both proxy arms put the same upstream server behind leanproxy-mcp. They differ in what the model sees:

| | `mcp-proxy-passthrough` | `mcp-proxy` (router) |
| --- | --- | --- |
| Tools in context | Every upstream tool, renamed `github__list_issues` | Three meta tools: `search_tools`, `invoke_tool`, `read_result` |
| First request | 24k tokens, like `mcp-full` | 5k tokens |
| Calls for a read task | 1 | 2: search, then invoke |
| Tool output per run | about 460 characters | about 2,300 characters |
| Tokens written to the cache | about 3,500 | about 4,300 |
| Total tokens per run | about 46,000 | about 12,000 |
| Cost per run | $0.033 | $0.031 |

### When the router pays off

The router trades a smaller context for an extra round trip: the model must search before it can act, so a read task takes 3 turns instead of 2, and every turn re-sends the conversation. Whether that pays depends on two things.

1. **What a search returns.** New text is written to the prompt cache at 25 times the price of a cache read (Claude Opus 5.5: $5 against $0.20 per million tokens), so a large search result is the expensive part of a router run. Up to leanproxy-mcp 1.3, `search_tools` answered with the full schema of every match, about 18,500 characters per run on GitHub; the router then cost $0.176 a run against $0.073 for `mcp-full` (Claude Fable 5.2). Since 1.4 it returns names and one-line descriptions, about 1,000 characters per search. On the same model the router now costs $0.072, the same as `mcp-full`, with a third of the tokens ([control runs](../results/README.md#same-model-control-leanproxy-mcp-13-vs-14-on-claude-fable-52)).
2. **How large the tool list is.** The bigger the upstream list, the more the router saves on every request. On Home Assistant (ha-mcp, 77 tools) `mcp-full` sends 26 times the tokens of `hass-cli`; the router brings that down to 1.1x and the cost from $0.103 to $0.041 a run. On Postgres (9 small tools) there is little to save, and the router costs about 12% more than the server direct ($0.055 against $0.049). On Playwright, where tasks are long browsing sessions, the extra search turns add up to $0.107 against $0.080.

So the router is worth it when the tool list is large, or when several servers sit behind one proxy; with one small server, passthrough or the server direct stays cheaper.

## The proxy arms need no setup

ifbench writes a leanproxy config per run, with the pair's MCP server as the only upstream. Secrets go through environment variables (`${IFBENCH_UPSTREAM_*}`), never into the file, and leanproxy runs with a private temporary HOME so your own proxy state never leaks into a run. Point `IFBENCH_LEANPROXY_COMMAND` at the binary if it is not on `PATH`.

## Subscription track mapping

| Arm | What the vendor CLI gets |
| --- | --- |
| `cli` / `cli+skill` | Shell restricted to the pair's CLI, credential only in the shell env |
| `mcp-full` / `mcp-scoped` | Built-in tools off, only the pair's MCP server |
| `mcp-proxy` / `mcp-proxy-passthrough` | The MCP server behind leanproxy-mcp (router or passthrough) |

`mcp-scoped` is skipped on the subscription track for servers without server-side tool selection (Postgres MCP Pro), because native CLIs list every tool a server offers.
