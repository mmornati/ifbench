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

Postgres pair (`psql` vs Postgres MCP Pro), 26 tasks × 5 arms on Claude Code with Claude Fable 5.2, 130 runs, all passed. Median per task, relative to `cli`:

| Arm | Tokens vs `cli` | Median cost / run | Failed tool calls |
| --- | ---: | ---: | ---: |
| `cli` | 1.00x | $0.099 | 5% |
| `cli+skill` | 1.07x | $0.109 | 16% |
| `mcp-full` | 1.12x | $0.114 | 0% |
| `mcp-proxy-passthrough` | 1.19x | $0.123 | 0% |
| `mcp-proxy` (router) | 2.37x | $0.267 | 0% |

On a small, well-designed MCP server the CLI is a little cheaper, MCP makes cleaner calls, and a routing proxy costs more than it saves. One repetition per task: indicative, not significant. [Explore every run →](https://mmornati.github.io/ifbench/bench/)

## Pairs

| Pair | MCP server | CLI | Tasks |
| --- | --- | --- | --- |
| `github` | [github-mcp-server](https://github.com/github/github-mcp-server) (about 50 tools) | `gh` | 20 read, 10 write |
| `postgres` | [Postgres MCP Pro](https://github.com/crystaldba/postgres-mcp) (9 tools) | `psql` | 16 read, 10 write |

Next on the list: Playwright, Kubernetes, Jira, Terraform. [Add your own →](docs/pairs.md#adding-a-pair)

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
