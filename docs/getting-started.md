# Getting started

From clone to your first comparison in a few minutes. You need [uv](https://docs.astral.sh/uv/) and Python 3.11+.

## 1. Install (30 seconds)

```bash
git clone https://github.com/mmornati/ifbench && cd ifbench
uv sync
```

## 2. See it work, no keys needed (1 minute)

A scripted mock model, an in-memory GitHub and a fake MCP server: the whole pipeline runs offline.

```bash
IFBENCH_GITHUB_MCP_COMMAND="$PWD/.venv/bin/python $PWD/tests/fake_mcp_server.py" \
  uv run ifbench run --dry-run --summary
uv run ifbench report runs/*.jsonl --out site && open site/index.html
```

## 3. Your first real run

Pick the pair you care about. Every pair takes a throwaway target: a sandbox GitHub account, a scratch Postgres server.

### Postgres: psql vs Postgres MCP Pro

```bash
docker run -d -p 5432:5432 -e POSTGRES_PASSWORD=postgres postgres:16
./scripts/install_postgres_mcp.sh
export IFBENCH_POSTGRES_URL=postgresql://postgres:postgres@localhost:5432/postgres
```

### Playwright: playwright-cli vs Playwright MCP (no account needed)

```bash
./scripts/install_playwright.sh      # both interfaces and their browsers
```

The pair serves its own test shop on localhost, so there is nothing else to set up.

### Home Assistant: hass-cli vs ha-mcp (no account needed)

```bash
./scripts/install_homeassistant.sh            # ha-mcp and hass-cli (uv tools)
eval "$(./scripts/start_homeassistant.sh)"     # a demo Home Assistant on :8123, exports the URL and token
```

The first start installs Home Assistant in `~/.cache/ifbench/homeassistant` (a few minutes). Never point `IFBENCH_HASS_URL` at your real home: write tasks change devices.

### Garmin: gccli vs Garmin MCP (your own account, read-only)

```bash
./scripts/install_garmin.sh     # gccli, python-garminconnect, the Garmin MCP server
uvx --python 3.12 --from git+https://github.com/Taxuspt/garmin_mcp@8358db9d56a519317652468096f88cf0877d0988 garmin-mcp-auth   # once
gccli auth login you@example.com                                                      # once
```

### GitHub: gh vs github-mcp-server

```bash
export IFBENCH_GITHUB_TOKEN="$(gh auth token)"   # or a sandbox account's token
```

Write tasks create and delete private repositories named `ifbench-*`, so the token needs the `repo` and `delete_repo` scopes (`gh auth refresh -s delete_repo`). With a personal login, prefer a sandbox account or run read tasks only (`--tasks read`).

Each write task seeds a fresh repository (about 27 writes). GitHub's secondary rate limits allow roughly 500 content-creating requests an hour, so ifbench spaces writes by `IFBENCH_GITHUB_WRITE_INTERVAL` seconds (default 1) and waits out a secondary limit instead of failing. A full write suite on six arms takes a few hours; for a quicker pass, run fewer arms or tasks.

### Then pick how you pay

**With a subscription** (Claude Code, Codex or Antigravity signed in, no API key):

```bash
uv run ifbench native --cli claude-code --pair postgres --arms all
```

**With an API key** (any [Inspect AI provider](models.md)):

```bash
export ANTHROPIC_API_KEY=...
uv sync --extra anthropic
uv run ifbench run --pair postgres --model anthropic/claude-sonnet-5-5 --reps 3
```

## 4. Read the results

```bash
uv run ifbench quality runs/*.jsonl --out runs/quality.jsonl   # reasoning-error analysis
uv run ifbench summary runs/quality.jsonl                      # Markdown tables
uv run ifbench report  runs/quality.jsonl --out site           # the interactive page
```

The report is one self-contained HTML file: charts, tables and every transcript side by side. Commit the JSONL to `results/` and GitHub Pages rebuilds the public page ([Reports](reports.md)).

## Commands at a glance

| Command | What it does |
| --- | --- |
| `ifbench run` | Run a pair's suite across arms through the API (Inspect AI) |
| `ifbench native --cli claude-code\|codex\|antigravity` | Same suite through a vendor CLI, on your subscription |
| `ifbench quality` | Reasoning-quality analysis, optional LLM judge |
| `ifbench summary` | Markdown summary, one table per pair and model |
| `ifbench report` | Interactive HTML report |
| `ifbench export` | Convert Inspect logs to run records |
| `ifbench tasks --pair NAME` | List a pair's tasks |

Useful flags: `--arms cli,mcp-full`, `--tasks read` or `--tasks pg-r01,pg-w03`, `--reps 5`, `--reuse-fixture owner/name`, `--keep-repos`.
