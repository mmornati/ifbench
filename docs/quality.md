# Reasoning quality

Success and tokens say *whether* an arm works. The quality analysis says *how the model got there*: did it invent flags, misuse schemas, retry blindly, or slip back to the shell?

```bash
ifbench quality runs/*.jsonl --out runs/quality.jsonl                            # static checks
ifbench quality runs/*.jsonl --out runs/quality.jsonl --judge openai/gpt-6-luna  # + LLM judge on failed runs
```

## What is measured

- **Static checks** replay every recorded call against a snapshot of the real interface: `gh` subcommands, flags and `--json` fields (`quality/data/gh_spec.json`), MCP tool names and input schemas (`pairs/<pair>/mcp_tools.json`), and SQL identifiers for Postgres. Categories: `invented_command`, `invented_flag`, `invented_json_field`, `invented_tool`, `unknown_param`, `missing_param`, `schema_error`, `unknown_identifier`. *Silent* errors are the ones the interface accepted anyway.
- **Runtime errors** no static check explains are sorted into `usage`, `auth`, `not_found`, `validation`, `sql_syntax`, `rate_limit`, `timeout`, `other`.
- **Behaviour**: retries after a failure, repeated identical calls, recovery from a failure, and drift (an MCP arm reaching the service through the shell).
- **Thinking**: reasoning text is kept when the model or CLI returns it (clipped; full text stays in the logs).
- **Judge** (optional): an LLM labels failed runs with a fixed set (`wrong_tool`, `invented_capability`, `bad_arguments`, `misread_output`, `incomplete`, `over_exploration`, `ignored_error`, `wrong_target`). It never sees the arm name. Pick a judge from a different vendor than the model under test.

## Keeping snapshots current

```bash
uv run python scripts/gen_gh_spec.py            # after upgrading gh
uv run python scripts/snapshot_mcp_tools.py     # after upgrading an MCP server
```

Commit the snapshots with the runs they scored.
