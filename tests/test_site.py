"""GitHub Pages site: landing page, docs and benchmark page."""

from __future__ import annotations

import json
from pathlib import Path

from test_html_report import RECORDS

from ifbench.cli import main
from ifbench.report.html import family, findings, group_insights, render_html
from ifbench.report.site import render_doc

DOCS = Path(__file__).parent.parent / "docs"


def test_family():
    assert family("cli") == family("cli+skill") == "cli"
    assert family("mcp-full") == family("mcp+search") == "mcp"
    assert family("mcp-proxy") == family("mcp-proxy-passthrough") == "proxy"


def test_findings_come_from_the_records():
    arms = {"cli": [dict(RECORDS[0])], "mcp-full": [dict(RECORDS[1])]}
    ins = group_insights(arms)
    assert [r["arm"] for r in ins["arms"]] == ["cli", "mcp-full"]
    text = " ".join(big + " " + t for big, t in findings(ins))
    assert "$0.001" in text and "1.00x" in text and "0%–100%" in text


def test_report_has_charts_and_nav():
    page = render_html([dict(r) for r in RECORDS], nav="../")
    assert page.count('class="bar ') == 12  # 6 charts x 2 arms
    assert "Tokens written to the prompt cache" in page
    assert 'href="../docs/"' in page and "<link" not in page


def test_doc_links_point_to_html():
    html = render_doc("[x](arms.md#a) [y](https://e.com/a.md) | a | b |\n|---|---|\n| 1 | 2 |")
    assert 'href="arms.html#a"' in html and 'href="https://e.com/a.md"' in html


def test_site_command(tmp_path):
    src = tmp_path / "runs.jsonl"
    src.write_text("".join(json.dumps(r) + "\n" for r in RECORDS))
    out = tmp_path / "site"
    assert main(["site", str(src), "--out", str(out), "--docs", str(DOCS)]) == 0
    landing = (out / "index.html").read_text()
    assert "Latest results" in landing and "assets/site.css" in landing
    assert (out / "docs" / "getting-started.html").exists()
    assert (out / "docs" / "index.html").exists()
    proxy = (out / "docs" / "diagrams" / "proxy.svg").read_text()
    assert "color-scheme: dark" in proxy and "light-dark(#f8f7f2" not in proxy
    assert 'src="docs/diagrams/proxy.svg"' in landing
    arms = (out / "docs" / "arms.html").read_text()
    assert 'src="diagrams/cli.svg"' in arms and 'id="how-each-arm-reaches-the-service"' in arms
    assert "Transcripts" in (out / "bench" / "index.html").read_text()
    assert main(["site", str(src), "--out", str(tmp_path / "demo"), "--docs", str(DOCS),
                 "--demo"]) == 0  # fmt: skip
    assert "Latest results" not in (tmp_path / "demo" / "index.html").read_text()
