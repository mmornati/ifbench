"""Where a task's data lives: the schema it works on and the pristine reference."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass


@dataclass
class PgFixture:
    schema: str
    ref: str

    def render(self, template: str) -> str:
        return template.format_map({"schema": self.schema, "ref": self.ref})

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @classmethod
    def from_json(cls, raw: str) -> PgFixture:
        return cls(**json.loads(raw))
