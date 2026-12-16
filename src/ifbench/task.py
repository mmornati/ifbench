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
from .pairs import github as gh_pair
from .pairs.github.checks import run_checks
from .pairs.github.fixture import FixtureState

FIXTURE_KEY = "ifbench:fixture"


@solver
def prepare_fixture(env: gh_pair.GitHubEnv, reuse: str | None = None) -> Solver:
    """Give each sample its repository and render the prompt against it."""

    async def solve(state: TaskState, generate: Generate) -> TaskState:
        if state.metadata["kind"] == "write":
            fixture = await env.fresh_fixture()
        else:
            fixture = await env.shared_fixture(reuse)
        state.store.set(FIXTURE_KEY, fixture.to_json())
        state.metadata["repo"] = fixture.repo
        state.user_prompt.text = fixture.render(state.metadata["template"])
        return state

    return solve


@scorer(metrics=[accuracy(), stderr()])
def github_checks(env: gh_pair.GitHubEnv) -> Scorer:
    """Pass only if every deterministic check passes."""

    async def score(state: TaskState, target: Target) -> Score:
        raw = state.store.get(FIXTURE_KEY)
        if raw is None:
            return Score(value=INCORRECT, explanation="fixture was never created")
        fixture = FixtureState.from_json(raw)
        answer = state.output.completion if state.output else ""
        try:
            results = await run_checks(env.api, fixture, answer, state.metadata["checks"])
        finally:
            if state.metadata["kind"] == "write":
                await env.cleanup(fixture)
        passed = all(r.passed for r in results)
        return Score(
            value=CORRECT if passed else INCORRECT,
            answer=answer,
            explanation="; ".join(
                f"{r.name}: {'ok' if r.passed else 'FAIL'} {r.detail}" for r in results
            ),
            metadata={"checks": [r.__dict__ for r in results]},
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
def github(
    arm: str = "cli",
    tasks: str = "all",
    dry_run: bool = False,
    reuse_fixture: str | None = None,
    keep_repos: bool = False,
    message_limit: int = 60,
) -> Task:
    """GitHub MCP server vs gh CLI on the GitHub prompt suite."""
    env = gh_pair.GitHubEnv(dry_run=dry_run, keep=keep_repos)
    pair = gh_pair.load_pair()
    surface = build_arm(arm, pair, gh_pair.PAIR_DIR, env.token)
    agent = react(
        name=f"ifbench-{arm}",
        prompt=AgentPrompt(
            instructions=surface.system_prompt, assistant_prompt=None, handoff_prompt=None
        ),
        tools=surface.tools,
    )
    return Task(
        name=f"github/{arm}",
        dataset=_samples(gh_pair.load_tasks(tasks)),
        solver=[prepare_fixture(env, reuse_fixture), as_solver(agent)],
        scorer=github_checks(env),
        message_limit=message_limit,
        metadata={"pair": "github", "arm": arm, "interface": surface.interface, **surface.details},
    )
