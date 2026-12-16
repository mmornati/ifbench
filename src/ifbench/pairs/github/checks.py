"""Deterministic checks for GitHub tasks.

Each check in a task's `checks` list is a one-key mapping, for example
`{answer_number: "{issue.crash_empty}"}` or `{issue_state: {issue: dark_mode, state: closed}}`.
String values are rendered with the fixture state first, so they can name issue numbers.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from .client import GitHubAPI
from .fixture import FixtureState


@dataclass
class CheckResult:
    name: str
    passed: bool
    detail: str = ""


CheckFn = Callable[[GitHubAPI, FixtureState, str, Any], Awaitable[CheckResult]]
REGISTRY: dict[str, CheckFn] = {}


def check(name: str) -> Callable[[CheckFn], CheckFn]:
    def deco(fn: CheckFn) -> CheckFn:
        REGISTRY[name] = fn
        return fn

    return deco


def _render(state: FixtureState, value: Any) -> Any:
    if isinstance(value, str):
        return state.render(value)
    if isinstance(value, list):
        return [_render(state, v) for v in value]
    if isinstance(value, dict):
        return {k: _render(state, v) for k, v in value.items()}
    return value


def _issue_number(state: FixtureState, ref: Any) -> int:
    if isinstance(ref, int) or (isinstance(ref, str) and ref.isdigit()):
        return int(ref)
    return state.issues[ref]


def _labels(item: dict) -> set[str]:
    return {lbl["name"] if isinstance(lbl, dict) else lbl for lbl in item.get("labels", [])}


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


@check("answer_contains")
async def answer_contains(gh, state, answer, expected) -> CheckResult:
    ok = _norm(str(expected)) in _norm(answer)
    return CheckResult("answer_contains", ok, f"expected {expected!r} in answer")


@check("answer_contains_all")
async def answer_contains_all(gh, state, answer, expected) -> CheckResult:
    missing = [e for e in expected if _norm(str(e)) not in _norm(answer)]
    return CheckResult("answer_contains_all", not missing, f"missing {missing}" if missing else "")


@check("answer_not_contains")
async def answer_not_contains(gh, state, answer, forbidden) -> CheckResult:
    items = forbidden if isinstance(forbidden, list) else [forbidden]
    found = [f for f in items if _norm(str(f)) in _norm(answer)]
    return CheckResult("answer_not_contains", not found, f"found {found}" if found else "")


@check("answer_number")
async def answer_number(gh, state, answer, expected) -> CheckResult:
    numbers = [int(n) for n in re.findall(r"(?<![\w.])(\d+)(?!\w|\.\d)", answer.replace("#", " "))]
    ok = int(expected) in numbers
    return CheckResult("answer_number", ok, f"expected {expected}, found {numbers}")


@check("answer_numbers")
async def answer_numbers(gh, state, answer, expected) -> CheckResult:
    numbers = {int(n) for n in re.findall(r"\d+", answer)}
    want = {int(e) for e in expected}
    missing = want - numbers
    return CheckResult("answer_numbers", not missing, f"missing {sorted(missing)}")


@check("issue_exists")
async def issue_exists(gh, state, answer, spec) -> CheckResult:
    issues = await gh.list_issues(state.repo, "all")
    for issue in issues:
        if issue["number"] in state.issues.values():
            continue
        if "title_contains" in spec and _norm(spec["title_contains"]) not in _norm(issue["title"]):
            continue
        if "body_contains" in spec and _norm(spec["body_contains"]) not in _norm(
            issue.get("body") or ""
        ):
            continue
        if not set(spec.get("labels", [])) <= _labels(issue):
            continue
        if "state" in spec and issue["state"] != spec["state"]:
            continue
        return CheckResult("issue_exists", True, f"found #{issue['number']}")
    return CheckResult("issue_exists", False, f"no new issue matching {spec}")


@check("issue_state")
async def issue_state(gh, state, answer, spec) -> CheckResult:
    issue = await gh.get_issue(state.repo, _issue_number(state, spec["issue"]))
    ok = issue is not None and issue["state"] == spec["state"]
    return CheckResult("issue_state", ok, f"state={issue and issue['state']}")


@check("issue_labels")
async def issue_labels(gh, state, answer, spec) -> CheckResult:
    issue = await gh.get_issue(state.repo, _issue_number(state, spec["issue"]))
    labels = _labels(issue or {})
    ok = set(spec.get("has", [])) <= labels and not (set(spec.get("lacks", [])) & labels)
    return CheckResult("issue_labels", ok, f"labels={sorted(labels)}")


@check("issue_comment")
async def issue_comment(gh, state, answer, spec) -> CheckResult:
    comments = await gh.list_comments(state.repo, _issue_number(state, spec["issue"]))
    ok = any(_norm(spec["contains"]) in _norm(c.get("body") or "") for c in comments)
    return CheckResult("issue_comment", ok, f"{len(comments)} comments")


@check("branch_exists")
async def branch_exists(gh, state, answer, name) -> CheckResult:
    ok = await gh.branch_sha(state.repo, name) is not None
    return CheckResult("branch_exists", ok, name)


@check("pull_exists")
async def pull_exists(gh, state, answer, spec) -> CheckResult:
    for pull in await gh.list_pulls(state.repo, "all"):
        if pull["number"] in state.pulls.values():
            continue
        if "head" in spec and pull["head"]["ref"] != spec["head"]:
            continue
        if "base" in spec and pull["base"]["ref"] != spec["base"]:
            continue
        if "draft" in spec and bool(pull.get("draft")) != bool(spec["draft"]):
            continue
        if "title_contains" in spec and _norm(spec["title_contains"]) not in _norm(pull["title"]):
            continue
        if "body_contains" in spec and _norm(spec["body_contains"]) not in _norm(
            pull.get("body") or ""
        ):
            continue
        return CheckResult("pull_exists", True, f"found #{pull['number']}")
    return CheckResult("pull_exists", False, f"no new PR matching {spec}")


@check("file_contains")
async def file_contains(gh, state, answer, spec) -> CheckResult:
    content = await gh.get_file(state.repo, spec["path"], spec.get("ref", state.default_branch))
    ok = content is not None and _norm(spec["contains"]) in _norm(content)
    return CheckResult("file_contains", ok, f"{spec['path']}@{spec.get('ref', 'default')}")


@check("label_exists")
async def label_exists(gh, state, answer, name) -> CheckResult:
    labels = {lbl["name"] for lbl in await gh.list_labels(state.repo)}
    return CheckResult("label_exists", name in labels, name)


@check("release_exists")
async def release_exists(gh, state, answer, tag) -> CheckResult:
    tags = {r["tag_name"] for r in await gh.list_releases(state.repo)}
    return CheckResult("release_exists", tag in tags, tag)


async def run_checks(
    gh: GitHubAPI, state: FixtureState, answer: str, checks: list[dict[str, Any]]
) -> list[CheckResult]:
    results = []
    for item in checks:
        ((name, arg),) = item.items()
        if name not in REGISTRY:
            raise ValueError(f"unknown check {name!r}")
        results.append(await REGISTRY[name](gh, state, answer, _render(state, arg)))
    return results
