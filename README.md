# ifbench

Benchmark how LLM agents perform when they reach a service through an **MCP server** versus the **equivalent CLI**: tokens, cost, latency, success rate and reasoning errors, on the same prompt suite.

Existing comparisons each cover one service, a handful of tasks and one setup, and they disagree. ifbench varies the setup on purpose (arm × model × harness) and makes it easy to add new MCP/CLI pairs.

> Status: v0.1 framework with two pairs (GitHub, Postgres). No benchmark results are published yet.

## Pairs

| Pair | MCP server | CLI | Tasks | Fixture |
| --- | --- | --- | --- | --- |
| `github` | [github-mcp-server](https://github.com/github/github-mcp-server) | `gh` | 20 read, 10 write | a seeded repository in a sandbox account |
| `postgres` | [Postgres MCP Pro](https://github.com/crystaldba/postgres-mcp) (9 tools) | `psql` | 16 read, 10 write | a seeded shop schema in a private database |

The two pairs pull in opposite directions: github-mcp-server exposes about 50 tools with large schemas, Postgres MCP Pro only nine small ones, so tool-definition overhead matters far less for Postgres and the comparison shifts to how well each interface helps the model discover the schema and write correct SQL. Several Postgres tasks only work if the agent reads the documentation stored in the database (table comments).

## How it works

```
task suite (YAML)  ──►  fixture repo seeded in a sandbox account
        │
        ▼
 for each arm ──► the same agent loop (Inspect AI ReAct) with ONE interface:
        │           (see the arms table below)
        ▼
 deterministic checks read the repository state back through the API
        ▼
 one JSONL record per run: success, tokens, turns, tool calls, errors, timings
```

Only the arm's own process gets the service credential, so an agent cannot quietly switch interfaces.

## Arms

| Arm | What the agent gets |
| --- | --- |
| `cli` | One `shell` tool (allowlisted: the pair's CLI, `jq`, coreutils) |
| `cli+skill` | Same, plus a short SKILL.md of CLI recipes in the system prompt |
| `mcp-full` | The pair's MCP server as a user would enable it (github: `default,labels` toolsets, about 50 tools; postgres: all 9 tools) |
| `mcp-scoped` | Only the tools the suite needs (github: 16, server-side; postgres: 4, filtered on the client) |
| `mcp+search` | The `mcp-full` tools deferred behind `search_tools` + `call_tool` (BM25), the same for every model |
| `mcp-proxy` | The `mcp-full` server behind [leanproxy-mcp](https://github.com/mmornati/leanproxy-mcp) in router mode, response governor on |
| `mcp-proxy-raw` | Same proxy with the response governor off, to separate schema savings from result trimming |

The proxy arms work for every pair: ifbench writes a leanproxy config with the pair's MCP server as the only upstream (for Postgres, `postgres-mcp` with the run's database URL, passed through an environment variable rather than the file), so nothing has to be added to your own leanproxy setup.

`mcp+search` is a provider-neutral version of tool search, so the comparison does not depend on which vendor's tool search a model supports. leanproxy-mcp runs with a private temporary HOME, so your own proxy state never leaks into a run; point `IFBENCH_LEANPROXY_COMMAND` at the binary if it is not on `PATH`.

## Models

Any [Inspect AI provider](https://inspect.aisi.org.uk/providers.html) works. Set the provider's key and pass its model id:

| Provider | Key | Example `--model` |
| --- | --- | --- |
| Anthropic | `ANTHROPIC_API_KEY` | `anthropic/claude-sonnet-5-5` |
| OpenAI | `OPENAI_API_KEY` | `openai/gpt-6.1-terra` |
| Google (Gemini API) | `GOOGLE_API_KEY` | `google/gemini-3.5-flash` |
| OpenRouter (incl. open-weight models) | `OPENROUTER_API_KEY` | `openrouter/<vendor>/<model>` |
| Local (Ollama, vLLM) | – | `ollama/qwen3.6:27b` |

Install the provider SDK you need: `uv sync --extra anthropic` (or `openai`, `google`).

Cost comes from `src/ifbench/prices.yaml`, a dated price table with a source per model; when a provider reports its own cost (OpenRouter), that value is used instead. Models missing from the table get no cost. Override the table with `IFBENCH_PRICES=path.yaml`.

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

Postgres pair:

```bash
./scripts/install_postgres_mcp.sh    # Postgres MCP Pro, with the version pins it needs
export IFBENCH_POSTGRES_URL=postgresql://postgres:postgres@localhost:5432/postgres  # THROWAWAY server
uv run ifbench run --pair postgres --model anthropic/claude-sonnet-5-5 --reps 5
```

Each Postgres evaluation creates its own database (read schema `shop`, a pristine reference copy for the checks, one fresh schema per write task) and drops it at exit, so use a server you do not care about with a role allowed to create databases. `docker run -d -p 5432:5432 -e POSTGRES_PASSWORD=postgres postgres:16` is enough.

Use a dedicated GitHub account or organization for `IFBENCH_GITHUB_TOKEN`: read tasks share one seeded repository, and every write task creates and deletes its own private repository. `--reuse-fixture owner/name` reuses an already seeded read repository; `--keep-repos` keeps write repositories for inspection.

Commands:

| Command | What it does |
| --- | --- |
| `ifbench run` | Run a pair's suite across arms; writes Inspect logs to `logs/` and run records to `runs/*.jsonl` |
| `ifbench native --cli claude-code\|codex\|antigravity` | Same suite through a vendor CLI on your subscription (see below) |
| `ifbench summary runs/*.jsonl [--out results.md]` | Markdown summary: one table per model, one row per arm |
| `ifbench quality runs/*.jsonl --out q.jsonl [--judge MODEL]` | Reasoning-quality analysis written into the records |
| `ifbench report runs/*.jsonl --out site/` | Self-contained HTML report with side-by-side transcripts |
| `ifbench export LOGS... --out runs.jsonl` | Convert existing Inspect logs to run records |
| `ifbench tasks` | List the tasks |

Inspect's log viewer works on the same logs: `uv run inspect view --log-dir logs`.

## Subscription track

`ifbench native` drives the vendor CLIs headless, so you can run the benchmark on a
Claude, ChatGPT or Google subscription instead of API keys. Sign in to the CLI first
(`claude`, `codex login`, `agy`), then:

```bash
export IFBENCH_GITHUB_TOKEN=...           # sandbox account token
ifbench native --cli claude-code --arms cli,mcp-full,mcp-proxy --tasks read --reps 3
ifbench native --cli codex --arms all --model gpt-6.1-terra
ifbench native --cli antigravity --arms cli,mcp-scoped
ifbench summary runs/native-*.jsonl
```

| Arm | What the CLI gets |
|---|---|
| `cli` / `cli+skill` | shell restricted to `gh`, token only in the shell env, empty `GH_CONFIG_DIR` |
| `mcp-full` / `mcp-scoped` | built-in tools off, only the GitHub MCP server |
| `mcp-proxy` / `mcp-proxy-passthrough` | GitHub MCP behind leanproxy-mcp (router or passthrough) |

Caveats, read before publishing numbers:

- Cost is the API-equivalent price of the reported tokens, not what the subscription bills.
- Each CLI adds its own system prompt and tools, so compare arms within one CLI,
  never Claude Code against Codex.
- Antigravity does not return thinking text; token counts only.
- Vendor terms on scripted use of subscriptions change; check them before running in CI.
  Do not put a ChatGPT or Claude sign-in in a public CI runner.
- The harnesses are tested against recorded-format fake streams (`tests/fake_cli.py`);
  if a CLI changes its JSON events, open an issue with a sample.

## Reasoning quality

Every summary includes a reasoning-quality table, and `ifbench quality` writes it into
the records:

```bash
ifbench quality runs/*.jsonl --out runs/quality.jsonl                      # static checks
ifbench quality runs/*.jsonl --out runs/quality.jsonl --judge openai/gpt-6-luna   # + judge on failed runs
```

- **Static checks** replay each recorded call against a snapshot of the real interface:
  `gh` subcommands, flags and `--json` fields (`quality/data/gh_spec.json`, from
  `scripts/gen_gh_spec.py`) and the MCP server's tool names and input schemas
  (`pairs/github/mcp_tools.json`, from `scripts/snapshot_mcp_tools.py`). Categories:
  `invented_command`, `invented_flag`, `invented_json_field`, `invented_tool`,
  `unknown_param`, `missing_param`, `schema_error`. *Silent* errors are the ones the
  interface accepted anyway (an MCP server ignoring an unknown parameter, for example).
- **Runtime errors** that no static check explains are sorted into `usage`, `auth`,
  `not_found`, `validation`, `rate_limit`, `timeout`, `other`.
- **Behaviour**: retries after a failure, repeated identical calls, runs that recovered
  from a failure, and drift (an MCP arm reaching GitHub through the shell).
- **Thinking**: reasoning text is kept in the record when the model or CLI returns it
  (clipped; full text stays in the logs). Antigravity returns token counts only.
- **Judge** (optional): an LLM labels failed runs with a fixed set (`wrong_tool`,
  `invented_capability`, `bad_arguments`, `misread_output`, `incomplete`,
  `over_exploration`, `ignored_error`, `wrong_target`). It never sees the arm name.
  Pick a judge from a different vendor than the model under test.

Regenerate the snapshots when you bump `gh` or the MCP server, and commit them with the run.

## HTML report

`ifbench report` writes one self-contained `index.html`: the summary and reasoning-quality
tables per pair, model and track, and a transcript explorer that puts every arm's run of
a task side by side (tool calls, failed calls in red, static-error badges, thinking,
answer and check results). It opens from disk and works on GitHub Pages.

The `report` workflow publishes it: commit run records to `results/*.jsonl` and it
rebuilds the page. Until then it can be run by hand and shows a clearly labelled demo.
Enable it once in Settings > Pages > Source: GitHub Actions.

## Summary report

`ifbench summary` prints one table per (pair, model): success rate with a Wilson 95% interval, median input tokens with a bootstrap interval, the first request's input tokens (the arm's fixed context cost), output tokens, median cost and cost per successful run, turns, tool calls, the share of tool calls that failed, wall time, and the per-task median token ratio against the `cli` arm. A per-task pass matrix sits under each table.

## Run record

Every sample run becomes one JSON line (`src/ifbench/record.py`): pair, arm, interface, model, task, success and per-check results, input/output/cached/reasoning tokens, the input tokens of the first request (the fixed context cost of the arm), turns, tool calls, failed tool calls, tool result size, total/model/tool time, time to first tool call, and every tool call with its arguments.

## Adding a pair

A pair is a directory under `src/ifbench/pairs/<name>/`:

- `pair.yaml`: how to start the MCP server and which CLI program the shell allows; credentials are templates (`{token}`, `{url}`, ...) filled from the pair's environment, and only the arm's own process gets them
- `tasks/read.yaml`, `tasks/write.yaml`: prompts with `{...}` placeholders and deterministic checks
- `skill.md`: CLI recipes for the `cli+skill` arm
- `mcp_tools.json`: tool snapshot for the quality checks (`scripts/snapshot_mcp_tools.py`)
- `__init__.py`: a `PairEnv` (fixture per task, checks, cleanup) and `PAIR`; add the name to `PAIR_NAMES`

The Postgres pair is the smaller example to copy.

## Adding tasks

Tasks live in `src/ifbench/pairs/github/tasks/{read,write}.yaml`. Prompts never name a tool or command. Each task lists deterministic checks (`src/ifbench/pairs/github/checks.py`), and `tests/test_tasks.py` requires a reference solution that passes them, so a broken task fails CI.

## Roadmap

- **M0** (done): skeleton, GitHub pair, 4 arms, 10 tasks, CI with a mock dry run
- **M1** (done): tool-search and leanproxy-mcp arms, 30 tasks, cost table, Markdown summary
- **M2** (done): subscription track: Claude Code, Codex CLI and Antigravity CLI headless runners
- **M3** (done): reasoning-quality scoring: invented flags/tools, schema errors, retries, judge labels
- **M4** (done): HTML report with side-by-side transcripts, v0.1
- **Postgres pair** (this): Postgres MCP Pro vs psql, pair-generic framework
- **Next**: first real runs, more MCP vs CLI pairs (Playwright, Kubernetes, Jira)

## License

MIT
