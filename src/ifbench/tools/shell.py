"""A shell tool for CLI arms.

Runs commands on the host with a restricted environment: only an allowlist of
programs, a temporary working directory, and the credentials the arm grants.
"""

from __future__ import annotations

import asyncio
import os
import shlex
import tempfile

from inspect_ai.tool import Tool, ToolError, tool

DEFAULT_ALLOWED = frozenset(
    {
        "gh", "git", "jq", "echo", "cat", "head", "tail", "grep", "sort", "uniq", "wc",
        "cut", "tr", "sed", "awk", "ls", "mkdir", "printf", "base64", "date", "true", "test",
        "[", "xargs", "tee", "cd", "pwd", "env", "basename", "dirname",
    }
)  # fmt: skip

EXIT_MARKER = "[exit code: "
_SPLIT = ("|", "||", "&&", ";", "&", "(", ")", "$(", "`")


def first_words(command: str) -> list[str]:
    """Return the program name of every simple command in a shell line."""
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        tokens = list(lexer)
    except ValueError as exc:
        raise ToolError(f"could not parse command: {exc}") from exc
    programs, expect = [], True
    for tok in tokens:
        if tok in _SPLIT or set(tok) <= set("|&;()"):
            expect = True
            continue
        if expect:
            if "=" in tok and not tok.startswith("=") and tok.split("=", 1)[0].isidentifier():
                continue  # VAR=value prefix
            programs.append(os.path.basename(tok))
            expect = False
    # command substitution: look for $( ... ) and backticks
    for inner in _substitutions(command):
        programs.extend(first_words(inner))
    return programs


def _substitutions(command: str) -> list[str]:
    out, i = [], 0
    while (start := command.find("$(", i)) != -1:
        depth, j = 1, start + 2
        while j < len(command) and depth:
            depth += {"(": 1, ")": -1}.get(command[j], 0)
            j += 1
        out.append(command[start + 2 : j - 1])
        i = j
    return out


def simple_commands(command: str) -> list[list[str]]:
    """Split a shell line into the token lists of its simple commands."""
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        tokens = list(lexer)
    except ValueError as exc:
        raise ToolError(f"could not parse command: {exc}") from exc
    out: list[list[str]] = [[]]
    for tok in tokens:
        if tok in _SPLIT or set(tok) <= set("|&;()"):
            out.append([])
        elif out[-1] or not ("=" in tok and tok.split("=", 1)[0].isidentifier()):
            out[-1].append(tok)
    for inner in _substitutions(command):
        out.extend(simple_commands(inner))
    return [c for c in out if c]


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
    blocked = [p for p in first_words(command) if p not in allowed]
    if blocked:
        raise ToolError(
            f"command(s) not allowed in this benchmark: {', '.join(sorted(set(blocked)))}. "
            f"Allowed: {', '.join(sorted(allowed))}"
        )


def make_shell(
    env: dict[str, str] | None = None,
    allowed: frozenset[str] = DEFAULT_ALLOWED,
    timeout: int = 60,
    max_output: int = 30_000,
    home: str | None = None,
    subcommands: dict[str, list[str]] | None = None,
) -> Tool:
    """Build the shell tool for an arm. `env` holds the only credentials it can see.

    Each call runs in a fresh temporary HOME, unless `home` is given: then every call
    shares it (for CLIs that keep state between calls, like a browser daemon).
    """

    base_env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "LANG": "C.UTF-8",
        "GH_PROMPT_DISABLED": "1",
        "GH_NO_UPDATE_NOTIFIER": "1",
        "NO_COLOR": "1",
        "PAGER": "cat",
        "GH_PAGER": "cat",
    }

    @tool(name="shell")
    def shell() -> Tool:
        async def execute(command: str) -> str:
            """Run a shell command and return its output.

            Args:
                command: The command line to run with bash.

            Returns:
                Combined stdout and stderr. A non-zero exit is reported at the end.
            """
            check_allowed(command, allowed)
            if subcommands:
                check_subcommands(command, subcommands)
            with tempfile.TemporaryDirectory(prefix="ifbench-") as scratch:
                workdir = home or scratch
                proc = await asyncio.create_subprocess_exec(
                    "bash",
                    "-c",
                    command,
                    cwd=workdir,
                    env={**base_env, "HOME": workdir, **(env or {})},
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.STDOUT,
                )
                try:
                    out, _ = await asyncio.wait_for(proc.communicate(), timeout)
                except TimeoutError as exc:
                    proc.kill()
                    raise ToolError(f"command timed out after {timeout}s") from exc
            text = out.decode(errors="replace")
            if len(text) > max_output:
                text = text[:max_output] + f"\n[output truncated at {max_output} characters]"
            if proc.returncode:
                text += f"\n{EXIT_MARKER}{proc.returncode}]"
            return text or "(no output)"

        return execute

    return shell()
