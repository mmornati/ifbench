# Published runs

Commit run records here (`*.jsonl`, after `ifbench quality`) together with the
snapshots and versions they were made with. The `pages` workflow builds the
GitHub Pages report from every JSONL file directly in this folder; older runs
move to [`archive/`](archive/) and side experiments go in [`control/`](control/),
which the site does not read.

## 2026-12-17: re-run with leanproxy-mcp 1.4, subscription track

Every pair was run again after leanproxy-mcp 1.4 changed what its router returns
from a search: compact results (names and one-line descriptions) instead of full schemas.

Common to every pair:

- Machine: MacBook (Apple Silicon), macOS, run by hand with `ifbench native`, sequential.
- Harness: Claude Code 2.1.337 on a subscription, default model. **The default model is now
  Claude Opus 5.5** (`claude-opus-5-5`); the 2026-12-16 runs used Claude Fable 5.2. Opus 5.5
  costs half as much per token in `prices.yaml`, so compare costs across days only through
  the same-model control below.
- Proxy: leanproxy-mcp 1.4 (Homebrew), router arm with the response governor on (4,000 tokens).
- Reps 1: treat differences between arms as indicative, not significant.
- Cost: `cost_usd` is the API-equivalent price from `prices.yaml`; Claude Code's own
  estimate is in `reported_cost_usd`.

Harness fixes made for this run (in the same branch):

- leanproxy-mcp 1.4 refuses to start an upstream server whose `env` names an unset
  variable. ifbench referenced optional settings (the Playwright browser path) even when
  empty, so the first Playwright run had no upstream server in either proxy arm (0/30).
  Those 30 runs were discarded and the two proxy arms run again after the fix; the
  file holds the rerun. They ran with `PLAYWRIGHT_BROWSERS_PATH` set to Playwright's
  default folder, since the proxy runs with a private `HOME`.
- `--tasks read` now selects tasks by kind, as the docs say.
- Home Assistant 2026.12 moves the `http:` YAML into storage as an unconfirmed trial and
  restarts five minutes later, which a plain `hass` process does not survive. The start
  script now stores the config as confirmed. The first Home Assistant attempt found the
  server gone and made no runs.

### Postgres: `psql` vs Postgres MCP Pro

File: `2026-12-17-postgres-quality.jsonl` (130 runs: 26 tasks, 16 read and 10 write).

- Arms: `cli`, `cli+skill`, `mcp-full`, `mcp-proxy`, `mcp-proxy-passthrough`. `mcp-scoped` is
  left out: Postgres MCP Pro has no server-side tool selection.
- Versions: postgres-mcp 0.3.0, psql 19.0 (libpq), Postgres 16 in Docker, leanproxy-mcp 1.4.
- Wall time: 1299 s.
- Failures: none, 130/130 passed.

### GitHub: `gh` vs github-mcp-server (read tasks)

File: `2026-12-17-github-quality.jsonl` (120 runs: the 20 read tasks, all six arms).

- Versions: github-mcp-server 2.3.0, gh 2.103.3, leanproxy-mcp 1.4.
- Fixture: one private seeded repository (about 27 API writes), shared by every run and
  deleted afterwards. Write tasks were not run again, to stay clear of GitHub's secondary
  rate limit that stopped yesterday's write run.
- Wall time: 747 s.
- One failure: `gh-r07` in the `cli` arm, the same as on 2026-12-16. Claude Code's
  permission mode refused the `gh api graphql` call, so the model gave no number.

### Playwright: `playwright-cli` vs Playwright MCP

File: `2026-12-17-playwright-quality.jsonl` (75 runs: 10 read and 5 write tasks on a
local web shop).

- Arms: `cli`, `cli+skill`, `mcp-full`, `mcp-proxy`, `mcp-proxy-passthrough`.
- Versions: @playwright/mcp 0.0.87, playwright-cli 0.1.26, headless Chromium, leanproxy-mcp 1.4.
- Wall time: 858 s for the first run (45 runs kept) plus 512 s for the proxy arms rerun.
- Failures: none, 75/75 passed.

### Home Assistant: `hass-cli` vs ha-mcp

File: `2026-12-17-homeassistant-quality.jsonl` (96 runs: 10 read and 6 write tasks, all six arms).

- Versions: ha-mcp 9.5.0, hass-cli 1.0.1, Home Assistant 2026.12.2 with the demo
  integration (throwaway local instance), leanproxy-mcp 1.4.
- Wall time: 1,079 s.
- 13 failures:
  - `ha-r03` and `ha-r09`, in every arm (12 runs). The answers name the right locks and
    covers, then also mention the other ones by name ("the other two, Front Door and
    Openable Lock, are locked"); the check forbids those names anywhere in the answer.
    This is a check that is too strict, not a model error; the records are left as scored.
  - `ha-w01` in `cli`: asked to turn off the living-room lights, the model also turned
    off `switch.decorative_lights`.

### Garmin: run, not published

The Garmin pair ran too (60 runs on the owner's own account, garmin_mcp at
`8358db9`, gccli 3.4.0). Its records hold personal health and activity data (sleep,
heart rate, HRV, run names and places), so they stay out of this public folder until
the owner decides to publish them.

### Same-model control: leanproxy-mcp 1.3 vs 1.4 on Claude Fable 5.2

Files: `control/2026-12-17-postgres-fable-quality.jsonl` (52 runs) and
`control/2026-12-17-github-fable-quality.jsonl` (40 runs): the `mcp-full` and `mcp-proxy` arms
only, `--model claude-fable-5-2`, 967 s, so they can be set against the 2026-12-16 runs in
[`archive/`](archive/). All 92 passed.

| Pair, arm | 2026-12-16 (leanproxy 1.3) | 2026-12-17 (leanproxy 1.4) |
| --- | ---: | ---: |
| GitHub `mcp-full` | 47,274 tokens, $0.073 | 47,275 tokens, $0.073 |
| GitHub `mcp-proxy` | 25,521 tokens, $0.176 | 15,094 tokens, $0.072 |
| Postgres `mcp-full` | 21,860 tokens, $0.114 | 21,740 tokens, $0.111 |
| Postgres `mcp-proxy` | 57,786 tokens, $0.267 | 24,508 tokens, $0.128 |

Medians per run. `mcp-full` does not move, so the change is the proxy's own: on GitHub
the router now costs the same as the server direct with a third of the tokens, and on
Postgres its premium falls from 2.3x to 1.15x.

## 2026-12-16 (archived)

[`archive/2026-12-16-quality.jsonl`](archive/2026-12-16-quality.jsonl) (Postgres, 130 runs)
and [`archive/2026-12-16-github-quality.jsonl`](archive/2026-12-16-github-quality.jsonl)
(GitHub read tasks, 120 runs): Claude Code 2.1.337, Claude Fable 5.2, leanproxy-mcp 1.3.
Postgres task `pg-r02` was re-scored after a check fix (records carry a `rescored` field).
They are superseded by the 2026-12-17 runs and kept for the before/after comparison.
