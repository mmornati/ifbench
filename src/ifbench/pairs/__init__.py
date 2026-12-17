"""Service pairs: one service reachable through an MCP server and through a CLI."""

from __future__ import annotations

from importlib import import_module

from .base import CheckResult, Pair, PairEnv, load_tasks, render_env

PAIR_NAMES = ("github", "postgres", "playwright", "homeassistant", "garmin")


def get_pair(name: str) -> Pair:
    if name not in PAIR_NAMES:
        raise ValueError(f"unknown pair {name!r}; available: {', '.join(PAIR_NAMES)}")
    return import_module(f".{name}", __name__).PAIR


__all__ = ["PAIR_NAMES", "CheckResult", "Pair", "PairEnv", "get_pair", "load_tasks", "render_env"]
