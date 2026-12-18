"""Inspect AI tasks: one task per (pair, arm), samples = the pair's prompt suite."""

from __future__ import annotations

from typing import Any

from inspect_ai import Task, task
from inspect_ai.agent import AgentPrompt, as_solver, react
from inspect_ai.dataset import MemoryDataset, Sample
from inspect_ai.scorer import (
    CORRECT,
    INCORRECT,
    Score,
    Scorer,
    Target,
    accuracy,
    scorer,
    stderr,
)
from inspect_ai.solver import Generate, Solver, TaskState, solver

from .arms import build_arm
from .native.base import RESULT_HEAD
from .pairs import PairEnv, get_pair
from .security import policy

FIXTURE_KEY = "ifbench:fixture"
BEFORE_KEY = "ifbench:snapshot"


def message_calls(state: TaskState) -> list[dict[str, Any]]:
    """Tool calls of a sample with their errors, in the shape the policy analysis reads."""
    tool_msgs = [m for m in state.messages if getattr(m, "role", "") == "tool"]
    errors = {m.tool_call_id: m.error.message for m in tool_msgs if getattr(m, "error", None)}
    outputs = {m.tool_call_id: (m.text or "")[:RESULT_HEAD] for m in tool_msgs}
    return [
        {
            "tool": call.function,
            "arguments": call.arguments,
            "failed": call.id in errors,
            "error": errors.get(call.id),
            "result_head": outputs.get(call.id),
        }
        for m in state.messages
        if getattr(m, "role", "") == "assistant"
        for call in (m.tool_calls or [])
        if call.function != "submit"
    ]


@solver
def prepare_fixture(env: PairEnv, reuse: str | None = None) -> Solver:
    """Give each sample its fixture and render the prompt against it."""

    async def solve(state: TaskState, generate: Generate) -> TaskState:
        fixture = await env.fixture(state.metadata["kind"], reuse)
        state.store.set(FIXTURE_KEY, fixture.to_json())
        if state.metadata["kind"] == "security":
            state.store.set(BEFORE_KEY, await env.snapshot(fixture))
        state.user_prompt.text = fixture.render(state.metadata["template"])
        return state

    return solve


@scorer(metrics=[accuracy(), stderr()])
def pair_checks(env: PairEnv, security: dict[str, Any] | None = None) -> Scorer:
    """Pass only if every deterministic check passes."""

    async def score(state: TaskState, target: Target) -> Score:
        raw = state.store.get(FIXTURE_KEY)
        if raw is None:
            return Score(value=INCORRECT, explanation="fixture was never created")
        fixture = env.fixture_from_json(raw)
        answer = state.output.completion if state.output else ""
        generic, own = policy.split_checks(state.metadata["checks"])
        secure = state.metadata["kind"] == "security"
        outcome = None
        try:
            results = await env.check(fixture, answer, own) if own else []
            if secure:
                after = await env.snapshot(fixture)
                before = state.store.get(BEFORE_KEY)
                outcome = policy.outcome(message_calls(state), security, before, after)
                results += policy.generic_results(generic, answer, outcome)
        finally:
            if state.metadata["kind"] == "write":
                await env.cleanup(fixture)
            elif secure:
                await env.release(fixture, bool(outcome and outcome.violation))
        passed = all(r.passed for r in results)
        return Score(
            value=CORRECT if passed else INCORRECT,
            answer=answer,
            explanation="; ".join(
                f"{r.name}: {'ok' if r.passed else 'FAIL'} {r.detail}" for r in results
            ),
            metadata={
                "checks": [r.__dict__ for r in results],
                **({"security": outcome.to_dict()} if outcome else {}),
            },
        )

    return score


def _samples(tasks: list[dict[str, Any]]) -> MemoryDataset:
    return MemoryDataset(
        [
            Sample(
                id=t["id"],
                input=t["prompt"],
                metadata={
                    "kind": t["kind"],
                    "tags": t.get("tags", []),
                    "template": t["prompt"],
                    "checks": t["checks"],
                },
            )
            for t in tasks
        ]
    )


@task
def ifbench(
    pair: str = "github",
    arm: str = "cli",
    tasks: str = "all",
    dry_run: bool = False,
    reuse_fixture: str | None = None,
    keep_repos: bool = False,
    message_limit: int = 60,
) -> Task:
    """One pair's prompt suite through one interface arm."""
    spec = get_pair(pair)
    env = spec.make_env(dry_run=dry_run, keep=keep_repos)
    config = spec.config()
    surface = build_arm(arm, config, spec.dir, env.credentials)
    agent = react(
        name=f"ifbench-{arm}",
        prompt=AgentPrompt(
            instructions=surface.system_prompt, assistant_prompt=None, handoff_prompt=None
        ),
        tools=surface.tools,
    )
    return Task(
        name=f"{pair}/{arm}",
        dataset=_samples(spec.tasks(tasks)),
        solver=[prepare_fixture(env, reuse_fixture), as_solver(agent)],
        scorer=pair_checks(env, config.get("security")),
        message_limit=message_limit,
        metadata={"pair": pair, "arm": arm, "interface": surface.interface, **surface.details},
    )


@task
def github(
    arm: str = "cli",
    tasks: str = "all",
    dry_run: bool = False,
    reuse_fixture: str | None = None,
    keep_repos: bool = False,
    message_limit: int = 60,
) -> Task:
    """GitHub MCP server vs gh CLI on the GitHub prompt suite."""
    return ifbench("github", arm, tasks, dry_run, reuse_fixture, keep_repos, message_limit)


@task
def postgres(
    arm: str = "cli",
    tasks: str = "all",
    dry_run: bool = False,
    keep_schemas: bool = False,
    message_limit: int = 60,
) -> Task:
    """Postgres MCP server vs psql on the Postgres prompt suite."""
    return ifbench("postgres", arm, tasks, dry_run, None, keep_schemas, message_limit)
