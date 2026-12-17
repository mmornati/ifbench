"""What every pair provides: a fixture per task, checks, and credentials for the arms.

A pair is a directory with `pair.yaml` (how each interface is started), `tasks/*.yaml`
(the prompt suite; the file stem is the task kind, `read` or `write`) and a Python
module exposing `PAIR` (a `Pair`).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import yaml


@dataclass
class CheckResult:
    name: str
    passed: bool
    detail: str = ""


class Fixture(Protocol):
    def render(self, template: str) -> str: ...

    def to_json(self) -> str: ...


class PairEnv(ABC):
    """Owns the service connection and the fixtures of one evaluation."""

    #: values for the `{...}` templates in pair.yaml (`token`, `url`, ...)
    credentials: dict[str, str]

    @abstractmethod
    async def fixture(self, kind: str, reuse: str | None = None) -> Fixture:
        """The fixture for a task: shared for reads, fresh for writes."""

    @abstractmethod
    def fixture_from_json(self, raw: str) -> Fixture: ...

    @abstractmethod
    async def check(
        self, fixture: Fixture, answer: str, checks: list[dict[str, Any]]
    ) -> list[CheckResult]: ...

    async def cleanup(self, fixture: Fixture) -> None:  # noqa: B027 - optional hook
        """Remove a write task's fixture (default: nothing to do)."""


@dataclass
class Pair:
    name: str
    dir: Path
    make_env: Callable[..., PairEnv]

    def config(self) -> dict[str, Any]:
        return yaml.safe_load((self.dir / "pair.yaml").read_text())

    def tasks(self, selection: str | list[str] = "all") -> list[dict[str, Any]]:
        return load_tasks(self.dir, selection)


def load_tasks(pair_dir: Path, selection: str | list[str] = "all") -> list[dict[str, Any]]:
    tasks: list[dict[str, Any]] = []
    for path in sorted((pair_dir / "tasks").glob("*.yaml")):
        kind = path.stem  # read / write
        for item in yaml.safe_load(path.read_text()) or []:
            tasks.append({"kind": kind, **item})
    if selection == "all":
        return tasks
    wanted = selection.split(",") if isinstance(selection, str) else selection
    chosen = [
        t for t in tasks if any(w in (t["id"], t["kind"]) or t["id"].startswith(w) for w in wanted)
    ]
    if not chosen:
        raise ValueError(f"no tasks match {selection!r}")
    return chosen


def render_env(templates: dict[str, Any] | None, credentials: dict[str, str]) -> dict[str, str]:
    """Fill `{token}`-style templates from pair.yaml with the env's credentials.

    Variables that come out empty are left out, so an optional setting (a browser path,
    say) falls back to the tool's default instead of being set to "".
    """
    filled = {k: str(v).format_map(credentials) for k, v in (templates or {}).items()}
    return {k: v for k, v in filled.items() if v != ""}
