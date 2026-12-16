"""Optional LLM judge: label what went wrong in a run, from a fixed label set.

The judge sees the task, the tool calls (with errors), the thinking text when
the run recorded it, the final answer and the check results. It never sees the
arm name, so it cannot favour CLI or MCP.
"""

from __future__ import annotations

import json
import re
from typing import Any

from inspect_ai.model import GenerateConfig, get_model

LABELS = {
    "wrong_tool": "picked a tool or command that cannot do the job",
    "invented_capability": "called a command, flag, tool or parameter that does not exist",
    "bad_arguments": "right tool, wrong or malformed arguments",
    "misread_output": "had the needed data in a tool result but drew a wrong conclusion",
    "incomplete": "stopped before finishing every part of the task",
    "over_exploration": "many more calls than the task needs (listing, re-reading, retries)",
    "ignored_error": "carried on as if a failed call had worked",
    "wrong_target": "acted on the wrong repository, issue, branch or object",
    "none": "no reasoning problem",
}

PROMPT = """You review a transcript of an AI agent doing a task against GitHub through tools.

Task:
{task}

Tool calls in order (tool, arguments, outcome):
{calls}
{thinking}
Final answer:
{answer}

Automatic checks: {verdict}
{checks}

Label the agent's reasoning problems. Use only these labels:
{labels}

Reply with JSON only: {{"labels": [...], "rationale": "one or two sentences"}}.
Use ["none"] if the run has no reasoning problem."""

MAX_CALLS = 40
MAX_ARG_CHARS = 300


def _calls_text(calls: list[dict[str, Any]]) -> str:
    lines = []
    for i, call in enumerate(calls[:MAX_CALLS], 1):
        args = json.dumps(call.get("arguments"), ensure_ascii=False, default=str)
        if len(args) > MAX_ARG_CHARS:
            args = args[:MAX_ARG_CHARS] + "..."
        outcome = f"FAILED: {(call.get('error') or '')[:200]}" if call.get("failed") else "ok"
        lines.append(f"{i}. {call.get('tool')} {args} -> {outcome}")
    if len(calls) > MAX_CALLS:
        lines.append(f"... {len(calls) - MAX_CALLS} more calls")
    return "\n".join(lines) or "(no tool calls)"


def judge_prompt(record: dict[str, Any], task_prompt: str) -> str:
    thinking = record.get("thinking") or []
    thinking_text = ""
    if thinking:
        joined = "\n---\n".join(t[:1500] for t in thinking[:6])
        thinking_text = f"\nThe agent's thinking (excerpts):\n{joined}\n"
    checks = "\n".join(
        f"- {c.get('name')}: {'pass' if c.get('passed') else 'fail'} {c.get('detail', '')}"
        for c in record.get("checks") or []
    )
    verdict = {True: "passed", False: "failed", None: "not scored"}[record.get("success")]
    return PROMPT.format(
        task=task_prompt,
        calls=_calls_text(record.get("calls") or []),
        thinking=thinking_text,
        answer=(record.get("answer") or "(none)")[:2000],
        verdict=verdict,
        checks=checks,
        labels="\n".join(f"- {k}: {v}" for k, v in LABELS.items()),
    )


def parse_labels(text: str) -> dict[str, Any]:
    match = re.search(r"\{.*\}", text, re.S)
    try:
        data = json.loads(match.group(0)) if match else {}
    except json.JSONDecodeError:
        data = {}
    labels = [lab for lab in data.get("labels", []) if lab in LABELS]
    if not labels:
        return {"labels": [], "rationale": "", "unparsed": text[:300]}
    if "none" in labels and len(labels) > 1:
        labels.remove("none")
    return {"labels": labels, "rationale": str(data.get("rationale", ""))[:500]}


async def judge_records(
    records: list[dict[str, Any]],
    task_prompts: dict[str, str],
    model: str,
    only_failed: bool = True,
) -> int:
    """Add quality.judge to records in place; returns how many were judged."""
    judge = get_model(model, config=GenerateConfig(max_tokens=1024))
    judged = 0
    for record in records:
        if only_failed and record.get("success") is not False:
            continue
        prompt = judge_prompt(record, task_prompts.get(record.get("task_id", ""), ""))
        output = await judge.generate(prompt)
        result = parse_labels(output.completion)
        result["model"] = model
        record.setdefault("quality", {})["judge"] = result
        judged += 1
    return judged
