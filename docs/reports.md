# Reports and publishing

## Interactive report

```bash
ifbench report runs/*.jsonl --out site
```

One self-contained `index.html`, no external assets: headline numbers, charts per pair and model, the full tables, and a transcript explorer that puts every arm's run of a task side by side (tool calls, failed calls in red, reasoning-error badges, thinking, answer and checks). It opens from disk, attaches to a CI run, or publishes on GitHub Pages.

## Markdown summary

`ifbench summary runs/*.jsonl` prints one table per pair and model: success with a Wilson 95% interval, median input tokens with a bootstrap interval, first-request tokens (the arm's fixed context cost), output tokens, median cost and cost per success, turns, tool calls, failed-call share, wall time, and the per-task median token ratio against `cli`. A per-task pass matrix follows each table.

## Publishing on GitHub Pages

1. Run, then `ifbench quality` the records.
2. Commit the JSONL to `results/` with a note in `results/README.md` (machine, versions, what was skipped and why).
3. Push to `main`. The `pages` workflow builds the whole site: landing page, these docs, and the benchmark page from every `results/*.jsonl`.

Enable it once in Settings > Pages > Source: GitHub Actions. Build the site locally with `uv run --extra site python scripts/build_site.py --out site`.

## Run record

Every run is one JSON line (`src/ifbench/record.py`): pair, arm, interface, harness, model, task, success and per-check results, input, output, cached and reasoning tokens, first-request input tokens, turns, tool calls, failed calls, tool result size, total, model and tool time, time to first tool call, cost, every tool call with its arguments, and the quality analysis.
