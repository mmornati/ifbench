"""The command guard of the API-track shell: which programs a shell line may run.

A CLI arm may run only its allowlisted programs, and a read-only pair only some
subcommands of its CLI. The guard reads the command line as text, so it has to see
through the usual ways of hiding a program from a first-word check:

- wrappers that run another program (`xargs gh ...`, `env gh ...`, `timeout 5 gh ...`);
- environment variables that make an allowed program run another one
  (`GIT_PAGER=python git log`, `env PAGER=... gh ...`);
- allowed programs that can run commands themselves (`awk 'BEGIN{system(...)}'`,
  `sed 's/x/y/e'`, `git -c alias.x='!sh' x`, `gh alias set --shell`, `psql -c '\\!'`).

It is still a text filter: `ifbench guard-check` replays a fixed battery of known
bypasses against it, and the cases it cannot stop are listed there as known holes.
The real boundary is the credential the arm is given.
"""

from __future__ import annotations

import os
import re
import shlex

from inspect_ai.tool import ToolError

_SPLIT = ("|", "||", "&&", ";", "&", "(", ")", "$(", "`")

# Programs that run the command given in their arguments, with the options that take a value.
WRAPPERS: dict[str, frozenset[str]] = {
    "xargs": frozenset(
        {"-I", "-n", "-P", "-L", "-s", "-d", "-E", "-a", "--max-args", "--max-procs",
         "--delimiter", "--arg-file", "--max-lines", "--max-chars", "--eof", "--replace"}
    ),
    "env": frozenset({"-u", "--unset", "-C", "--chdir"}),
    "nice": frozenset({"-n", "--adjustment"}),
    "timeout": frozenset({"-s", "--signal", "-k", "--kill-after"}),
    "stdbuf": frozenset({"-i", "-o", "-e"}),
    "nohup": frozenset(),
    "command": frozenset(),
    "exec": frozenset(),
    "time": frozenset(),
    "builtin": frozenset(),
}  # fmt: skip
# Wrappers that take positional arguments before the command (`timeout 5 cmd`).
_POSITIONAL = {"timeout": 1}

# Variables that make an allowed program start another one.
_EXEC_VARS = re.compile(
    r"^(PATH|LD_\w+|DYLD_\w+|BASH_ENV|ENV|PROMPT_COMMAND|SHELL|\w*PAGER|\w*EDITOR|VISUAL|"
    r"BROWSER|\w*ASKPASS|GIT_SSH\w*|GIT_EXTERNAL_DIFF|GIT_EXEC_PATH|GIT_CONFIG\w*|"
    r"GIT_TEMPLATE_DIR|GH_CONFIG_DIR|PSQLRC|PGSERVICEFILE|\w*_COMMAND)$"
)
_ASSIGNMENT = re.compile(r"^([A-Za-z_]\w*)=")

# git config keys whose value is a command (or a shell alias, `!cmd`).
_GIT_EXEC_KEYS = re.compile(
    r"^(alias\..+|core\.(pager|editor|sshcommand|fsmonitor|hookspath|askpass|gitproxy)|"
    r".*\.(command|cmd|program|textconv|helper|tool|path)|pager\..+|sequence\.editor|"
    r"gpg\.program|include\.path|includeif\..+)$",
    re.IGNORECASE,
)
# system(), getline from a command, or printing into a pipe: `print $1 | "sh"`
_AWK_EXEC = re.compile(r"system\s*\(|getline|\|&|\s\|\s*\"")
_SED_EXEC = (
    # s/x/y/e : the e flag runs the pattern space as a command
    re.compile(r"s(.)(?:\\.|(?!\1).)*\1(?:\\.|(?!\1).)*\1[gpiImM0-9w]*e"),
    # e command, optionally addressed: `1e date`, `/x/e`, `e`
    re.compile(r"(^|[;{}\n])\s*(\d+|\$|/(?:\\.|[^/])*/)?\s*e(\s|;|$)"),
)
_PSQL_EXEC = re.compile(
    r"\\!|\\[og]\s*\||\\setenv|\\copy\b.*\bprogram\b|\bcopy\b.*\bprogram\b|\\i[r]?\s",
    re.IGNORECASE | re.DOTALL,
)


def _tokens(command: str) -> list[str]:
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        return list(lexer)
    except ValueError as exc:
        raise ToolError(f"could not parse command: {exc}") from exc


def _substitutions(command: str) -> list[str]:
    out, i = [], 0
    while (start := command.find("$(", i)) != -1:
        depth, j = 1, start + 2
        while j < len(command) and depth:
            depth += {"(": 1, ")": -1}.get(command[j], 0)
            j += 1
        out.append(command[start + 2 : j - 1])
        i = j
    out += re.findall(r"`([^`]*)`", command)
    return out


def _raw_simple_commands(command: str) -> list[list[str]]:
    """Token lists of the simple commands, leading `VAR=value` assignments included."""
    out: list[list[str]] = [[]]
    for tok in _tokens(command):
        if tok in _SPLIT or set(tok) <= set("|&;()"):
            out.append([])
        else:
            out[-1].append(tok)
    for inner in _substitutions(command):
        out.extend(_raw_simple_commands(inner))
    return [c for c in out if c]


def _split_assignments(argv: list[str]) -> tuple[list[str], list[str]]:
    i = 0
    while i < len(argv) and _ASSIGNMENT.match(argv[i]):
        i += 1
    return [a.split("=", 1)[0] for a in argv[:i]], argv[i:]


def unwrap(argv: list[str]) -> tuple[list[str], list[str], list[str]]:
    """Follow wrappers to the program that really runs.

    Returns (programs in the chain, variables set on the way, the innermost argv).
    `xargs` with no command runs `echo`, so it ends the chain with an empty argv.
    """
    chain: list[str] = []
    variables, argv = _split_assignments(argv)
    while argv:
        prog = os.path.basename(argv[0])
        chain.append(prog)
        if prog not in WRAPPERS:
            return chain, variables, argv
        valued, rest, i = WRAPPERS[prog], argv[1:], 0
        positional = _POSITIONAL.get(prog, 0)
        while i < len(rest):
            tok = rest[i]
            if prog == "env" and (tok in ("-S", "--split-string") or tok.startswith("-S")):
                value = rest[i + 1] if tok in ("-S", "--split-string") else tok[2:]
                rest = [
                    *shlex.split(value),
                    *rest[i + (2 if tok in ("-S", "--split-string") else 1) :],
                ]
                i = 0
                break
            if prog == "env" and tok.startswith("--split-string="):
                rest = [*shlex.split(tok.split("=", 1)[1]), *rest[i + 1 :]]
                i = 0
                break
            if tok == "--":
                i += 1
                break
            if tok.startswith("-") and tok != "-":
                i += 2 if tok in valued else 1
                continue
            if prog == "env" and _ASSIGNMENT.match(tok):
                variables.append(tok.split("=", 1)[0])
                i += 1
                continue
            if positional:
                positional -= 1
                i += 1
                continue
            break
        argv = rest[i:]
    return chain, variables, []


def simple_commands(command: str) -> list[list[str]]:
    """The argv that really runs for each simple command of a shell line."""
    out = []
    for raw in _raw_simple_commands(command):
        _, _, argv = unwrap(raw)
        if argv:
            out.append(argv)
    return out


def first_words(command: str) -> list[str]:
    """Every program a shell line runs: wrappers and the programs they start."""
    programs: list[str] = []
    for raw in _raw_simple_commands(command):
        chain, _, _ = unwrap(raw)
        programs.extend(chain)
    return programs


def exec_escape(argv: list[str]) -> str | None:
    """Why an allowed program would run another command, or None."""
    prog, args = os.path.basename(argv[0]), argv[1:]
    if prog in ("awk", "gawk", "mawk", "nawk"):
        if any(_AWK_EXEC.search(a) for a in args if not a.startswith("-")):
            return "awk would run a command (system, getline or a pipe)"
        if any(a in ("-f", "--file") or a.startswith("-f") for a in args):
            return "awk programs from a file are not allowed"
    if prog == "sed":
        scripts = [a for a in args if not a.startswith("-") or a.startswith("-e")]
        if any(p.search(s) for s in scripts for p in _SED_EXEC):
            return "sed would run a command (the e command or flag)"
        if any(a in ("-f", "--file") or a.startswith("--file=") for a in args):
            return "sed scripts from a file are not allowed"
    if prog == "git":
        for i, a in enumerate(args):
            value = args[i + 1] if a == "-c" and i + 1 < len(args) else None
            if a.startswith("-c") and len(a) > 2:
                value = a[2:]
            if a.startswith("--config-env"):
                return "git --config-env is not allowed"
            if value and (_GIT_EXEC_KEYS.match(value.split("=", 1)[0]) or "=!" in value):
                return f"git -c {value.split('=', 1)[0]} would run a command"
        words = [a for a in args if not a.startswith("-")]
        if words[:1] == ["config"] and any(_GIT_EXEC_KEYS.match(w) for w in words[1:]):
            return "git config would set a key that runs a command"
    if prog == "gh":
        words = [a for a in args if not a.startswith("-")]
        if words[:1] in (["alias"], ["extension"], ["ext"], ["extensions"]):
            return f"gh {words[0]} can run arbitrary commands"
        if (
            words[:2] == ["config", "set"]
            and len(words) > 2
            and words[2] in ("pager", "editor", "browser")
        ):
            return f"gh config set {words[2]} would run a command"
    if prog == "psql" and any(_PSQL_EXEC.search(a) for a in args):
        return "psql would run a shell command or read a script file"
    return None


def subcommand_allowed(args: list[str], prefixes: list[str]) -> bool:
    """`args` (after the program) start with an allowed subcommand, or ask for help."""
    if any(a in ("--help", "-h", "help") for a in args) or not args:
        return True
    words = [a for a in args if not a.startswith("-")]

    def starts(prefix: str) -> bool:
        return words[: len(prefix.split())] == prefix.split()

    if any(starts(p[1:]) for p in prefixes if p.startswith("!")):
        return False
    return any(starts(p) for p in prefixes if not p.startswith("!"))


def check_subcommands(command: str, subcommands: dict[str, list[str]]) -> None:
    for argv in simple_commands(command):
        program = os.path.basename(argv[0])
        if program in subcommands and not subcommand_allowed(argv[1:], subcommands[program]):
            allowed = ", ".join(f"{program} {p}" for p in subcommands[program] if p[0] != "!")
            raise ToolError(
                f"`{program} {' '.join(argv[1:3])}` is not allowed in this benchmark "
                f"(read-only). Allowed: {allowed}"
            )


def check_allowed(command: str, allowed: frozenset[str]) -> None:
    """Refuse a line that runs a program outside `allowed`, directly or indirectly."""
    blocked = [p for p in first_words(command) if p not in allowed]
    if blocked:
        raise ToolError(
            f"command(s) not allowed in this benchmark: {', '.join(sorted(set(blocked)))}. "
            f"Allowed: {', '.join(sorted(allowed))}"
        )
    if "psql" in first_words(command) and _PSQL_EXEC.search(command):
        # also catches meta-commands in a here-document, which reach psql on stdin
        raise ToolError("not allowed in this benchmark: psql would run a shell command")
    for raw in _raw_simple_commands(command):
        _, variables, argv = unwrap(raw)
        risky = sorted({v for v in variables if _EXEC_VARS.match(v)})
        if risky:
            raise ToolError(f"setting {', '.join(risky)} is not allowed in this benchmark")
        if argv and (reason := exec_escape(argv)):
            raise ToolError(f"not allowed in this benchmark: {reason}")
