# ifbench

Benchmark how LLM agents perform when they reach a service through an **MCP server** versus the **equivalent CLI**: tokens, cost, latency, success rate and reasoning errors, on the same prompt suite.

Existing comparisons each cover one service, a handful of tasks and one setup, and they disagree. ifbench varies the setup on purpose (arm × model × harness) and makes it easy to add new MCP/CLI pairs.

> Status: early development (milestone M0). No benchmark results are published yet.

## How it works

```
task suite (YAML)  ──►  fixture repo seeded in a sandbox account
        │
        ▼
 for each arm ──► the same agent loop (Inspect AI ReAct) with ONE interface:
        │           cli        : a shell tool with `gh` and an allowlist
        │           cli+skill  : same, plus a SKILL.md of recipes
        │           mcp-full   : github-mcp-server, default toolsets
        │           mcp-scoped : github-mcp-server, only the toolsets the suite needs
        ▼
 deterministic checks read the repository state back through the API
        ▼
 one JSONL record per run: success, tokens, turns, tool calls, errors, timings
```

Only the arm's own process gets the GitHub token, so an agent cannot quietly switch interfaces.

## Quick start

```bash
uv sync

# No keys needed: scripted mock model, in-memory GitHub, fake MCP server
IFBENCH_GITHUB_MCP_COMMAND="$PWD/.venv/bin/python $PWD/tests/fake_mcp_server.py" \
  uv run ifbench run --dry-run

# Real run
export IFBENCH_GITHUB_TOKEN=...      # token of a SANDBOX account: it creates and deletes repos
export ANTHROPIC_API_KEY=...         # or OPENAI_API_KEY, GOOGLE_API_KEY, OPENROUTER_API_KEY
uv run ifbench run --model anthropic/claude-sonnet-5-5 --reps 5
```

The MCP arms need [github-mcp-server](https://github.com/github/github-mcp-server) on your `PATH`, or set `IFBENCH_GITHUB_MCP_COMMAND` (for example to the Docker command in `src/ifbench/pairs/github/pair.yaml`).

Use a dedicated GitHub account or organization for `IFBENCH_GITHUB_TOKEN`: read tasks share one seeded repository, and every write task creates and deletes its own private repository. `--reuse-fixture owner/name` reuses an already seeded read repository; `--keep-repos` keeps write repositories for inspection.

Commands:

| Command | What it does |
| --- | --- |
| `ifbench run` | Run a pair's suite across arms; writes Inspect logs to `logs/` and run records to `runs/*.jsonl` |
| `ifbench export LOGS... --out runs.jsonl` | Convert existing Inspect logs to run records |
| `ifbench tasks` | List the tasks |

Inspect's log viewer works on the same logs: `uv run inspect view --log-dir logs`.

## Run record

Every sample run becomes one JSON line (`src/ifbench/record.py`): pair, arm, interface, model, task, success and per-check results, input/output/cached/reasoning tokens, the input tokens of the first request (the fixed context cost of the arm), turns, tool calls, failed tool calls, tool result size, total/model/tool time, time to first tool call, and every tool call with its arguments.

## Adding tasks

Tasks live in `src/ifbench/pairs/github/tasks/{read,write}.yaml`. Prompts never name a tool or command. Each task lists deterministic checks (`src/ifbench/pairs/github/checks.py`), and `tests/test_tasks.py` requires a reference solution that passes them, so a broken task fails CI.

## Roadmap

- **M0** (this): skeleton, GitHub pair, 4 arms, 10 tasks, CI with a mock dry run
- **M1**: tool-search and leanproxy-mcp arms, 30 tasks, cost table, Markdown summary
- **M2**: subscription track: Claude Code, Codex CLI and Antigravity CLI headless runners
- **M3**: reasoning-quality scoring: invented flags/tools, schema errors, retries, judge labels
- **M4**: HTML report with side-by-side transcripts, v0.1

## License

MIT
