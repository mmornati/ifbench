# Changelog

## Unreleased

- Flow diagrams: animated SVGs per arm and for the pipeline (DynamicArchitectViewer, sources in `docs/diagrams/*.dav`, checked in CI), on the site and in the docs; a section explaining why the leanproxy router costs more than the server direct.
- Report: two more charts, context before the first call and tokens written to the prompt cache.
- Website: `ifbench site` builds the GitHub Pages site (landing page with live headline numbers, docs rendered from `docs/*.md`, benchmark page); the Pages workflow now runs on docs and report changes too.
- Report redesign: headline findings, bar charts per metric colored by interface family (CLI, MCP, MCP via proxy) with tooltips, full tables folded under the charts.
- README rewritten and split into guides under `docs/`.

- Postgres pair: Postgres MCP Pro vs psql, 16 read and 10 write tasks on a seeded shop
  schema, one private database per evaluation, SQL-computed checks
- Pairs are pluggable: credentials as templates in pair.yaml, `--pair` on run, native and
  tasks, client-side tool filtering for `mcp-scoped`, per-pair drift patterns
- Quality: SQL errors classified as `unknown_identifier` (counted as invented) and `sql_syntax`

## 0.1.0 (2026-12-16)

First release: the framework is complete, no benchmark results are published yet.

- GitHub pair: seeded fixture repository, 20 read and 10 write tasks, state-based checks
- API track on Inspect AI with seven arms: `cli`, `cli+skill`, `mcp-full`, `mcp-scoped`,
  `mcp+search`, `mcp-proxy` (leanproxy-mcp router), `mcp-proxy-raw`
- Subscription track: Claude Code, Codex CLI and Antigravity CLI run headless
- Run records (JSONL) with tokens, cache, cost, time, calls, thinking
- Reasoning quality: static checks against gh and MCP snapshots, error taxonomy,
  behaviour metrics, optional LLM judge
- Markdown summary with Wilson and bootstrap intervals, per-task matrix
- Self-contained HTML report with side-by-side transcripts, GitHub Pages workflow
- CI: lint, tests on Python 3.11 to 3.13, full dry run of every arm
