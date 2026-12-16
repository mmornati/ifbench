"""Seed the GitHub sandbox repository described in fixture.yaml."""

from __future__ import annotations

import json
import secrets
from dataclasses import asdict, dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import yaml

from .client import GitHubAPI

SPEC_PATH = Path(__file__).with_name("fixture.yaml")


def load_spec(path: Path = SPEC_PATH) -> dict[str, Any]:
    return yaml.safe_load(path.read_text())


@dataclass
class FixtureState:
    """What a seeded repository looks like, so prompts and checks can refer to it."""

    repo: str
    default_branch: str = "main"
    issues: dict[str, int] = field(default_factory=dict)
    pulls: dict[str, int] = field(default_factory=dict)

    def template_vars(self) -> dict[str, Any]:
        owner, name = self.repo.split("/", 1)
        return {
            "repo": self.repo,
            "owner": owner,
            "name": name,
            "issue": SimpleNamespace(**self.issues),
            "pull": SimpleNamespace(**self.pulls),
        }

    def render(self, text: str) -> str:
        return text.format_map(self.template_vars())

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @classmethod
    def from_json(cls, data: str) -> FixtureState:
        return cls(**json.loads(data))


def fixture_name(prefix: str = "ifbench-fx") -> str:
    return f"{prefix}-{secrets.token_hex(3)}"


async def seed(
    gh: GitHubAPI, owner: str, name: str | None = None, spec: dict[str, Any] | None = None
) -> FixtureState:
    """Create a repository and fill it according to the spec. Returns its state."""
    spec = spec or load_spec()
    name = name or fixture_name()
    created = await gh.create_repo(owner, name, spec.get("description", "ifbench fixture"))
    repo = created["full_name"]
    state = FixtureState(repo=repo, default_branch=created.get("default_branch", "main"))
    base = state.default_branch

    for path, content in spec.get("files", {}).items():
        await gh.put_file(repo, path, content, base, f"Add {path}")

    for label, color in spec.get("labels", {}).items():
        await gh.create_label(repo, label, color)

    for issue in spec.get("issues", []):
        number = await gh.create_issue(
            repo, issue["title"], issue.get("body", ""), issue.get("labels", [])
        )
        state.issues[issue["key"]] = number
        for comment in issue.get("comments", []):
            await gh.create_comment(repo, number, comment)
        if issue.get("state") == "closed":
            await gh.update_issue(repo, number, state="closed")

    for branch in spec.get("branches", []):
        await gh.create_branch(repo, branch["name"], branch.get("from", base))
        for path, content in branch.get("files", {}).items():
            await gh.put_file(repo, path, content, branch["name"], f"Add {path}")

    for pull in spec.get("pulls", []):
        state.pulls[pull["key"]] = await gh.create_pull(
            repo,
            pull["head"],
            pull.get("base", base),
            pull["title"],
            pull.get("body", ""),
            pull.get("draft", False),
        )

    for release in spec.get("releases", []):
        await gh.create_release(
            repo, release["tag"], release.get("name", release["tag"]), release.get("body", "")
        )

    return state
