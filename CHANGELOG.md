# Changelog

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
