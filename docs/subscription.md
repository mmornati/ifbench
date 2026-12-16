# Subscription track

No API key? Run the benchmark on the subscription you already pay for. `ifbench native` drives the vendor CLIs headless, one fresh session per task, with the arm's interface and nothing else.

| CLI | Sign in | Run |
| --- | --- | --- |
| Claude Code | `claude` | `ifbench native --cli claude-code` |
| Codex CLI | `codex login` | `ifbench native --cli codex` |
| Antigravity CLI | `agy` | `ifbench native --cli antigravity` |

```bash
ifbench native --cli claude-code --pair postgres --arms all
ifbench native --cli codex --pair github --arms cli,mcp-full --tasks read --reps 3
ifbench native --cli antigravity --arms cli,mcp-scoped --model gemini-3.5-flash
ifbench summary runs/native-*.jsonl
```

Records are written as each run finishes, so an interrupted run keeps what it did.

## How each CLI is boxed in

- Built-in file and web tools are off; the arm's interface is the only way to the service.
- MCP arms get a generated MCP config with only the pair's server (Claude Code `--strict-mcp-config`, Codex `CODEX_HOME`, Antigravity `.agents/mcp_config.json`).
- CLI arms get a shell restricted to the pair's CLI; the credential lives only in that shell's environment.
- Project and user settings are not loaded, so your own MCP servers and hooks stay out.

## Read this before publishing numbers

- Cost is the API-equivalent price of the reported tokens, not what the subscription bills.
- Each CLI adds its own system prompt and tools: compare arms within one CLI, never Claude Code against Codex.
- Antigravity returns token counts but no thinking text.
- Vendor terms on scripted use of subscriptions change; check them before running in CI, and never put a personal sign-in in a public CI runner.
- The harnesses are tested against recorded-format event streams (`tests/fake_cli.py`). If a CLI changes its JSON events, open an issue with a sample.
