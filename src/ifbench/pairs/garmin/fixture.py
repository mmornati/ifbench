"""A Garmin task's fixture: the fixed dates every prompt and reference value uses.

The account is real and keeps changing, so tasks never say "today": they name
yesterday's date (a complete day) and windows ending on it, frozen when the
evaluation starts.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import date, timedelta


@dataclass(frozen=True)
class GarminFixture:
    date: str  # YYYY-MM-DD, the reference day
    start7: str  # 7-day window ending on `date`
    start30: str  # 30-day window ending on `date`

    @classmethod
    def for_day(cls, day: date) -> GarminFixture:
        return cls(
            date=day.isoformat(),
            start7=(day - timedelta(days=6)).isoformat(),
            start30=(day - timedelta(days=29)).isoformat(),
        )

    def render(self, template: str) -> str:
        return template.format_map(asdict(self))

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @classmethod
    def from_json(cls, raw: str) -> GarminFixture:
        return cls(**json.loads(raw))
