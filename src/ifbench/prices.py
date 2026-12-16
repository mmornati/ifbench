"""Dollar cost of a run from its token counts and the dated price table."""

from __future__ import annotations

import os
from functools import cache
from pathlib import Path
from typing import Any

import yaml

DEFAULT_TABLE = Path(__file__).with_name("prices.yaml")
PRICES_ENV = "IFBENCH_PRICES"


@cache
def load_prices(path: str | None = None) -> dict[str, dict[str, Any]]:
    table = Path(path or os.environ.get(PRICES_ENV) or DEFAULT_TABLE)
    return yaml.safe_load(table.read_text()) or {}


def model_key(model: str) -> str:
    """`anthropic/claude-sonnet-5-5` -> `claude-sonnet-5-5`; also strips openrouter prefixes."""
    return model.rsplit("/", 1)[-1]


def price_for(model: str) -> dict[str, Any] | None:
    return load_prices().get(model_key(model))


def cost_usd(
    model: str,
    input_tokens: int,
    output_tokens: int,
    cache_read_tokens: int = 0,
    cache_write_tokens: int = 0,
) -> float | None:
    """Cost in dollars, or None when the model has no price entry.

    `input_tokens` are the uncached input tokens, as Inspect reports them.
    Reasoning tokens are billed as output and are already inside `output_tokens`.
    """
    p = price_for(model)
    if p is None:
        return None
    per = 1_000_000
    total = input_tokens * p["input"] + output_tokens * p["output"]
    total += cache_read_tokens * p.get("cache_read", p["input"])
    total += cache_write_tokens * p.get("cache_write", p["input"])
    return round(total / per, 6)
