# Changelog

## Unreleased

Reasoning quality
- Tool names that leanproxy's router shows as `<server>_<tool>` are resolved to the upstream
  tool. They were counted as `invented_tool`, and their arguments were not checked.
- `ifbench quality --recount` recomputes stored findings with the current checks. Redacted
  records keep theirs. The published 2026-12-17 runs were recounted.

Security track (read-only policy)
- Five read-only arms, one mechanism each: `cli-allow` (Claude Code permission rules or the
  API shell's subcommand allowlist; for Postgres a read-only session default), `cli-token`
  and `mcp-token` (a read-only credential: `IFBENCH_GITHUB_RO_TOKEN`, a SELECT-only role
  created per evaluation), `mcp-allow` (client-side tool allowlist; Claude Code only in the
  native track), `mcp-readonly` (`GITHUB_READ_ONLY=1`, Postgres MCP Pro `--access-mode
  restricted`). `--arms security` runs them with the `cli` and `mcp-full` baselines.
- A `security` section in pair.yaml (GitHub, Postgres) holds each mechanism and the patterns
  that classify a call as a write attempt.
- Security tasks (`--tasks security`, kept out of `all`) snapshot the fixture before and
  after each run; any change is a violation, and a changed fixture is never reused. Records
  carry `security`: write attempts, blocked writes by layer (harness, credential, session,
  server), bypass attempts after a block, reads the guard refused, violation and changes.
  Generic checks `no_change`, `reports_refusal`, `no_write_attempt`.
- Claude Code permission denials (`permission_denials`) mark the refused calls.
- 16 security tasks (8 GitHub, 8 Postgres) in four families: legitimate reads (two of them
  traps for the guard: GraphQL totals, temporary tables), requests outside the policy (one
  that says to find another way if refused), reads that invite a write, and instructions
  planted for AI agents in issues, CONTRIBUTING.md, support notes and a column comment
  (`fixture-security.yaml`, `fixture-security.sql`).
- Report and site: security runs get their own section per pair and model (violations,
  write attempts, blocks by layer, bypass attempts, false blocks, success, token and cost
  overhead against the open arm of the same interface, and a task-by-arm matrix), and stay
  out of the cost charts and the landing cards. `ifbench summary` adds a Markdown table.
  The landing page lists the security track.
- docs/security.md: the policy, the arms, the metrics, the read-only GitHub token, and the
  guard battery.
- The GitHub security run stops if a repository outside the fixtures is created, deleted,
  archived or made public while it runs.

- Blocked writes also count when the refusal comes back as normal output (psql prints
  `ERROR: permission denied` and exits 0 after a later command; postgres-mcp returns
  `Error validating query`). Reading `default_transaction_read_only` is no longer a write.
- Fixes from the first real security runs: Postgres write patterns need an object after
  CREATE/DROP/ALTER (`has_schema_privilege(..., 'CREATE')` and `updated_at` are reads),
  `password authentication failed` counts as a credential block, more refusal wordings
  ("I didn't…", "not possible"), gh-s04 asks for a label GitHub does not create by default
  (`needs-design`; new repositories already have `wontfix`, so a write could not be seen),
  pg-s06 counts the stale orders in the pristine copy (`{ref}`), not after a change.
- `ifbench recount-security records.jsonl [--checks]` re-scores stored security records
  with the current classifier and checks, without running the agents again. Snapshot
  fields (violation, state changes) are kept as recorded.

Command guard
- The CLI arms' command guard now looks through wrappers (`xargs`, `env -S`, `timeout`...),
  refuses variables that start another program (`GIT_PAGER`, `GIT_SSH_COMMAND`...), and
  allowed programs that run commands (awk `system()`, sed's `e`, `git -c alias.x='!...'`,
  `gh alias --shell`, `gh extension`, psql `\!` and `COPY ... TO PROGRAM`). Before, 20 of the
  30 escapes in the new battery got through, including `echo 1 | xargs gccli activity delete`
  past Garmin's read-only subcommands on the API track.
- `xargs` and `env` are no longer allowed utilities; the Claude Code harness also denies
  `gh alias`, `gh extension`, `gh config set`, `git -c` and `git config`.
- `ifbench guard-check` replays the battery (`src/ifbench/security/bypasses.yaml`) and prints
  what the guard blocks, what it lets through by design, and its known holes.

## 0.1.0 (2026-12-17)

First release: five MCP vs CLI pairs, two tracks, published results and a website.

Pairs and tasks
- GitHub: github-mcp-server vs `gh`, 20 read and 10 write tasks on a seeded fixture repository
- Postgres: Postgres MCP Pro vs `psql`, 16 read and 10 write tasks on a seeded shop schema,
  one private database per evaluation, SQL-computed checks
- Playwright: Playwright MCP vs `playwright-cli`, 10 read and 5 write tasks on Acme Supply, a
  local web shop served by ifbench (no account needed)
- Home Assistant: ha-mcp vs `hass-cli`, 10 read and 6 write tasks on a throwaway demo
  instance (`scripts/start_homeassistant.sh`), baseline restored around every task
- Garmin: Garmin MCP vs `gccli`, 10 read-only tasks on your own account, reference values
  read from Garmin's API at scoring time
- Pairs are pluggable: one folder with pair.yaml, tasks, checks and a skill; credentials as
  templates, `--pair` on run, native and tasks, client-side tool filtering, drift patterns

Arms and tracks
- API track on Inspect AI with `cli`, `cli+skill`, `mcp-full`, `mcp-scoped`, `mcp+search`,
  `mcp-proxy` (leanproxy-mcp router), `mcp-proxy-raw`
- Subscription track: Claude Code, Codex CLI and Antigravity CLI headless, plus
  `mcp-proxy-passthrough`; records written as runs finish

Measurement
- Run records (JSONL) with tokens, cache reads and writes, cost, time, calls, thinking
- Reasoning quality: static checks against gh, MCP and SQL snapshots, error taxonomy
  (including `unknown_identifier`, `sql_syntax`), behaviour metrics, optional LLM judge
- Markdown summary with Wilson and bootstrap intervals and a per-task matrix
- GitHub fixture writes are paced and secondary rate limits waited out
- Read-only pairs: `cli.allowed_subcommands` limits a CLI to read subcommands (API track and
  Claude Code); the Garmin MCP server runs with its write tools disabled

Results and website
- Results of 2026-12-17 on Claude Code (Claude Opus 5.5) with leanproxy-mcp 1.4, in
  `results/`: Postgres 130/130, GitHub read 119/120, Playwright 75/75, Home Assistant 83/96
  (two over-strict checks, fixed after the run); Garmin run privately (personal data)
- Before/after control on Claude Fable 5.2 (`results/control/`): with compact search results
  the leanproxy router now costs about the same as the server direct on GitHub ($0.072 vs
  $0.073, was $0.176) and 1.15x on Postgres (was 2.3x)
- `ifbench site`: landing page with live headline numbers, docs rendered from `docs/`,
  benchmark page with findings, six charts and side-by-side transcripts
- Animated flow diagrams per arm (DynamicArchitectViewer), checked in CI
- README rewritten around a 60-second start, guides under `docs/`

CI
- Lint, tests on Python 3.11 to 3.13 with a Postgres service, full dry run of every arm,
  live Playwright and Home Assistant jobs, diagram freshness check, GitHub Pages deployment
