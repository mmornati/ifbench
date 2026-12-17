import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "redact_records", Path(__file__).parent.parent / "scripts" / "redact_records.py"
)
redact_records = importlib.util.module_from_spec(spec)
spec.loader.exec_module(redact_records)


def test_redact_keeps_numbers_and_drops_text():
    record = {
        "pair": "garmin",
        "arm": "cli",
        "task_id": "gc-r02",
        "success": True,
        "total_tokens": 1200,
        "cost_usd": 0.01,
        "answer": "Your resting heart rate was 44 bpm.",
        "transcript": "runs/transcripts/x.jsonl",
        "thinking": ["secret"],
        "error": "boom",
        "calls": [
            {"tool": "Bash", "arguments": {"command": "gccli health rhr"}, "failed": False,
             "error": "e", "result_chars": 42, "shell_command": "gccli health rhr"}
        ],
        "checks": [{"name": "answer_number", "passed": True, "detail": "expected 44"}],
        "quality": {"findings": [{"detail": "text"}], "counts": {"retry": 1}, "retries": 1},
    }  # fmt: skip
    out = redact_records.redact(record)
    assert out["redacted"] is True
    assert out["total_tokens"] == 1200 and out["success"] is True
    assert out["calls"] == [{"tool": "Bash", "failed": False, "result_chars": 42}]
    assert out["checks"] == [{"name": "answer_number", "passed": True}]
    assert out["quality"] == {"retries": 1, "counts": {"retry": 1}}
    text = str(out)
    for leaked in ("44 bpm", "gccli", "secret", "boom", "expected 44", "transcripts"):
        assert leaked not in text
