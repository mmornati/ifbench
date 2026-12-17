# How it works

![How ifbench runs one task on every arm: seed the fixture, run the agent once per arm, check the state, record and publish](diagrams/pipeline.svg)

```
 task suite (YAML)  ─►  fixture: a seeded repo, a private database, ...
         │
         ▼
 for each arm ─► the same agent loop with ONE interface
         │        API track: Inspect AI ReAct agent, any provider
         │        subscription track: Claude Code, Codex or Antigravity, headless
         ▼
 deterministic checks read the state back (answer, repo, table)
         ▼
 one JSONL record per run: success, tokens, cost, turns, calls, errors, timings
         ▼
 quality analysis ─► summary tables ─► interactive report ─► GitHub Pages
```

## Fair by construction

- **One interface per arm.** The credential only reaches the arm's own process. MCP arms have no shell to the service; CLI arms have no MCP server. Attempts to cross over are recorded as drift.
- **Same prompt, same model, same loop.** Prompts never name a tool or command.
- **Deterministic checks.** No LLM decides success. Every task ships a reference solution that must pass in CI.
- **Isolated fixtures.** Read tasks share one seeded fixture; every write task gets its own (a fresh repository, a fresh schema), cleaned up afterwards.
- **Honest statistics.** Success with Wilson intervals, medians with bootstrap intervals, token ratios as per-task medians against `cli`. Few repetitions are labelled indicative.

## Why existing comparisons disagree

Published MCP vs CLI comparisons each cover one service, a handful of tasks and one setup, and their conclusions conflict. ifbench varies the setup on purpose (arm × model × harness × pair), records everything, and makes adding a pair a single directory, so results can be reproduced and extended rather than argued about.

## Diagrams

The flow diagrams in these docs are animated SVGs made with [DynamicArchitectViewer](https://github.com/Osg-Junue/DynamicArchitectViewer): text sources in `docs/diagrams/*.dav`, exported with `./scripts/export_diagrams.sh`. CI fails when an exported SVG no longer matches its source.
