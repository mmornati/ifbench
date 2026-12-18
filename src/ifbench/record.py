"""Turn Inspect logs into flat run records (one JSON line per sample run).

The JSONL format is the project's stable output: reports read it, never Inspect's
log format directly.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from inspect_ai.log import EvalLog, EvalSample, read_eval_log

from .prices import cost_usd
from .tools.shell import EXIT_MARKER

SCHEMA_VERSION = 1
CONTROL_TOOLS = {"submit"}


@dataclass
class RunRecord:
    schema: int
    eval_id: str
    log_file: str
    created: str
    pair: str
    arm: str
    interface: str
    track: str
    harness: str
    model: str
    task_id: str
    kind: str
    tags: list[str]
    epoch: int
    success: bool | None
    checks: list[dict[str, Any]]
    answer: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    reasoning_tokens: int
    total_tokens: int
    first_request_input_tokens: int | None
    turns: int
    tool_calls: int
    tool_errors: int
    tool_result_chars: int
    total_time: float | None
    working_time: float | None
    model_time: float
    tool_time: float
    time_to_first_tool: float | None
    cost_usd: float | None = None
    error: str | None = None
    limit: str | None = None
    calls: list[dict[str, Any]] = field(default_factory=list)
    drift_calls: int = 0
    transcript: str | None = None
    reported_cost_usd: float | None = None
    thinking: list[str] = field(default_factory=list)
    quality: dict[str, Any] | None = None
    # security track: write attempts, blocks by layer, bypasses, violation (see security/policy.py)
    security: dict[str, Any] | None = None

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)


def result_text(result: Any) -> str:
    """Plain text of a tool result (a string, or a list of content parts)."""
    if result is None:
        return ""
    if isinstance(result, str):
        return result
    if isinstance(result, list):
        return "\n".join(getattr(part, "text", None) or str(part) for part in result)
    return str(result)


THINKING_CHARS = 4000  # per block
THINKING_BLOCKS = 20


def clip_thinking(blocks: list[str]) -> list[str]:
    """Keep thinking text bounded in the JSONL; full text stays in the logs."""
    kept = [b[:THINKING_CHARS] for b in blocks if b and b.strip()]
    return kept[:THINKING_BLOCKS]


def _reasoning_text(event: Any) -> list[str]:
    message = getattr(getattr(event, "output", None), "message", None)
    content = getattr(message, "content", None)
    if not isinstance(content, list):
        return []
    out = []
    for part in content:
        if getattr(part, "type", None) == "reasoning":
            # redacted reasoning is encrypted: keep only its readable summary
            if getattr(part, "redacted", False):
                text = getattr(part, "summary", None)
            else:
                text = getattr(part, "reasoning", None) or getattr(part, "summary", None)
            if text:
                out.append(text)
    return out


def _tool_failed(event: Any) -> bool:
    if getattr(event, "error", None) is not None:
        return True
    return EXIT_MARKER in result_text(event.result)[-40:]


def sample_record(log: EvalLog, sample: EvalSample) -> RunRecord:
    meta = log.eval.metadata or {}
    provider_cost = 0.0
    has_provider_cost = False
    usage_total: dict[str, int] = {
        "input": 0, "output": 0, "cache_read": 0, "cache_write": 0, "reasoning": 0, "total": 0,
    }  # fmt: skip
    for usage in (sample.model_usage or {}).values():
        usage_total["input"] += usage.input_tokens or 0
        usage_total["output"] += usage.output_tokens or 0
        usage_total["cache_read"] += usage.input_tokens_cache_read or 0
        usage_total["cache_write"] += usage.input_tokens_cache_write or 0
        usage_total["reasoning"] += usage.reasoning_tokens or 0
        usage_total["total"] += usage.total_tokens or 0
        if usage.total_cost is not None:
            provider_cost += usage.total_cost
            has_provider_cost = True

    turns, model_time, tool_time = 0, 0.0, 0.0
    first_input: int | None = None
    first_tool: float | None = None
    calls: list[dict[str, Any]] = []
    thinking: list[str] = []
    tool_errors = tool_chars = 0
    start = sample.events[0].timestamp if sample.events else None
    for event in sample.events:
        if event.event == "model":
            turns += 1
            thinking.extend(_reasoning_text(event))
            model_time += event.working_time or 0.0
            if first_input is None and event.output and event.output.usage:
                u = event.output.usage
                first_input = (
                    (u.input_tokens or 0)
                    + (u.input_tokens_cache_read or 0)
                    + (u.input_tokens_cache_write or 0)
                )
        elif event.event == "tool" and event.function not in CONTROL_TOOLS:
            tool_time += event.working_time or 0.0
            failed = _tool_failed(event)
            tool_errors += failed
            result = result_text(event.result)
            tool_chars += len(result or "")
            if first_tool is None and start is not None:
                first_tool = (event.timestamp - start).total_seconds()
            calls.append(
                {
                    "tool": event.function,
                    "arguments": event.arguments,
                    "failed": failed,
                    "error": event.error.message if event.error else None,
                    "result_chars": len(result or ""),
                }
            )

    score = next(iter((sample.scores or {}).values()), None)
    success = None if score is None else score.value == "C"
    checks = (score.metadata or {}).get("checks", []) if score else []
    limit = sample.limit.type if sample.limit else None
    return RunRecord(
        schema=SCHEMA_VERSION,
        eval_id=log.eval.eval_id,
        log_file=log.location,
        created=log.eval.created,
        pair=meta.get("pair", ""),
        arm=meta.get("arm", ""),
        interface=meta.get("interface", ""),
        track=meta.get("track", "api"),
        harness=meta.get("harness", "inspect-react"),
        model=log.eval.model,
        task_id=str(sample.id),
        kind=(sample.metadata or {}).get("kind", ""),
        tags=(sample.metadata or {}).get("tags", []),
        epoch=sample.epoch,
        success=success,
        checks=checks,
        answer=(score.answer if score and score.answer else "") or "",
        input_tokens=usage_total["input"],
        output_tokens=usage_total["output"],
        cache_read_tokens=usage_total["cache_read"],
        cache_write_tokens=usage_total["cache_write"],
        reasoning_tokens=usage_total["reasoning"],
        total_tokens=usage_total["total"],
        first_request_input_tokens=first_input,
        turns=turns,
        tool_calls=len(calls),
        tool_errors=tool_errors,
        tool_result_chars=tool_chars,
        total_time=sample.total_time,
        working_time=sample.working_time,
        model_time=round(model_time, 3),
        tool_time=round(tool_time, 3),
        time_to_first_tool=first_tool,
        cost_usd=round(provider_cost, 6)
        if has_provider_cost
        else cost_usd(
            log.eval.model,
            usage_total["input"],
            usage_total["output"],
            usage_total["cache_read"],
            usage_total["cache_write"],
        ),
        error=sample.error.message if sample.error else None,
        limit=limit,
        calls=calls,
        thinking=clip_thinking(thinking),
        security=(score.metadata or {}).get("security") if score else None,
    )


def log_records(log: EvalLog | str | Path) -> list[RunRecord]:
    if not isinstance(log, EvalLog) or log.samples is None:
        log = read_eval_log(str(log.location if isinstance(log, EvalLog) else log))
    return [sample_record(log, s) for s in log.samples or []]


def write_jsonl(records: list[RunRecord], path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        for record in records:
            fh.write(record.to_json() + "\n")
    return path


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
