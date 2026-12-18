"""A shell tool for CLI arms.

Runs commands on the host with a restricted environment: only an allowlist of
programs, a temporary working directory, and the credentials the arm grants.
"""

from __future__ import annotations

import asyncio
import os
import tempfile

from inspect_ai.tool import Tool, ToolError, tool

from .guard import (  # noqa: F401 - re-exported for callers and tests
    check_allowed,
    check_subcommands,
    first_words,
    simple_commands,
    subcommand_allowed,
)

DEFAULT_ALLOWED = frozenset(
    {
        "gh", "git", "jq", "echo", "cat", "head", "tail", "grep", "sort", "uniq", "wc",
        "cut", "tr", "sed", "awk", "ls", "mkdir", "printf", "base64", "date", "true", "test",
        "[", "xargs", "tee", "cd", "pwd", "env", "basename", "dirname",
    }
)  # fmt: skip

EXIT_MARKER = "[exit code: "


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
