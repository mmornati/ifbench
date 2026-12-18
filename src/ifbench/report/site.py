"""The GitHub Pages site: a landing page, the docs rendered from docs/*.md, and the
benchmark report, all in one style.

    ifbench site results/*.jsonl --out site

Headline numbers on the landing page are computed from the same run records as the
report; with no records the landing page says so instead of showing numbers.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from markdown_it import MarkdownIt

from .. import __version__
from .html import (
    ASSETS,
    FAMILY_LABEL,
    GITHUB_URL,
    Record,
    _e,
    _group,
    _slug,
    findings,
    group_insights,
    write_report,
)
from .summary import BASELINE

DOC_ORDER = (
    ("index", "Overview"),
    ("getting-started", "Getting started"),
    ("how-it-works", "How it works"),
    ("arms", "Arms"),
    ("pairs", "Pairs"),
    ("subscription", "Subscription track"),
    ("models", "Models and cost"),
    ("security", "Security track"),
    ("quality", "Reasoning quality"),
    ("reports", "Reports and publishing"),
)

DESCRIPTION = (
    "Open-source benchmark of LLM agents using a service through an MCP server versus the "
    "equivalent CLI: tokens, cost, success and reasoning errors."
)


def _page(title: str, body: str, root: str, active: str) -> str:
    def link(href: str, label: str, key: str) -> str:
        cls = ' class="on"' if key == active else ""
        return f'<a{cls} href="{root}{href}">{label}</a>'

    nav = (
        link("", "Home", "home") + link("docs/", "Docs", "docs")
        + link("bench/", "Benchmark", "bench") + f'<a href="{GITHUB_URL}">GitHub</a>'
    )  # fmt: skip
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="description" content="{_e(DESCRIPTION)}">
<title>{_e(title)}</title><link rel="stylesheet" href="{root}assets/site.css"></head>
<body>
<header class="topbar"><div class="wrap"><a class="brand" href="{root}">if<span>bench</span></a>
<nav>{nav}</nav></div></header>
{body}
<footer class="foot"><div class="wrap">ifbench {__version__} · MIT licensed ·
<a href="{GITHUB_URL}">github.com/mmornati/ifbench</a></div></footer>
</body></html>
"""


# Landing ---------------------------------------------------------------------------

FEATURES = (
    ("⚖", "Fair by construction",
     "One interface per arm, the credential only in that arm's process, deterministic checks. "
     "No LLM decides who won."),
    ("💳", "Your subscription works",
     "Run on Claude Code, Codex or Antigravity headless. No API key needed, cost still "
     "reported at API prices."),
    ("⚡", "Five minutes to first run",
     "uv sync, one environment variable, one command. A full offline dry run needs no key at all."),
    ("🔍", "Reasoning, not just tokens",
     "Invented flags, wrong schemas, blind retries and drift back to the shell, counted per call."),
    ("🧩", "A pair is a folder",
     "Add a new MCP vs CLI pair with a YAML file, tasks and checks. Every arm and report "
     "works for it unchanged."),
    ("📊", "Results you can audit",
     "Every run is a JSON line and every transcript is on the page, side by side."),
    ("🔒", "How far can you hold it back?",
     "A security track enforces one read-only policy per arm (command or tool allowlist, "
     "server read-only mode, read-only token) and counts attempts, blocks, bypasses and "
     "real changes."),
)  # fmt: skip

STEPS = (
    (
        "Pick a pair",
        "GitHub, Postgres, Playwright, Home Assistant or Garmin: an MCP server "
        "and the CLI that does the same job.",
    ),
    ("Run the arms", "CLI, CLI with a skill, MCP direct, scoped, search, or behind leanproxy-mcp."),
    ("Check the state", "Deterministic checks read the answer, the repo or the table back."),
    ("Publish", "Commit the JSONL and the site rebuilds: charts, tables, transcripts."),
)

QUICKSTART = """<span class="c"># install</span>
<span class="p">$</span> git clone https://github.com/mmornati/ifbench && cd ifbench
<span class="p">$</span> uv sync

<span class="c"># point it at a throwaway target</span>
<span class="p">$</span> export IFBENCH_GITHUB_TOKEN="$(gh auth token)"

<span class="c"># run every arm on your Claude subscription</span>
<span class="p">$</span> uv run ifbench native --cli claude-code --arms all

<span class="c"># see who won</span>
<span class="p">$</span> uv run ifbench report runs/*.jsonl --out site"""


def _result_cards(records: list[Record], baseline: str) -> str:
    groups: dict[str, dict[str, list[Record]]] = defaultdict(lambda: defaultdict(list))
    for r in records:
        if r.get("kind") != "security":  # the security track has its own section
            groups[_group(r)][r["arm"]].append(r)
    cards = []
    for name, arms in sorted(groups.items()):
        ins = group_insights(arms, baseline)
        rows = [r for r in ins["arms"] if not math.isnan(r["ratio"])]
        top = max((r["ratio"] for r in rows), default=1) or 1
        bars = "".join(
            f'<div class="name{" base" if r["arm"] == baseline else ""}">{_e(r["arm"])}</div>'
            f'<div class="track"><div class="bar {r["family"]}" '
            f'style="width:calc({r["ratio"] / top * 100:.1f}% - 64px)"></div>'
            f'<span class="val">{r["ratio"]:.2f}x</span></div>'
            for r in rows
        )
        facts = "".join(
            f'<div class="finding"><div class="big">{big}</div><p>{text}</p></div>'
            for big, text in findings(ins)[:3]
        )
        n = sum(len(v) for v in arms.values())
        cards.append(
            f'<div class="card result-card"><div class="head"><h3>{_e(name)}</h3>'
            f'<span class="pill">{n} runs</span></div>'
            f'<div class="findings mini">{facts}</div>'
            f'<p class="hint faint">Tokens per task, relative to <code>{_e(baseline)}</code></p>'
            f'<div class="bars">{bars}</div>'
            f'<p><a href="bench/#{_e(_slug(name))}">Full results and transcripts →</a></p></div>'
        )
    return "".join(cards)


def landing(records: list[Record], baseline: str = BASELINE, demo: bool = False) -> str:
    if demo:
        records = []
    ok = sum(1 for r in records if r.get("success") is True)
    if records:
        tiles = (
            ("Runs published", f"{len(records):,}"),
            ("Pairs", str(len({r["pair"] for r in records}))),
            ("Arms compared", str(len({r["arm"] for r in records}))),
            ("Runs passed", f"{ok / len(records):.0%}"),
        )
        tiles_html = (
            '<div class="tiles">'
            + "".join(
                f'<div class="tile"><div class="label">{a}</div><div class="value">{b}</div></div>'
                for a, b in tiles
            )
            + "</div>"
        )
        results = (
            '<section class="block" id="results"><div class="wrap">'
            '<h2 class="title">Latest results</h2>'
            '<p class="section-sub">Computed from the published run records. '
            "Every number links to the runs behind it.</p>"
            '<div class="legend">'
            + "".join(f'<span><i class="{f}"></i>{v}</span>' for f, v in FAMILY_LABEL.items())
            + f'</div><div class="grid2">{_result_cards(records, baseline)}</div>'
            "</div></section>"
        )
    else:
        tiles_html = ""
        results = (
            '<section class="block"><div class="wrap"><p class="note">No benchmark results '
            "are published yet. The benchmark page shows a labelled demo.</p></div></section>"
        )
    features = "".join(
        f'<div class="card feature"><div class="ico">{i}</div><h3>{_e(t)}</h3><p>{_e(d)}</p></div>'
        for i, t, d in FEATURES
    )
    steps = "".join(
        f'<div class="card step"><h3>{_e(t)}</h3><p>{_e(d)}</p></div>' for t, d in STEPS
    )
    body = f"""
<section class="hero"><div class="wrap hero-grid"><div>
<span class="eyebrow">Open-source agent benchmark</span>
<h1>MCP or CLI?<br><span class="grad">Stop guessing. Measure.</span></h1>
<p class="lede">ifbench runs the same agent on the same tasks through an MCP server and through
the equivalent CLI, then tells you which one costs fewer tokens, fails less and reasons
straighter.</p>
<div class="cta"><a class="btn primary" href="bench/">See the results →</a>
<a class="btn" href="docs/getting-started.html">Run it in 5 minutes</a>
<a class="btn" href="{GITHUB_URL}">★ GitHub</a></div>
{tiles_html}
</div>
<div class="terminal"><div class="dots"><i></i><i></i><i></i></div><pre>{QUICKSTART}</pre></div>
</div></section>
{results}
<section class="block"><div class="wrap">
<h2 class="title">Built to settle the argument</h2>
<p class="section-sub">Published MCP vs CLI comparisons disagree because each tests one setup.
ifbench varies the setup on purpose and records everything.</p>
<div class="grid3">{features}</div></div></section>
<section class="block"><div class="wrap">
<h2 class="title">How a benchmark runs</h2>
<p class="section-sub">Same prompt, same model, one interface at a time.</p>
<figure class="diagram"><img src="docs/diagrams/pipeline.svg" loading="lazy"
alt="Animated flow: the task suite seeds a fixture, the agent runs once per arm, checks read
the state back, and each run becomes a JSON record that feeds the report."></figure>
<div class="steps">{steps}</div></div></section>
<section class="block"><div class="wrap">
<h2 class="title">Fewer tools is not always cheaper</h2>
<p class="section-sub">A routing proxy starts with a tiny context, then pays for it: the
model has to search for its tool, and the search answers with full schemas that are new
text on every run. Watch both leanproxy-mcp modes play out.</p>
<figure class="diagram"><img src="docs/diagrams/proxy.svg" loading="lazy"
alt="Animated flow comparing leanproxy-mcp passthrough, one direct call, with router mode:
search_tools, a large schema result, then invoke_tool."></figure>
<p><a href="docs/arms.html#how-each-arm-reaches-the-service">Every arm, step by step →</a></p>
</div></section>
<section class="block"><div class="wrap"><div class="band">
<h2>Bring your own MCP server</h2>
<p class="muted">Kubernetes, Jira, Terraform: a new pair is one folder.
Every arm, the subscription track and this site work for it unchanged.</p>
<div class="cta" style="justify-content:center"><a class="btn primary" href="docs/pairs.html">
Add a pair</a><a class="btn" href="docs/">Read the docs</a></div></div></div></section>
"""
    return _page("ifbench: MCP vs CLI benchmark for LLM agents", body, "", "home")


# Diagrams --------------------------------------------------------------------------

# The exported SVGs follow the viewer's light or dark preference. On the site they are
# shown on a dark page, so the copies are pinned to dark and use the site's surfaces.
_DARK = (
    ("color-scheme: light dark", "color-scheme: dark"),
    ("--dav-bg:light-dark(#f8f7f2,#191b1e)", "--dav-bg:#131722"),
    ("--dav-panel:light-dark(#f0efe8,#212429)", "--dav-panel:#1a1f2d"),
    ("--dav-node-bg:light-dark(#fffefa,#212429)", "--dav-node-bg:#1a1f2d"),
)


def copy_diagrams(docs_dir: Path, out: Path) -> list[Path]:
    src = Path(docs_dir) / "diagrams"
    written = []
    if not src.is_dir():
        return written
    dest = out / "docs" / "diagrams"
    dest.mkdir(parents=True, exist_ok=True)
    for svg in sorted(src.glob("*.svg")):
        text = svg.read_text(encoding="utf-8")
        for old, new in _DARK:
            text = text.replace(old, new)
        (dest / svg.name).write_text(text, encoding="utf-8")
        written.append(dest / svg.name)
    return written


# Docs ------------------------------------------------------------------------------

_MD = MarkdownIt("commonmark", {"html": False}).enable("table")
_LINK = re.compile(r'href="(?!https?:|#)([^"#]+)\.md(#[^"]*)?"')


_HEADING = re.compile(r"<h([23])>(.*?)</h\1>")


def _anchor(html_text: str) -> str:
    """GitHub-style heading anchor, so links work on GitHub and on the site alike."""
    text = re.sub(r"<[^>]+>", "", html_text).lower()
    text = re.sub(r"[^\w\- ]", "", text)
    return text.strip().replace(" ", "-")


def render_doc(markdown: str) -> str:
    html = _MD.render(markdown)
    html = _HEADING.sub(
        lambda m: f'<h{m.group(1)} id="{_anchor(m.group(2))}">{m.group(2)}</h{m.group(1)}>', html
    )
    return _LINK.sub(lambda m: f'href="{m.group(1)}.html{m.group(2) or ""}"', html)


def docs_pages(docs_dir: Path) -> dict[str, str]:
    pages = {}
    known = [name for name, _ in DOC_ORDER if (docs_dir / f"{name}.md").exists()]
    extra = sorted(p.stem for p in docs_dir.glob("*.md") if p.stem not in known)
    titles = dict(DOC_ORDER)
    for name in known + extra:
        md = (docs_dir / f"{name}.md").read_text(encoding="utf-8")
        heading = re.search(r"^# (.+)$", md, re.M)
        title = heading.group(1) if heading else titles.get(name, name)
        nav = "".join(
            f'<a{" class=on" if n == name else ""} href="{n}.html">'
            f"{_e(titles.get(n, n.replace('-', ' ').capitalize()))}</a>"
            for n in known + extra
        )
        body = (
            f'<div class="wrap doc-layout"><nav class="doc-nav">{nav}</nav>'
            f'<article class="doc">{render_doc(md)}</article></div>'
        )
        pages[name] = _page(f"{title} · ifbench docs", body, "../", "docs")
    return pages


# Build -----------------------------------------------------------------------------


def build_site(
    records: list[Record],
    out: Path,
    docs_dir: Path,
    tasks: dict[str, dict[str, Any]] | None = None,
    baseline: str = BASELINE,
    note: str | None = None,
    demo: bool = False,
) -> list[Path]:
    """Write the site. With `demo`, the records are dry-run output: the landing page
    shows no numbers and the benchmark page is titled as a demo."""
    out = Path(out)
    (out / "assets").mkdir(parents=True, exist_ok=True)
    written = []
    css = out / "assets" / "site.css"
    css.write_text((ASSETS / "report.css").read_text(), encoding="utf-8")
    written.append(css)
    index = out / "index.html"
    index.write_text(landing(records, baseline, demo), encoding="utf-8")
    written.append(index)
    (out / "docs").mkdir(exist_ok=True)
    written += copy_diagrams(Path(docs_dir), out)
    for name, html in docs_pages(Path(docs_dir)).items():
        page = out / "docs" / f"{name}.html"
        page.write_text(html, encoding="utf-8")
        written.append(page)
    title = "ifbench demo report" if demo else "ifbench results"
    written.append(write_report(records, out / "bench", tasks, baseline, title, note, nav="../"))
    (out / ".nojekyll").write_text("")
    return written
