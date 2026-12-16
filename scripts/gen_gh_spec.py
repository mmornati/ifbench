"""Snapshot the `gh` command tree, flags and JSON fields from `gh help`.

    python scripts/gen_gh_spec.py > src/ifbench/quality/data/gh_spec.json

The validator uses the snapshot so CI and offline analysis need no `gh`.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys

SECTION = re.compile(r"^([A-Z][A-Z ]+)$")
COMMAND = re.compile(r"^\s{2}([a-z][\w-]*):\s")
FLAG = re.compile(r"^\s+(?:(-\w),\s+)?(--[\w-]+)(?:\s+(\S+))?")
SKIP = {"help", "completion", "extension", "alias", "gpg-key", "ssh-key"}


def help_text(path: list[str]) -> str:
    env = {"NO_COLOR": "1", "PATH": os.environ.get("PATH", "")}
    out = subprocess.run(["gh", "help", *path], capture_output=True, text=True, env=env)
    return out.stdout


def parse(text: str) -> dict:
    node: dict = {"commands": [], "flags": {}, "json_fields": []}
    section = ""
    for line in text.splitlines():
        if m := SECTION.match(line):
            section = m.group(1)
            continue
        if section.endswith("COMMANDS") and (m := COMMAND.match(line)):
            node["commands"].append(m.group(1))
        elif section.endswith("FLAGS") and (m := FLAG.match(line)):
            short, long_, _ = m.groups()
            # a description starts after two spaces; a value word follows one space
            takes_value = bool(re.match(rf"^\s+(?:-\w,\s+)?{re.escape(long_)} \S", line))
            node["flags"][long_] = takes_value
            if short:
                node["flags"][short] = takes_value
        elif section == "JSON FIELDS":
            node["json_fields"] += [f.strip() for f in line.split(",") if f.strip()]
    return node


def walk(path: list[str]) -> dict:
    node = parse(help_text(path))
    children = {}
    for name in node.pop("commands"):
        if not path and name in SKIP:
            children[name] = {"flags": {}, "json_fields": [], "open": True}
            continue
        children[name] = walk([*path, name])
    if children:
        node["commands"] = children
    if not node["json_fields"]:
        node.pop("json_fields")
    return node


if __name__ == "__main__":
    version = subprocess.run(["gh", "--version"], capture_output=True, text=True).stdout
    spec = {"gh_version": version.split("\n")[0], "root": walk([])}
    json.dump(spec, sys.stdout, indent=1, sort_keys=True)
    sys.stdout.write("\n")
