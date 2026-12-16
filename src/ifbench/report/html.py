"""Self-contained HTML report: summary tables plus side-by-side transcripts.

One file, no external assets, so it can be opened locally, attached to a CI run
or published on GitHub Pages. Tables are rendered in Python; the transcript
explorer is a small script over the records embedded as JSON.
"""

from __future__ import annotations

import html
import json
import math
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .. import __version__
from ..quality import analyze_records
from .summary import BASELINE, _fmt, _fmt_ci, _tokens, arm_stats, paired_ratio, quality_stats

Record = dict[str, Any]

# Fields the explorer needs; the rest of a record stays in the JSONL.
KEEP = (
    "pair", "model", "track", "harness", "arm", "task_id", "kind", "epoch", "success",
    "checks", "answer", "input_tokens", "cache_read_tokens", "output_tokens",
    "reasoning_tokens", "turns", "tool_calls", "tool_errors", "cost_usd", "total_time",
    "error", "limit", "calls", "drift_calls", "thinking", "quality",
)  # fmt: skip
MAX_ARG_CHARS = 2000
MAX_ERROR_CHARS = 1000

ASSETS = Path(__file__).parent / "assets"


def _group(r: Record) -> str:
    return f"{r['pair']} · {r['model']} · {r.get('track', 'api')}"


def _clip(record: Record) -> Record:
    out = {k: record.get(k) for k in KEEP}
    calls = []
    for call in record.get("calls") or []:
        call = dict(call)
        args = call.get("arguments")
        text = args if isinstance(args, str) else json.dumps(args, ensure_ascii=False)
        if text and len(text) > MAX_ARG_CHARS:
            call["arguments"] = text[:MAX_ARG_CHARS] + "..."
        if call.get("error"):
            call["error"] = call["error"][:MAX_ERROR_CHARS]
        calls.append(call)
    out["calls"] = calls
    out["group"] = _group(record)
    return out


def _e(value: Any) -> str:
    return html.escape(str(value))


def _summary_tables(arms: dict[str, list[Record]], baseline: str) -> str:
    rows = []
    base = arms.get(baseline, [])
    order = sorted(arms, key=lambda a: (a != baseline, a))
    for arm in order:
        s = arm_stats(arms[arm])
        lo, hi = s["success_ci"]
        ratio = paired_ratio(arms[arm], base, _tokens) if base else math.nan
        cells = [
            f"<code>{_e(arm)}</code>",
            s["n"],
            f"{s['success']:.0%} <span class='muted'>({lo:.0%}–{hi:.0%})</span>",
            _fmt_ci(s["input"]),
            _fmt(s["first"]),
            _fmt(s["output"]),
            _fmt_ci(s["cost"], 4),
            _fmt(s["cost_per_success"], 4),
            _fmt(s["turns"]),
            _fmt(s["tool_calls"]),
            f"{s['tool_error_rate']:.0%}",
            _fmt(s["time"], 1),
            f"{_fmt(ratio, 2)}x",
        ]
        rows.append("<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>")
    head = (
        "Arm", "Runs", "Success", "Input tokens", "First request", "Output", "Cost $",
        "$ / success", "Turns", "Tool calls", "Failed calls", "Time s", f"vs {baseline} tokens",
    )  # fmt: skip
    table = _table(head, rows)

    qrows = []
    for arm in order:
        q = quality_stats(arms[arm])
        runtime = ", ".join(f"{k} {v}" for k, v in sorted(q["runtime"].items())) or "0"
        rec, failed = q["recovered"]
        labels = ", ".join(f"{k} {v}" for k, v in q["labels"].most_common(3)) or "–"
        cells = [
            f"<code>{_e(arm)}</code>",
            f"{q['invented']} <span class='muted'>({_fmt(q['invented_rate'], 1)})</span>",
            f"{q['schema']} <span class='muted'>({_fmt(q['schema_rate'], 1)})</span>",
            q["silent"],
            _e(runtime),
            q["retries"],
            q["redundant"],
            f"{rec}/{failed}",
            q["drift"],
            _e(labels),
        ]
        qrows.append("<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>")
    qhead = (
        "Arm", "Invented (/100 calls)", "Schema (/100 calls)", "Silent", "Runtime errors",
        "Retries", "Repeated calls", "Recovered", "Drift", "Judge labels",
    )  # fmt: skip
    return table + "<h3>Reasoning quality</h3>" + _table(qhead, qrows)


def _table(head: tuple[str, ...], rows: list[str]) -> str:
    th = "".join(f"<th>{_e(h)}</th>" for h in head)
    return f"<table><thead><tr>{th}</tr></thead><tbody>{''.join(rows)}</tbody></table>"


def render_html(
    records: list[Record],
    tasks: dict[str, dict[str, Any]] | None = None,
    baseline: str = BASELINE,
    title: str = "ifbench results",
    note: str | None = None,
) -> str:
    analyze_records(records)
    groups: dict[str, dict[str, list[Record]]] = defaultdict(lambda: defaultdict(list))
    for r in records:
        groups[_group(r)][r["arm"]].append(r)

    sections = []
    for name, arms in sorted(groups.items()):
        sections.append(f"<h2>{_e(name)} track</h2>{_summary_tables(arms, baseline)}")

    data = {
        "baseline": baseline,
        "records": [_clip(r) for r in records],
        "tasks": {
            k: {"prompt": v.get("prompt", ""), "kind": v.get("kind", "")}
            for k, v in (tasks or {}).items()
        },
    }
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    generated = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    css = (ASSETS / "report.css").read_text()
    script = (ASSETS / "report.js").read_text()
    note_html = f'<p class="note">{_e(note)}</p>' if note else ""
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(title)}</title><style>{css}</style></head>
<body>
<h1>{_e(title)}</h1>
<p class="muted">{len(records)} runs · generated {generated} · ifbench {__version__} ·
medians with 95% bootstrap intervals, success with Wilson intervals, token ratios are
per-task medians against <code>{_e(baseline)}</code>.</p>
{note_html}
{"".join(sections) or "<p>No runs.</p>"}
<h2>Transcripts</h2>
<p class="muted">Pick a task to compare every arm's run side by side. Red calls failed;
badges mark static reasoning errors (hover for details).</p>
<div class="controls">
<label>Group <select id="group"></select></label>
<label>Task <select id="task"></select></label>
<label>Epoch <select id="epoch"></select></label>
</div>
<div id="prompt" class="prompt"></div>
<div id="runs" class="cols"></div>
<script type="application/json" id="data">{payload}</script>
<script>{script}</script>
</body></html>
"""


def write_report(
    records: list[Record],
    out: Path,
    tasks: dict[str, dict[str, Any]] | None = None,
    baseline: str = BASELINE,
    title: str = "ifbench results",
    note: str | None = None,
) -> Path:
    out = Path(out)
    if out.suffix != ".html":
        out = out / "index.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_html(records, tasks, baseline, title, note), encoding="utf-8")
    return out
