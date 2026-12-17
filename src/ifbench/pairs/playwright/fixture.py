"""A Playwright task's fixture: its own tenant of the Acme Supply app."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass

from .data import PASSWORD, USER


@dataclass
class WebFixture:
    tenant: str
    url: str  # the tenant's home page, e.g. http://127.0.0.1:43123/t/1a2b3c4d

    def render(self, template: str) -> str:
        return template.format_map({"url": self.url, "user": USER, "password": PASSWORD})

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @classmethod
    def from_json(cls, raw: str) -> WebFixture:
        return cls(**json.loads(raw))
