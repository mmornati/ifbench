import math

from ifbench.prices import cost_usd, model_key
from ifbench.report.summary import bootstrap_median, paired_ratio, render, wilson


def rec(arm, task, success, tokens, cost=0.01, **kw):
    base = dict(
        pair="github", model="anthropic/claude-sonnet-5-5", track="api", arm=arm,
        task_id=task, success=success, input_tokens=tokens, cache_read_tokens=0,
        output_tokens=100, first_request_input_tokens=tokens // 2, cost_usd=cost,
        turns=3, tool_calls=2, tool_errors=0, total_time=4.0, error=None, limit=None,
    )  # fmt: skip
    base.update(kw)
    return base


def test_model_key_and_cost():
    assert model_key("openrouter/anthropic/claude-sonnet-5-5") == "claude-sonnet-5-5"
    # 1M input at $2 + 1M output at $10
    assert cost_usd("anthropic/claude-sonnet-5-5", 1_000_000, 1_000_000) == 12.0
    assert cost_usd("anthropic/claude-sonnet-5-5", 0, 0, cache_read_tokens=1_000_000) == 0.1
    assert cost_usd("unknown/model", 10, 10) is None


def test_wilson_bounds():
    lo, hi = wilson(5, 10)
    assert 0.2 < lo < 0.5 < hi < 0.8
    assert wilson(0, 0) == (0.0, 0.0)


def test_bootstrap_median_contains_median():
    med, lo, hi = bootstrap_median([1, 2, 3, 4, 100])
    assert med == 3 and lo <= med <= hi
    assert math.isnan(bootstrap_median([])[0])


def test_paired_ratio_per_task():
    cli = [rec("cli", "a", True, 100), rec("cli", "b", True, 200)]
    mcp = [rec("mcp-full", "a", True, 300), rec("mcp-full", "b", True, 600)]
    key = lambda r: r["input_tokens"]  # noqa: E731
    assert paired_ratio(mcp, cli, key) == 3.0


def test_render_has_one_row_per_arm():
    records = [rec("cli", "a", True, 1000), rec("mcp-full", "a", False, 5000, error="boom")]
    text = render(records)
    assert "| `cli` | 1 |" in text and "| `mcp-full` | 1 |" in text
    assert "1 runs errored" in text
    assert text.index("`cli`") < text.index("`mcp-full`")
