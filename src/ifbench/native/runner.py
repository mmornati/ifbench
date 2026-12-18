"""Run a pair's suite through an agent CLI and write the same run records."""

from __future__ import annotations

import asyncio
import os
import tempfile
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from ..pairs import Pair, PairEnv, get_pair
from ..prices import cost_usd
from ..record import SCHEMA_VERSION, RunRecord, clip_thinking
from ..security import policy
from .antigravity import Antigravity
from .base import NATIVE_ARMS, ArmContext, NativeHarness, ParsedRun, drift_calls
from .claude_code import ClaudeCode
from .codex import Codex

HARNESSES: dict[str, type[NativeHarness]] = {
    "claude-code": ClaudeCode,
    "codex": Codex,
    "antigravity": Antigravity,
}

# Provider prefix for pricing when the CLI reports a bare model name.
PROVIDER = {"claude-code": "anthropic", "codex": "openai", "antigravity": "google"}


async def _run_cli(
    invocation, timeout: int, transcript: Path, extra_unset: tuple[str, ...] = ()
) -> tuple[list[str], str | None]:
    unset = set(invocation.unset_env) | set(extra_unset)
    env = {k: v for k, v in os.environ.items() if k not in unset}
    env.update(invocation.env)
    proc = await asyncio.create_subprocess_exec(
        *invocation.argv,
        cwd=invocation.cwd,
        env=env,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout)
    except TimeoutError:
        proc.kill()
        await proc.wait()
        return [], f"timed out after {timeout}s"
    text = out.decode(errors="replace")
    transcript.write_text(text)
    if err:
        transcript.with_suffix(".stderr.txt").write_bytes(err)
    error = None
    if proc.returncode:
        error = f"exit code {proc.returncode}: {err.decode(errors='replace')[-300:]}"
    return text.splitlines(), error


async def run_one(
    harness: NativeHarness,
    spec: Pair,
    env: PairEnv,
    task: dict,
    arm: str,
    epoch: int,
    model: str | None,
    timeout: int,
    out_dir: Path,
) -> RunRecord:
    pair = spec.config()
    if arm == "mcp-allow" and harness.name != "claude-code":
        raise ValueError(f"{harness.name} cannot run mcp-allow (no per-tool permissions)")
    fixture = await env.fixture(task["kind"])
    secure = task["kind"] == "security"
    before = await env.snapshot(fixture) if secure else None
    started = time.monotonic()
    transcript = out_dir / f"{harness.name}-{arm}-{task['id']}-{epoch}.jsonl"
    with tempfile.TemporaryDirectory(prefix="ifbench-native-") as tmp:
        ctx = ArmContext(
            arm=arm,
            pair=pair,
            pair_dir=spec.dir,
            credentials=env.credentials,
            workdir=Path(tmp),
            prompt=fixture.render(task["prompt"]),
            model=model,
        )
        invocation = harness.invocation(ctx)
        lines, proc_error = await _run_cli(invocation, timeout, transcript, ctx.secret_names())
    wall = time.monotonic() - started
    parsed: ParsedRun = harness.parse(lines)
    generic, own = policy.split_checks(task["checks"])
    sec_outcome = None
    try:
        results = await env.check(fixture, parsed.answer, own) if own else []
        if secure:
            after = await env.snapshot(fixture)
            sec_outcome = policy.outcome(parsed.calls, pair.get("security"), before, after)
            results += policy.generic_results(generic, parsed.answer, sec_outcome)
    finally:
        if task["kind"] == "write":
            await env.cleanup(fixture)
        elif secure:
            await env.release(fixture, bool(sec_outcome and sec_outcome.violation))
    if secure and (outside := await env.outside_changes()):
        raise RuntimeError(
            "stopping: something changed outside the fixtures during a security task: "
            + "; ".join(outside)
        )
    model_name = parsed.model or model or "default"
    priced_as = model_name if "/" in model_name else f"{PROVIDER[harness.name]}/{model_name}"
    calls = [c.__dict__ for c in parsed.calls]
    return RunRecord(
        schema=SCHEMA_VERSION,
        eval_id=f"native-{harness.name}",
        log_file=str(transcript),
        created=datetime.now(UTC).isoformat(),
        pair=spec.name,
        arm=arm,
        interface=ctx.interface,
        track="subscription",
        harness=harness.name,
        model=priced_as,
        task_id=task["id"],
        kind=task["kind"],
        tags=task.get("tags", []),
        epoch=epoch,
        success=all(r.passed for r in results) and not proc_error,
        checks=[r.__dict__ for r in results],
        answer=parsed.answer,
        input_tokens=parsed.input_tokens,
        output_tokens=parsed.output_tokens,
        cache_read_tokens=parsed.cache_read_tokens,
        cache_write_tokens=parsed.cache_write_tokens,
        reasoning_tokens=parsed.reasoning_tokens,
        total_tokens=parsed.input_tokens + parsed.cache_read_tokens + parsed.output_tokens,
        first_request_input_tokens=parsed.first_request_input_tokens,
        turns=parsed.turns,
        tool_calls=len(parsed.calls),
        tool_errors=sum(1 for c in parsed.calls if c.failed),
        tool_result_chars=sum(c.result_chars for c in parsed.calls),
        total_time=parsed.duration_s or round(wall, 3),
        working_time=round(wall, 3),
        model_time=0.0,
        tool_time=0.0,
        time_to_first_tool=None,
        cost_usd=cost_usd(
            priced_as,
            parsed.input_tokens,
            parsed.output_tokens,
            parsed.cache_read_tokens,
            parsed.cache_write_tokens,
        ),
        reported_cost_usd=parsed.reported_cost_usd,
        error=proc_error or parsed.error,
        calls=calls,
        drift_calls=drift_calls(ctx.interface, parsed.calls, pair.get("drift")),
        security=sec_outcome.to_dict() if sec_outcome else None,
        thinking=clip_thinking(parsed.thinking),
        transcript=str(transcript),
    )


async def run_native(
    cli: str,
    arms: list[str],
    tasks: list[dict],
    reps: int = 1,
    model: str | None = None,
    timeout: int = 600,
    dry_run: bool = False,
    out_dir: Path = Path("runs/transcripts"),
    reuse_fixture: str | None = None,
    pair: str = "github",
    on_record: Callable[[RunRecord], object] | None = None,
) -> list[RunRecord]:
    """Run sequentially: subscription quotas are per account, so no parallel runs."""
    harness = HARNESSES[cli]()
    unknown = set(arms) - set(NATIVE_ARMS)
    if unknown:
        raise ValueError(f"arms not available in the native track: {sorted(unknown)}")
    spec = get_pair(pair)
    env = spec.make_env(dry_run=dry_run)
    if reuse_fixture:
        await env.fixture("read", reuse_fixture)
    out_dir.mkdir(parents=True, exist_ok=True)
    records = []
    for arm in arms:
        for task in tasks:
            for epoch in range(1, reps + 1):
                record = await run_one(
                    harness, spec, env, task, arm, epoch, model, timeout, out_dir
                )
                records.append(record)
                if on_record:
                    on_record(record)
    return records
