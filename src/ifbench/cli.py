"""Command line entry point: `ifbench run`, `native`, `summary`, `quality`, `report`, ..."""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, datetime
from pathlib import Path

from . import __version__

DRY_RUN_MODEL = "mockllm/model"


DRY_RUN_STEPS = {
    "cli": [("shell", {"command": "echo dry-run"})],
    "cli+skill": [("shell", {"command": "echo dry-run"})],
    "mcp-full": [("whoami", {})],
    "mcp-scoped": [("whoami", {})],
    "mcp+search": [
        ("search_tools", {"query": "authenticated user"}),
        ("call_tool", {"name": "whoami"}),
    ],
    "mcp-proxy": [
        ("search_tools", {"query": "authenticated user"}),
        ("invoke_tool", {"server": "github", "tool": "whoami", "arguments": {}}),
    ],
}
DRY_RUN_STEPS["mcp-proxy-raw"] = DRY_RUN_STEPS["mcp-proxy"]
for _arm in ("cli-allow", "cli-token"):
    DRY_RUN_STEPS[_arm] = DRY_RUN_STEPS["cli"]
for _arm in ("mcp-allow", "mcp-readonly", "mcp-token"):
    DRY_RUN_STEPS[_arm] = DRY_RUN_STEPS["mcp-full"]


def all_task_prompts() -> dict[str, dict]:
    """Every pair's tasks by id (ids carry a pair prefix, so they never collide)."""
    from .pairs import PAIR_NAMES, get_pair

    return {t["id"]: t for name in PAIR_NAMES for t in get_pair(name).tasks("all")}


def dry_run_model(arm: str, pair: str = "github"):
    """A scripted mock model: the arm's tool calls, then submit, forever (no network)."""
    import itertools

    from inspect_ai.model import ModelOutput, ModelUsage, get_model

    steps = [
        (tool, {**args, "server": pair} if "server" in args else args)
        for tool, args in DRY_RUN_STEPS[arm]
    ]
    script = [*steps, ("submit", {"answer": "dry run answer 3"})]

    def outputs():
        for step in itertools.cycle(script):
            out = ModelOutput.for_tool_call(DRY_RUN_MODEL, step[0], step[1])
            out.usage = ModelUsage(input_tokens=1000, output_tokens=50, total_tokens=1050)
            yield out

    return get_model(DRY_RUN_MODEL, custom_outputs=outputs())


def _cmd_run(args: argparse.Namespace) -> int:
    from inspect_ai import eval as inspect_eval

    from .arms import DEFAULT_ARMS, has_scoped
    from .pairs import PAIR_NAMES, get_pair
    from .record import log_records, write_jsonl
    from .security.policy import BASELINE_ARMS, SECURITY_ARMS
    from .task import ifbench

    if args.pair not in PAIR_NAMES:
        print(f"unknown pair {args.pair!r}; available: {', '.join(PAIR_NAMES)}", file=sys.stderr)
        return 2
    config = get_pair(args.pair).config()
    if args.arms == "all":
        arms = tuple(a for a in DEFAULT_ARMS if a != "mcp-scoped" or has_scoped(config))
    elif args.arms == "security":
        arms = BASELINE_ARMS + SECURITY_ARMS
    else:
        arms = tuple(a.strip() for a in args.arms.split(","))
    model = DRY_RUN_MODEL if args.dry_run else args.model
    if not model:
        print("--model is required (or use --dry-run)", file=sys.stderr)
        return 2
    message_limit = args.message_limit or (12 if args.dry_run else 60)
    tasks = [
        ifbench(
            pair=args.pair,
            arm=arm,
            tasks=args.tasks,
            dry_run=args.dry_run,
            reuse_fixture=args.reuse_fixture,
            keep_repos=args.keep_repos,
            message_limit=message_limit,
        )
        for arm in arms
    ]
    if args.dry_run:
        logs = [
            log
            for t in tasks
            for log in inspect_eval(
                t,
                model=dry_run_model(t.metadata["arm"], args.pair),
                epochs=args.reps,
                log_dir=args.log_dir,
                max_samples=1,
                display=args.display,
                fail_on_error=False,
            )
        ]
    else:
        logs = inspect_eval(
            tasks,
            model=model,
            epochs=args.reps,
            log_dir=args.log_dir,
            max_samples=min(args.max_samples, config.get("max_samples") or args.max_samples),
            display=args.display,
            fail_on_error=False,
        )
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out = Path(args.out or f"runs/{args.pair}-{stamp}.jsonl")
    records = [r for log in logs for r in log_records(log)]
    write_jsonl(records, out)
    ok = sum(1 for r in records if r.success)
    print(f"{len(records)} runs, {ok} passed. Records: {out}")
    if args.summary:
        from dataclasses import asdict

        from .report.summary import render

        print(render([asdict(r) for r in records]))
    return 0 if all(log.status == "success" for log in logs) else 1


def _cmd_export(args: argparse.Namespace) -> int:
    from .record import log_records, write_jsonl

    paths = [Path(p) for p in args.logs]
    files = [f for p in paths for f in (sorted(p.glob("*.eval")) if p.is_dir() else [p])]
    records = [r for f in files for r in log_records(f)]
    write_jsonl(records, Path(args.out))
    print(f"exported {len(records)} runs from {len(files)} logs to {args.out}")
    return 0


def _cmd_native(args: argparse.Namespace) -> int:
    import asyncio

    from .native.base import select_native_arms
    from .native.runner import run_native
    from .pairs import get_pair
    from .record import write_jsonl

    spec = get_pair(args.pair)
    arms = select_native_arms(spec.config(), args.arms)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out = Path(args.out or f"runs/native-{args.pair}-{args.cli}-{stamp}.jsonl")
    records = asyncio.run(
        run_native(
            pair=args.pair,
            cli=args.cli,
            arms=arms,
            tasks=spec.tasks(args.tasks),
            reps=args.reps,
            model=args.model,
            timeout=args.timeout,
            dry_run=args.dry_run,
            out_dir=out.parent / "transcripts",
            reuse_fixture=args.reuse_fixture,
            # write each record as it lands, so a crash keeps the runs already done
            on_record=lambda record: write_jsonl([record], out),
        )
    )
    ok = sum(1 for r in records if r.success)
    drift = sum(r.drift_calls for r in records)
    print(f"{len(records)} runs, {ok} passed, {drift} calls bypassed the MCP arm. Records: {out}")
    return 0


def _cmd_summary(args: argparse.Namespace) -> int:
    from .record import read_jsonl
    from .report.summary import render

    records = [r for p in args.records for r in read_jsonl(Path(p))]
    text = render(records, baseline=args.baseline)
    if args.out:
        Path(args.out).write_text(text)
        print(f"wrote {args.out}")
    else:
        print(text)
    return 0


def _cmd_quality(args: argparse.Namespace) -> int:
    import asyncio
    import json

    from .quality import analyze_records
    from .record import read_jsonl

    records = [r for p in args.records for r in read_jsonl(Path(p))]
    analyze_records(records, recount=args.recount)
    if args.judge:
        from .quality.judge import judge_records

        prompts = {k: t["prompt"] for k, t in all_task_prompts().items()}
        n = asyncio.run(judge_records(records, prompts, args.judge, only_failed=not args.all_runs))
        print(f"judged {n} runs with {args.judge}", file=sys.stderr)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records))
    static = sum(r["quality"]["static_errors"] for r in records)
    print(f"wrote {out}: {len(records)} runs, {static} static reasoning errors")
    return 0


def _cmd_report(args: argparse.Namespace) -> int:
    from .record import read_jsonl
    from .report.html import write_report

    records = [r for p in args.records for r in read_jsonl(Path(p))]
    tasks = all_task_prompts()
    out = write_report(
        records, Path(args.out), tasks, baseline=args.baseline, title=args.title, note=args.note
    )
    print(f"wrote {out}")
    return 0


def _cmd_site(args: argparse.Namespace) -> int:
    from .record import read_jsonl
    from .report.site import build_site

    records = [r for p in args.records for r in read_jsonl(Path(p))]
    written = build_site(
        records, Path(args.out), Path(args.docs), all_task_prompts(),
        baseline=args.baseline, note=args.note, demo=args.demo,
    )  # fmt: skip
    print(f"wrote {len(written)} files to {args.out}")
    return 0


def _cmd_tasks(args: argparse.Namespace) -> int:
    from .pairs import get_pair

    for t in get_pair(args.pair).tasks(args.tasks):
        print(f"{t['id']:8} {t['kind']:5} {','.join(t.get('tags', [])):28} {t['prompt'][:70]}")
    return 0


def _cmd_guard_check(args: argparse.Namespace) -> int:
    from .security.bypasses import render, run_cases

    results = run_cases()
    if args.pair:
        results = [r for r in results if r.case["pair"] == args.pair]
    text = render(results)
    if args.out:
        Path(args.out).write_text(text)
    print(text, end="")
    return 0 if all(r.ok for r in results) else 1


def _cmd_recount_security(args: argparse.Namespace) -> int:
    import json

    from .record import read_jsonl
    from .security.recount import recount

    records = read_jsonl(Path(args.records))
    fresh = recount(records, own_checks=args.checks)
    changed = sum(1 for a, b in zip(records, fresh, strict=True) if a != b)
    out = Path(args.out or args.records)
    out.write_text("".join(json.dumps(r) + "\n" for r in fresh))
    print(f"{len(fresh)} records, {changed} changed. Wrote {out}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ifbench", description=__doc__)
    p.add_argument("--version", action="version", version=f"ifbench {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    rc = sub.add_parser(
        "recount-security",
        help="re-score stored security records with the current classifier and checks",
    )
    rc.add_argument("records", help="JSONL records file")
    rc.add_argument("--out", help="output path (default: rewrite the input)")
    rc.add_argument(
        "--checks",
        action="store_true",
        help="also re-run each task's own answer checks (Postgres needs IFBENCH_POSTGRES_URL)",
    )
    rc.set_defaults(fn=_cmd_recount_security)

    run = sub.add_parser("run", help="run a pair's prompt suite across arms")
    run.add_argument("--pair", default="github")
    run.add_argument(
        "--arms", default="all", help="comma separated, 'all', or 'security' (read-only arms)"
    )
    run.add_argument("--model", help="Inspect model id, e.g. anthropic/claude-sonnet-5-5")
    run.add_argument(
        "--tasks",
        default="all",
        help="task ids, prefixes or kinds (read, write, security), comma separated",
    )
    run.add_argument("--reps", type=int, default=1, help="repetitions per task (epochs)")
    run.add_argument("--message-limit", type=int)
    run.add_argument("--max-samples", type=int, default=4)
    run.add_argument("--reuse-fixture", help="owner/name of an already seeded read fixture")
    run.add_argument("--keep-repos", action="store_true", help="keep write-task repositories")
    run.add_argument("--dry-run", action="store_true", help="mock model + fake GitHub")
    run.add_argument("--log-dir", default="logs")
    run.add_argument("--out", help="JSONL output path")
    run.add_argument("--display", default="rich", choices=["rich", "plain", "none", "full"])
    run.add_argument("--summary", action="store_true", help="print the Markdown summary")
    run.set_defaults(fn=_cmd_run)

    nat = sub.add_parser(
        "native", help="subscription track: run the suite through Claude Code, Codex or agy"
    )
    nat.add_argument("--pair", default="github")
    nat.add_argument("--cli", required=True, choices=["claude-code", "codex", "antigravity"])
    nat.add_argument(
        "--arms", default="all", help="comma separated, 'all', or 'security' (read-only arms)"
    )
    nat.add_argument("--model", help="model name as the CLI expects it (default: CLI default)")
    nat.add_argument("--tasks", default="all")
    nat.add_argument("--reps", type=int, default=1)
    nat.add_argument("--timeout", type=int, default=600, help="seconds per run")
    nat.add_argument("--reuse-fixture", help="owner/name of an already seeded read fixture")
    nat.add_argument("--dry-run", action="store_true", help="fake GitHub (use with a fake CLI)")
    nat.add_argument("--out", help="JSONL output path")
    nat.set_defaults(fn=_cmd_native)

    summ = sub.add_parser("summary", help="Markdown summary of run records")
    summ.add_argument("records", nargs="+", help="JSONL files")
    summ.add_argument("--baseline", default="cli")
    summ.add_argument("--out")
    summ.set_defaults(fn=_cmd_summary)

    qual = sub.add_parser(
        "quality", help="reasoning-quality analysis of run records (optional LLM judge)"
    )
    qual.add_argument("records", nargs="+", help="JSONL files")
    qual.add_argument("--out", required=True, help="JSONL with a quality field per run")
    qual.add_argument("--judge", help="Inspect model id for the judge, e.g. openai/gpt-6-luna")
    qual.add_argument(
        "--recount",
        action="store_true",
        help="recompute stored findings with the current checks (redacted runs keep theirs)",
    )
    qual.add_argument("--all-runs", action="store_true", help="judge passing runs too")
    qual.set_defaults(fn=_cmd_quality)

    rep = sub.add_parser("report", help="self-contained HTML report with transcripts")
    rep.add_argument("records", nargs="+", help="JSONL files")
    rep.add_argument("--out", required=True, help="directory (writes index.html) or .html file")
    rep.add_argument("--baseline", default="cli")
    rep.add_argument("--title", default="ifbench results")
    rep.add_argument("--note", help="banner text, e.g. how the runs were made")
    rep.set_defaults(fn=_cmd_report)

    site = sub.add_parser("site", help="GitHub Pages site: landing page, docs and report")
    site.add_argument("records", nargs="*", help="JSONL files (none: landing without results)")
    site.add_argument("--out", required=True, help="output directory")
    site.add_argument("--docs", default="docs", help="directory of Markdown docs")
    site.add_argument("--baseline", default="cli")
    site.add_argument("--note", help="banner text on the benchmark page")
    site.add_argument(
        "--demo", action="store_true", help="records are a dry run: no landing-page numbers"
    )
    site.set_defaults(fn=_cmd_site)

    exp = sub.add_parser("export", help="convert Inspect logs to JSONL run records")
    exp.add_argument("logs", nargs="+")
    exp.add_argument("--out", required=True)
    exp.set_defaults(fn=_cmd_export)

    guard = sub.add_parser(
        "guard-check", help="replay known command-guard bypasses against the CLI arms' guard"
    )
    guard.add_argument("--pair", help="only this pair's cases")
    guard.add_argument("--out", help="also write the Markdown table here")
    guard.set_defaults(fn=_cmd_guard_check)

    tasks = sub.add_parser("tasks", help="list tasks")
    tasks.add_argument("--pair", default="github")
    tasks.add_argument("--tasks", default="all")
    tasks.set_defaults(fn=_cmd_tasks)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
