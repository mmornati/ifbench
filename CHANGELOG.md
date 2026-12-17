# Changelog

## 0.1.0 (2026-12-17)

First release: two MCP vs CLI pairs, two tracks, published results and a website.

Pairs and tasks
- GitHub: github-mcp-server vs `gh`, 20 read and 10 write tasks on a seeded fixture repository
- Postgres: Postgres MCP Pro vs `psql`, 16 read and 10 write tasks on a seeded shop schema,
  one private database per evaluation, SQL-computed checks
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

Results and website
- First results: Postgres (130 runs) and GitHub (read and write tasks) on Claude Code with
  Claude Fable 5.2, in `results/`
- `ifbench site`: landing page with live headline numbers, docs rendered from `docs/`,
  benchmark page with findings, six charts and side-by-side transcripts
- Animated flow diagrams per arm (DynamicArchitectViewer), checked in CI
- README rewritten around a 60-second start, guides under `docs/`

CI
- Lint, tests on Python 3.11 to 3.13 with a Postgres service, full dry run of every arm,
  diagram freshness check, GitHub Pages deployment
