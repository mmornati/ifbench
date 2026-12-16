# Published runs

Commit run records here (`*.jsonl`, after `ifbench quality`) together with the
snapshots and versions they were made with. The `report` workflow builds the
GitHub Pages report from every JSONL file in this folder.

## 2026-12-16: Postgres pair, subscription track

File: `2026-12-16-quality.jsonl` (130 runs, after `ifbench quality`).

- Machine: MacBook (Apple Silicon), macOS, run by hand with `ifbench native`.
- Pair: `postgres` (psql vs Postgres MCP Pro), 26 tasks (16 read, 10 write), reps 1.
- Harness: Claude Code 2.1.337 on a subscription, default model (`claude-fable-5-2`).
- Arms: `cli`, `cli+skill`, `mcp-full`, `mcp-proxy`, `mcp-proxy-passthrough`. `mcp-scoped` is left out:
  Postgres MCP Pro has no server-side tool selection, and native CLIs list every server tool.
- Versions: postgres-mcp 0.3.0 (`scripts/install_postgres_mcp.sh`), leanproxy-mcp 1.3, psql 19.0 (libpq),
  Postgres 16 in Docker.
- Wall time: 1490 s for the 130 runs, sequential.

Skipped, and why:

- Codex and Antigravity: neither CLI is installed on this machine.
- API track: the OpenAI key has no credits left; no Anthropic or Google key is set.
- GitHub pair: no sandbox `IFBENCH_GITHUB_TOKEN` is set, and a personal login is not used for it.

One rep per task: treat differences between arms as indicative, not significant.

Re-scored after the run: task `pg-r02` rejected any answer that mentioned "books", so
every arm failed it while naming the right category (toys) and only citing books as the
runner-up. The check now looks for the top category under the documented revenue rule;
the five recorded answers were re-scored with `scripts/rescore.py` (exact for read tasks)
and carry a `rescored` field. All 130 runs now pass.

Cost: `cost_usd` is the API-equivalent price from `prices.yaml` (Claude Fable 5.2 added
after the run, so the records were priced afterwards). Claude Code's own estimate is kept
in `reported_cost_usd`; it is about 1.5x higher, most likely because Claude Code writes
its prompt cache with the 1-hour TTL, billed above the 5-minute price used here.
