"""Validate `gh` command lines against a snapshot of gh's command tree."""

from __future__ import annotations

import json
import os
import shlex
from functools import cache
from pathlib import Path
from typing import Any

SPEC_PATH = Path(__file__).parent / "data" / "gh_spec.json"
GLOBAL_FLAGS = {"--help": False, "-h": False, "--version": False}
_SEPARATORS = {"|", "||", "&&", ";", "&", "(", ")", "\n"}


@cache
def load_spec(path: str | None = None) -> dict[str, Any]:
    return json.loads(Path(path or os.environ.get("IFBENCH_GH_SPEC", SPEC_PATH)).read_text())


def gh_invocations(command: str) -> list[list[str]]:
    """Argument lists of every `gh` call in a shell line (pipes, &&, $(...) included).

    The lexer splits `$(` into `$` and `(`, so a substitution starts a new command.
    """
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        tokens = list(lexer)
    except ValueError:
        return []
    calls: list[list[str]] = []
    current: list[str] | None = None
    expect = True
    for tok in tokens:
        if tok in _SEPARATORS or set(tok) <= set("|&;()"):
            current, expect = None, True
            continue
        if expect:
            if "=" in tok and not tok.startswith("=") and tok.split("=", 1)[0].isidentifier():
                continue
            expect = False
            if os.path.basename(tok.lstrip("`")) == "gh":
                current = []
                calls.append(current)
            continue
        if current is not None:
            current.append(tok.rstrip("`"))
    return calls


def _flag(node: dict[str, Any], name: str) -> bool | None:
    flags = {**GLOBAL_FLAGS, **node.get("flags", {})}
    return flags.get(name)


def check_gh_args(args: list[str], spec: dict[str, Any] | None = None) -> list[dict[str, str]]:
    """Findings for one gh invocation: invented commands, flags and JSON fields."""
    spec = spec or load_spec()
    node = spec["root"]
    path = ["gh"]
    findings: list[dict[str, str]] = []
    i = 0
    while i < len(args):
        arg = args[i]
        if node.get("open"):
            break  # extensions, aliases: not modelled
        if arg == "--":
            break
        if arg.startswith("-") and arg != "-":
            name, eq, value = arg.partition("=")
            if not name.startswith("--") and len(name) > 2:
                name, value, eq = name[:2], name[2:], "="  # -L50 / -sopen
            takes = _flag(node, name)
            if takes is None:
                findings.append({"category": "invented_flag", "detail": f"{' '.join(path)} {name}"})
            elif takes and not eq:
                value = args[i + 1] if i + 1 < len(args) else ""
                i += 1
            if name == "--json" and node.get("json_fields") and value:
                for field in value.split(","):
                    field = field.strip()
                    if field and field not in node["json_fields"]:
                        findings.append(
                            {
                                "category": "invented_json_field",
                                "detail": f"{' '.join(path)} --json {field}",
                            }
                        )
            i += 1
            continue
        commands = node.get("commands")
        if commands:
            if arg in commands:
                node = commands[arg]
                path.append(arg)
            else:
                findings.append(
                    {"category": "invented_command", "detail": f"{' '.join(path)} {arg}"}
                )
                break
        i += 1
    return findings


def check_shell(command: str, spec: dict[str, Any] | None = None) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    for args in gh_invocations(command):
        findings.extend(check_gh_args(args, spec))
    return findings
