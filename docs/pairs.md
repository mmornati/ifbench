# Pairs: MCP server vs CLI

A *pair* is one service reachable two ways: through its MCP server and through its CLI. Each pair brings its own fixture, tasks and deterministic checks.

| Pair | MCP server | CLI | Tasks | Fixture |
| --- | --- | --- | --- | --- |
| `github` | [github-mcp-server](https://github.com/github/github-mcp-server) v1.14 | `gh` | 20 read, 10 write | A seeded repository in a sandbox account; one private repository per write task |
| `postgres` | [Postgres MCP Pro](https://github.com/crystaldba/postgres-mcp) 0.3 (9 tools) | `psql` | 16 read, 10 write | A private database per evaluation with a seeded `shop` schema |
| `playwright` | [Playwright MCP](https://github.com/microsoft/playwright-mcp) 0.0.87 (25 tools) | [`playwright-cli`](https://github.com/microsoft/playwright-cli) 0.1.26 | 10 read, 5 write | Acme Supply, a small web shop served locally, one tenant per task |
| `homeassistant` | [ha-mcp](https://github.com/homeassistant-ai/ha-mcp) 9.5 (77 tools) | [`hass-cli`](https://github.com/home-assistant-ecosystem/home-assistant-cli) 1.0.1 | 10 read, 6 write | A throwaway Home Assistant with the `demo` integration; baseline restored around every task |
| `garmin` | [Garmin MCP](https://github.com/Taxuspt/garmin_mcp) (Taxuspt) | [`gccli`](https://github.com/bpauli/gccli) 3.4 | 10 read | Your own Garmin Connect account, read-only; dates frozen to yesterday |

The Playwright pair needs no account at all: ifbench serves the shop itself and drives a headless Chromium through both interfaces. Tasks cover pagination, filters, a lazy-loaded list, a hover tooltip, a login, a confirm dialog, a link that opens a new tab, a modal and multi-step forms. Install both interfaces with `./scripts/install_playwright.sh`.

The Home Assistant pair runs against a demo Home Assistant, never your real home: write tasks switch lights, locks, covers and thermostats. `./scripts/start_homeassistant.sh` installs and starts one locally and mints a token; ifbench adds six areas, then puts every demo device back in its baseline state before each task and after each write. ha-mcp exposes 77 tools (about 180k characters of schemas), the largest tool list of any pair. Its own tool-search mode (`ENABLE_TOOL_SEARCH=true`, a handful of discovery tools) is the `mcp-scoped` arm, selected on the server side, so it also runs in the subscription track. One write task hides a trap: the demo's Poorly Installed Door jams when locked, and the agent passes only if it notices and says so.

The Garmin pair runs on your own Garmin Connect account and only reads. Prompts name yesterday's date (a complete day, frozen when the run starts, or `IFBENCH_GARMIN_DATE`) and windows ending on it, and the expected values are read from Garmin's API at scoring time with python-garminconnect, so neither interface's output is the answer key. Each interface signs in on its own, once: `garmin-mcp-auth` for the MCP server, `gccli auth login` for the CLI. `mcp-scoped` uses the server's `GARMIN_TOOL_PROFILE=health,activities`. Already running the Garmin MCP behind leanproxy-mcp? Set `IFBENCH_GARMIN_MCP_COMMAND` to that command. A task whose data your account lacks (no HRV, no runs) fails with "no reference" in its check detail.

The first two pull in opposite directions. github-mcp-server exposes about 50 tools with large schemas, so tool-definition overhead dominates. Postgres MCP Pro has nine small tools, so the comparison shifts to how well each interface helps the model discover a schema and write correct SQL. Several Postgres tasks only work if the agent reads the documentation stored in the database (table comments).

## Tasks

Tasks live in `src/ifbench/pairs/<pair>/tasks/{read,write}.yaml`. Prompts never name a tool or a command. Each task lists deterministic checks that read the state back (an answer, a repository, a table), and the test suite requires a reference solution that passes them, so a broken task fails CI.

```bash
uv run ifbench tasks --pair postgres
```

## Adding a pair

A pair is one directory under `src/ifbench/pairs/<name>/`:

| File | Purpose |
| --- | --- |
| `pair.yaml` | How to start the MCP server, which CLI program the shell allows, env templates (`{token}`, `{url}`) filled from the pair's credentials |
| `tasks/read.yaml`, `tasks/write.yaml` | Prompts with `{...}` placeholders and their checks |
| `skill.md` | CLI recipes for the `cli+skill` arm |
| `mcp_tools.json` | Tool snapshot for the quality checks (`scripts/snapshot_mcp_tools.py`) |
| `__init__.py` | A `PairEnv` (credentials, fixture per task, checks, cleanup) and `PAIR`; add the name to `PAIR_NAMES` |

The Postgres pair is the smaller example to copy. Every arm, the subscription track, the proxy arms, the quality analysis and the report work for a new pair with no further code.

Candidates we would like next: Home Assistant, Garmin, Kubernetes (`kubectl`), Jira (`acli`), Terraform, Sentry. Contributions welcome.
