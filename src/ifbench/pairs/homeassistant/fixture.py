"""A Home Assistant task's fixture. All tasks share the one instance; write tasks
start from the baseline state and put it back afterwards."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass


@dataclass
class HaFixture:
    kind: str  # read / write

    def render(self, template: str) -> str:
        return template

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @classmethod
    def from_json(cls, raw: str) -> HaFixture:
        return cls(**json.loads(raw))
