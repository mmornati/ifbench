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
from .security import is_security, security_section
from .summary import (
    BASELINE,
    _fmt,
    _fmt_ci,
    _median,
    _tokens,
    arm_stats,
    paired_ratio,
    quality_stats,
)

Record = dict[str, Any]

# Fields the explorer needs; the rest of a record stays in the JSONL.
KEEP = (
    "pair", "model", "track", "harness", "arm", "task_id", "kind", "epoch", "success",
    "checks", "answer", "input_tokens", "cache_read_tokens", "output_tokens",
    "reasoning_tokens", "turns", "tool_calls", "tool_errors", "cost_usd", "total_time",
    "error", "limit", "calls", "drift_calls", "thinking", "quality", "redacted", "security",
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
    return (
        f'<div class="table-scroll"><table><thead><tr>{th}</tr></thead>'
        f"<tbody>{''.join(rows)}</tbody></table></div>"
    )


FAMILY_LABEL = {"cli": "CLI", "mcp": "MCP direct", "proxy": "MCP via leanproxy"}
GITHUB_URL = "https://github.com/mmornati/ifbench"


def family(arm: str) -> str:
    """Interface family of an arm, the identity the charts color by."""
    if arm.startswith("cli"):
        return "cli"
    return "proxy" if "proxy" in arm else "mcp"


def _arm_order(arms: Any, baseline: str) -> list[str]:
    return sorted(arms, key=lambda a: (a != baseline, family(a) != "cli", family(a), a))


def group_insights(arms: dict[str, list[Record]], baseline: str = BASELINE) -> dict[str, Any]:
    """Per-arm headline numbers for one (pair, model, track) group."""
    base = arms.get(baseline, [])
    rows = []
    for arm in _arm_order(arms, baseline):
        s = arm_stats(arms[arm])
        rows.append({
            "arm": arm,
            "family": family(arm),
            "n": s["n"],
            "success": s["success"],
            "ratio": paired_ratio(arms[arm], base, _tokens) if base else math.nan,
            "tokens": _median_total(arms[arm]),
            "cost": s["cost"][0],
            "failed": s["tool_error_rate"],
            "calls": s["tool_calls"],
            "time": s["time"],
            "first": s["first"],
            "cache_write": _median(r.get("cache_write_tokens") for r in arms[arm]),
        })  # fmt: skip
    return {"baseline": baseline, "arms": rows}


def _median_total(records: list[Record]) -> float:
    values = sorted(_tokens(r) for r in records)
    if not values:
        return math.nan
    mid = len(values) // 2
    return values[mid] if len(values) % 2 else (values[mid - 1] + values[mid]) / 2


def findings(ins: dict[str, Any]) -> list[tuple[str, str]]:
    """Up to four data-driven one-liners: (big number, explanation)."""
    rows, base = ins["arms"], ins["baseline"]
    out: list[tuple[str, str]] = []
    costed = [r for r in rows if not math.isnan(r["cost"])]
    if costed:
        cheap = min(costed, key=lambda r: r["cost"])
        cheapest = f"cheapest median run: <code>{_e(cheap['arm'])}</code>"
        out.append((f"${cheap['cost']:.3f}", cheapest))
    ratios = [r for r in rows if r["arm"] != base and not math.isnan(r["ratio"])]
    if ratios:
        worst = max(ratios, key=lambda r: r["ratio"])
        out.append(
            (
                f"{worst['ratio']:.2f}x",
                f"<code>{_e(worst['arm'])}</code> tokens vs <code>{_e(base)}</code>, "
                "the hungriest arm (per-task median)",
            )
        )
        best = min(ratios, key=lambda r: r["ratio"])
        if best is not worst:
            out.append(
                (
                    f"{best['ratio']:.2f}x",
                    f"<code>{_e(best['arm'])}</code> comes closest to "
                    f"<code>{_e(base)}</code> on tokens",
                )
            )
    if rows:
        lo = min(r["success"] for r in rows)
        hi = max(r["success"] for r in rows)
        text = "every arm passed every task" if lo == 1 else "success rate range across arms"
        out.append((f"{lo:.0%}" if lo == hi else f"{lo:.0%}–{hi:.0%}", text))
    return out[:4]


def _fmt_num(value: float, kind: str) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "–"
    if kind == "ratio":
        return f"{value:.2f}x"
    if kind == "usd":
        return f"${value:.3f}"
    if kind == "pct":
        return f"{value:.0%}"
    if kind == "s":
        return f"{value:.1f} s"
    return f"{value:,.0f}"


CHARTS = (
    ("ratio", "ratio", "Tokens vs baseline",
     "Per-task median of total tokens, relative to {base}. Lower is leaner."),
    ("cost", "usd", "Cost per run", "Median API-equivalent cost of one run. Lower is cheaper."),
    ("first", "n", "Context before the first call",
     "Input tokens of the first request: system prompt plus tool definitions."),
    ("cache_write", "n", "Tokens written to the prompt cache",
     "Median per run. New text such as large tool results lands here; on Anthropic models "
     "it costs 1.25x input, 50x a cache read."),
    ("success", "pct", "Success rate", "Share of runs whose deterministic checks passed."),
    ("failed", "pct", "Failed tool calls",
     "Share of tool calls that returned an error. Lower is cleaner."),
)  # fmt: skip


def _chart(
    rows: list[dict[str, Any]], key: str, kind: str, title: str, hint: str, base: str
) -> str:
    values = [r[key] for r in rows if not math.isnan(r[key])]
    top = max(values) if values else 0
    top = top or 1
    lines = []
    for r in rows:
        v = r[key]
        width = 0 if math.isnan(v) else max(v / top * 100, 0.6)
        tip = (
            f"{_fmt_num(v, kind)}|{r['arm']} · {FAMILY_LABEL[r['family']]}|"
            f"{r['n']} runs · {r['success']:.0%} success · {_fmt_num(r['tokens'], 'n')} tokens"
            f" · {_fmt_num(r['cost'], 'usd')}"
        )
        cls = "name base" if r["arm"] == base else "name"
        lines.append(
            f'<div class="{cls}">{_e(r["arm"])}</div><div class="track">'
            f'<div class="bar {r["family"]}" style="width:calc({width:.1f}% - 64px)" tabindex="0" '
            f'data-tip="{_e(tip)}" aria-label="{_e(r["arm"])}: {_e(_fmt_num(v, kind))}"></div>'
            f'<span class="val">{_e(_fmt_num(v, kind))}</span></div>'
        )
    return (
        f'<div class="card chart"><h3>{_e(title)}</h3>'
        f'<p class="hint">{_e(hint.format(base=base))}</p>'
        f'<div class="bars">{"".join(lines)}</div></div>'
    )


def _legend(rows: list[dict[str, Any]]) -> str:
    fams = [f for f in ("cli", "mcp", "proxy") if any(r["family"] == f for r in rows)]
    return (
        '<div class="legend">'
        + "".join(f'<span><i class="{f}"></i>{FAMILY_LABEL[f]}</span>' for f in fams)
        + "</div>"
    )


def _group_section(name: str, arms: dict[str, list[Record]], baseline: str, anchor: str) -> str:
    ins = group_insights(arms, baseline)
    fs = "".join(
        f'<div class="finding"><div class="big">{big}</div><p>{text}</p></div>'
        for big, text in findings(ins)
    )
    charts = "".join(
        _chart(ins["arms"], key, kind, title, hint, baseline) for key, kind, title, hint in CHARTS
    )
    n = sum(len(v) for v in arms.values())
    return (
        f'<section class="block" id="{_e(anchor)}"><div class="wrap">'
        f'<span class="pill">{n} runs</span>'
        f'<h2 class="title">{_e(name)}</h2>'
        f'<p class="section-sub">{len(arms)} arms, same tasks, same model. '
        "Hover a bar for details.</p>"
        f'<div class="findings">{fs}</div>{_legend(ins["arms"])}'
        f'<div class="grid2">{charts}</div>'
        f'<details class="more"><summary>Full statistics and reasoning quality</summary>'
        f"{_summary_tables(arms, baseline)}</details>"
        f"</div></section>"
    )


def _slug(name: str) -> str:
    return "".join(c if c.isalnum() else "-" for c in name.lower()).strip("-")


def render_html(
    records: list[Record],
    tasks: dict[str, dict[str, Any]] | None = None,
    baseline: str = BASELINE,
    title: str = "ifbench results",
    note: str | None = None,
    nav: str | None = None,
) -> str:
    """Render the report. `nav` is the site root (e.g. "../") when the page is part of
    the published site; without it the page links only to the repository."""
    analyze_records(records)
    groups: dict[str, dict[str, list[Record]]] = defaultdict(lambda: defaultdict(list))
    secure: dict[str, dict[str, list[Record]]] = defaultdict(lambda: defaultdict(list))
    for r in records:
        # security tasks get their own section: they would skew the cost comparison
        (secure if is_security(r) else groups)[_group(r)][r["arm"]].append(r)

    sections = [
        _group_section(name, arms, baseline, _slug(name)) for name, arms in sorted(groups.items())
    ] + [
        security_section(name, arms, "security-" + _slug(name))
        for name, arms in sorted(secure.items())
    ]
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

    ok = sum(1 for r in records if r.get("success") is True)
    pairs = sorted({r["pair"] for r in records})
    models = sorted({r["model"] for r in records})
    arms_all = {r["arm"] for r in records}
    tiles = [
        ("Runs", f"{len(records):,}", f"{len({r['task_id'] for r in records})} distinct tasks"),
        ("Pairs", str(len(pairs)), ", ".join(pairs) or "–"),
        ("Arms", str(len(arms_all)), "interfaces compared"),
        ("Success", f"{ok / len(records):.0%}" if records else "–", f"{ok} runs passed"),
        ("Models", str(len(models)), ", ".join(m.split("/")[-1] for m in models) or "–"),
    ]
    tiles_html = "".join(
        f'<div class="tile"><div class="label">{_e(a)}</div><div class="value">{_e(b)}</div>'
        f'<div class="sub">{_e(c)}</div></div>'
        for a, b, c in tiles
    )
    jump = " · ".join(
        [f'<a href="#{_e(_slug(n))}">{_e(n)}</a>' for n in sorted(groups)]
        + [f'<a href="#security-{_e(_slug(n))}">security: {_e(n)}</a>' for n in sorted(secure)]
    )
    if nav is not None:
        links = (
            f'<a href="{nav}">Home</a><a href="{nav}docs/">Docs</a>'
            f'<a class="on" href="{nav}bench/">Benchmark</a><a href="{GITHUB_URL}">GitHub</a>'
        )
        brand = f'<a class="brand" href="{nav}">if<span>bench</span></a>'
    else:
        links = f'<a href="{GITHUB_URL}">GitHub</a>'
        brand = '<span class="brand">if<span>bench</span></span>'
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(title)}</title><style>{css}</style></head>
<body>
<header class="topbar"><div class="wrap">{brand}<nav>{links}</nav></div></header>
<section class="hero"><div class="wrap">
<span class="eyebrow">Benchmark results</span>
<h1>MCP or CLI? <span class="grad">Measured, not guessed.</span></h1>
<p class="lede">The same agent, the same tasks, one interface at a time. Tokens, cost,
success and every reasoning slip, recorded run by run.</p>
<div class="tiles">{tiles_html}</div>
<p class="faint">{jump}</p>
</div></section>
<div class="wrap">{note_html}</div>
{"".join(sections) or '<div class="wrap"><p>No runs.</p></div>'}
<section class="block" id="transcripts"><div class="wrap">
<h2 class="title">Transcripts, side by side</h2>
<p class="section-sub">Pick a task to compare every arm's run. Red calls failed;
badges mark reasoning errors (hover for details).</p>
<div class="controls">
<label>Group <select id="group"></select></label>
<label>Task <select id="task"></select></label>
<label>Epoch <select id="epoch"></select></label>
</div>
<div id="prompt" class="prompt"></div>
<div id="runs" class="cols"></div>
</div></section>
<footer class="foot"><div class="wrap">{len(records)} runs · generated {generated} ·
ifbench {__version__} · medians with 95% bootstrap intervals, success with Wilson intervals,
token ratios are per-task medians against <code>{_e(baseline)}</code>. Cost is the
API-equivalent price of the reported tokens.</div></footer>
<div id="tip" role="status"></div>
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
    nav: str | None = None,
) -> Path:
    out = Path(out)
    if out.suffix != ".html":
        out = out / "index.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_html(records, tasks, baseline, title, note, nav), encoding="utf-8")
    return out
