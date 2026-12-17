<div align="center">

# ifbench

### MCP or CLI? Stop guessing. Measure.

**The same agent, the same tasks, one interface at a time.**<br>
ifbench tells you whether your agent should reach a service through an MCP server or through the CLI it already knows: tokens, cost, success and every reasoning slip, run by run.

[![CI](https://github.com/mmornati/ifbench/actions/workflows/ci.yml/badge.svg)](https://github.com/mmornati/ifbench/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)

[**Live results**](https://mmornati.github.io/ifbench/bench/) · [**Website**](https://mmornati.github.io/ifbench/) · [**Docs**](docs/index.md) · [**Get started in 5 minutes**](docs/getting-started.md)

</div>

---

## Run it in 60 seconds

```bash
git clone https://github.com/mmornati/ifbench && cd ifbench && uv sync

# Offline: mock model, fake GitHub, fake MCP server. No key, no account.
IFBENCH_GITHUB_MCP_COMMAND="$PWD/.venv/bin/python $PWD/tests/fake_mcp_server.py" \
  uv run ifbench run --dry-run --summary
```

Then the real thing, on the subscription you already have:

```bash
export IFBENCH_GITHUB_TOKEN="$(gh auth token)"          # a sandbox account is best
uv run ifbench native --cli claude-code --arms all --tasks read
uv run ifbench report runs/*.jsonl --out site && open site/index.html
```

No Claude Code? Use `--cli codex`, `--cli antigravity`, or any API model with `ifbench run --model ...`.

## How it works

![How ifbench runs one task on every arm: seed the fixture, run the agent once per arm, check the state, record and publish](docs/diagrams/pipeline.svg)

Every arm gets the same prompt and model; only the interface changes. [The arms, step by step →](docs/arms.md#how-each-arm-reaches-the-service)

## What you get

| | |
| --- | --- |
| ⚖️ **A fair fight** | One interface per arm, the credential only in that arm's process, deterministic checks. No LLM decides who won. |
| 💳 **Subscription or API** | Claude Code, Codex and Antigravity headless, or any Inspect AI provider (Anthropic, OpenAI, Google, OpenRouter, Ollama). |
| 🔀 **Eight arms** | CLI, CLI with a skill, MCP full, scoped, behind tool search, and behind [leanproxy-mcp](https://github.com/mmornati/leanproxy-mcp) (router, raw, passthrough). |
| 🔍 **Reasoning quality** | Invented flags and tools, schema errors, unknown SQL identifiers, blind retries, drift back to the shell. |
| 📊 **A report worth sharing** | Charts, full statistics and every transcript side by side, published to GitHub Pages on push. |
| 🧩 **Extensible** | A new MCP vs CLI pair is one folder. Every arm, track and report works for it unchanged. |

## First results

Claude Code on a subscription, Claude Fable 5.2, one repetition per task: indicative, not significant. Per-task median tokens relative to `cli`, median API-equivalent cost per run.

### GitHub: `gh` vs github-mcp-server (20 read tasks, 120 runs)

| Arm | Passed | Tokens vs `cli` | Cost / run |
| --- | ---: | ---: | ---: |
| `cli` | 19/20 | 1.00x | $0.058 |
| `cli+skill` | 20/20 | 1.05x | $0.062 |
| `mcp-scoped` (16 tools) | 20/20 | 2.50x | $0.065 |
| `mcp-proxy` (leanproxy router) | 20/20 | 2.61x | $0.176 |
| `mcp-full` (about 50 tools) | 20/20 | 4.90x | $0.073 |
| `mcp-proxy-passthrough` | 20/20 | 4.91x | $0.068 |

The full MCP server sends almost five times the tokens of `gh`, but prompt caching keeps the bill only about 25% higher. The one `cli` failure is the harness, not the model: Claude Code's permission mode refused both of its `gh api` calls.

### Postgres: `psql` vs Postgres MCP Pro (26 tasks, 130 runs)

| Arm | Passed | Tokens vs `cli` | Cost / run | Failed tool calls |
| --- | ---: | ---: | ---: | ---: |
| `cli` | 26/26 | 1.00x | $0.099 | 5% |
| `cli+skill` | 26/26 | 1.07x | $0.109 | 16% |
| `mcp-full` | 26/26 | 1.12x | $0.114 | 0% |
| `mcp-proxy-passthrough` | 26/26 | 1.19x | $0.123 | 0% |
| `mcp-proxy` (router) | 26/26 | 2.37x | $0.267 | 0% |

With only nine small tools, MCP costs about the same as the CLI and makes cleaner calls.

**Across both pairs:** the CLI is the leanest, the gap grows with the size of the MCP tool list, and a routing proxy (search, then invoke) adds round trips that cost more than the schemas it saves ([why](docs/arms.md#why-the-router-costs-more-than-the-server-direct)). [Explore every run →](https://mmornati.github.io/ifbench/bench/)

## Pairs

| Pair | MCP server | CLI | Tasks |
| --- | --- | --- | --- |
| `github` | [github-mcp-server](https://github.com/github/github-mcp-server) (about 50 tools) | `gh` | 20 read, 10 write |
| `postgres` | [Postgres MCP Pro](https://github.com/crystaldba/postgres-mcp) (9 tools) | `psql` | 16 read, 10 write |
| `playwright` | [Playwright MCP](https://github.com/microsoft/playwright-mcp) (25 tools) | [`playwright-cli`](https://github.com/microsoft/playwright-cli) | 10 read, 5 write, no account needed |
| `homeassistant` | [ha-mcp](https://github.com/homeassistant-ai/ha-mcp) (77 tools) | [`hass-cli`](https://github.com/home-assistant-ecosystem/home-assistant-cli) | 10 read, 6 write, local demo instance |
| `garmin` | [Garmin MCP](https://github.com/Taxuspt/garmin_mcp) | [`gccli`](https://github.com/bpauli/gccli) | 10 read on your own account |

Next on the list: Kubernetes, Jira, Terraform. [Add your own →](docs/pairs.md#adding-a-pair)

## Documentation

| Guide | |
| --- | --- |
| [Getting started](docs/getting-started.md) | Install, offline run, first real run, reading results |
| [How it works](docs/how-it-works.md) | The pipeline and why the comparison is fair |
| [Arms](docs/arms.md) | What each interface gives the agent |
| [Pairs](docs/pairs.md) | Services covered, tasks, adding a pair |
| [Subscription track](docs/subscription.md) | Claude Code, Codex, Antigravity without API keys |
| [Models and cost](docs/models.md) | Providers, price table, cost caveats |
| [Reasoning quality](docs/quality.md) | Static checks, runtime errors, judge |
| [Reports and publishing](docs/reports.md) | Report, summary, GitHub Pages, run record |

## Contributing

New pairs, tasks and runs on other models are the most useful contributions. Run `uv run pytest` and `uv run ruff check` before opening a PR; every task needs a reference solution that passes its checks. Published runs go in [`results/`](results/README.md) with a note on how they were made.

## License

MIT
