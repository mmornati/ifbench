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

## Latest results

Claude Code on a subscription, Claude Opus 5.5 (its default model on 2026-12-17), leanproxy-mcp 1.4, one repetition per task: indicative, not significant. Per-task median tokens relative to `cli`, median API-equivalent cost per run. [Run notes and versions](results/README.md).

### GitHub: `gh` vs github-mcp-server (20 read tasks, 120 runs)

| Arm | Passed | Tokens vs `cli` | Cost / run |
| --- | ---: | ---: | ---: |
| `cli` | 19/20 | 1.00x | $0.023 |
| `cli+skill` | 20/20 | 1.06x | $0.025 |
| `mcp-proxy` (leanproxy router) | 20/20 | 1.48x | $0.031 |
| `mcp-scoped` (16 tools) | 20/20 | 2.74x | $0.028 |
| `mcp-full` (about 50 tools) | 20/20 | 5.51x | $0.034 |
| `mcp-proxy-passthrough` | 20/20 | 5.53x | $0.033 |

The full MCP server sends five and a half times the tokens of `gh`, but prompt caching keeps the bill about 50% higher. The router sends under a third of `mcp-full`'s tokens for a slightly lower bill. The one `cli` failure is the harness, not the model: Claude Code's permission mode refused its `gh api` call.

### Postgres: `psql` vs Postgres MCP Pro (26 tasks, 130 runs)

| Arm | Passed | Tokens vs `cli` | Cost / run | Failed tool calls |
| --- | ---: | ---: | ---: | ---: |
| `cli` | 26/26 | 1.00x | $0.044 | 5% |
| `cli+skill` | 26/26 | 1.08x | $0.047 | 12% |
| `mcp-proxy` (router) | 26/26 | 1.27x | $0.055 | 0% |
| `mcp-full` | 26/26 | 1.48x | $0.049 | 0% |
| `mcp-proxy-passthrough` | 26/26 | 1.56x | $0.049 | 0% |

With only nine small tools, MCP costs about the same as the CLI and makes cleaner calls.

### Playwright: `playwright-cli` vs Playwright MCP (15 tasks, 75 runs)

| Arm | Passed | Tokens vs `cli` | Cost / run | Failed tool calls |
| --- | ---: | ---: | ---: | ---: |
| `cli` | 15/15 | 1.00x | $0.070 | 4% |
| `cli+skill` | 15/15 | 0.98x | $0.067 | 5% |
| `mcp-proxy` (router) | 15/15 | 1.69x | $0.107 | 1% |
| `mcp-proxy-passthrough` | 15/15 | 2.11x | $0.084 | 1% |
| `mcp-full` (25 tools) | 15/15 | 2.22x | $0.080 | 2% |

Page snapshots dominate every arm. Through the router a task takes more turns (12 against 8), so it costs the most.

### Home Assistant: `hass-cli` vs ha-mcp (16 tasks, 96 runs)

| Arm | Passed | Tokens vs `cli` | Cost / run | Failed tool calls |
| --- | ---: | ---: | ---: | ---: |
| `cli` | 13/16 | 1.00x | $0.033 | 11% |
| `cli+skill` | 14/16 | 1.05x | $0.032 | 5% |
| `mcp-proxy` (router) | 14/16 | 1.10x | $0.041 | 2% |
| `mcp-scoped` | 14/16 | 4.50x | $0.056 | 0% |
| `mcp-full` (77 tools) | 14/16 | 25.76x | $0.103 | 0% |
| `mcp-proxy-passthrough` | 14/16 | 25.87x | $0.103 | 0% |

ha-mcp's tool list is huge: `mcp-full` sends 26 times the tokens of `hass-cli` and costs three times as much. The router brings it back to CLI level. Two read tasks fail in every arm because their check is too strict ([details](results/README.md#home-assistant-hass-cli-vs-ha-mcp)).

### Garmin: `gccli` vs Garmin MCP (10 read tasks, 60 runs)

| Arm | Passed | Tokens vs `cli` | Cost / run | Failed tool calls |
| --- | ---: | ---: | ---: | ---: |
| `cli` | 10/10 | 1.00x | $0.061 | 9% |
| `cli+skill` | 10/10 | 0.45x | $0.045 | 33% |
| `mcp-proxy` (router) | 10/10 | 0.56x | $0.038 | 0% |
| `mcp-scoped` | 10/10 | 2.18x | $0.054 | 0% |
| `mcp-full` | 10/10 | 4.35x | $0.060 | 0% |
| `mcp-proxy-passthrough` | 9/10 | 4.46x | $0.057 | 0% |

Run on the owner's own account, so the published records are numbers only, without answers or transcripts. The router is the cheapest arm here. Its passthrough failure is a proxy start-up race ([details](results/README.md#garmin-gccli-vs-garmin-mcp-redacted)).

**Across the pairs:** the CLI is usually the leanest, and the gap grows with the size of the MCP tool list. Since leanproxy-mcp 1.4 returns compact search results, the router no longer costs a premium on a large tool list: on GitHub it matches `mcp-full`'s bill with a third of the tokens, on Home Assistant it cuts the bill by 60%, and on Garmin it is the cheapest arm. With a small tool list (Postgres) or long browsing sessions (Playwright), its extra search turn still costs 10–35% more than the server direct ([why](docs/arms.md#when-the-router-pays-off)). [Explore every run →](https://mmornati.github.io/ifbench/bench/)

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
