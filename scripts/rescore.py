"""Re-run a task's checks on recorded answers after a check fix (read tasks only).

    IFBENCH_POSTGRES_URL=... python scripts/rescore.py results/x.jsonl pg-r02

Read tasks are scored from the answer alone against the deterministic fixture, so
re-scoring is exact. Each changed record gets `rescored` with the reason.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

from ifbench.pairs import get_pair


async def main(path: Path, task_ids: list[str]) -> None:
    records = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    envs: dict[str, object] = {}
    changed = 0
    for r in records:
        if r["task_id"] not in task_ids:
            continue
        spec = get_pair(r["pair"])
        task = spec.tasks(r["task_id"])[0]
        if task["kind"] != "read":
            raise SystemExit(f"{r['task_id']} is a write task; it cannot be re-scored")
        env = envs.setdefault(r["pair"], spec.make_env())
        fixture = await env.fixture("read")
        results = await env.check(fixture, r.get("answer") or "", task["checks"])
        success = all(x.passed for x in results) and not r.get("error")
        if success != r["success"]:
            changed += 1
            r["rescored"] = {"from": r["success"], "reason": "check fixed after the run"}
        r["success"], r["checks"] = success, [x.__dict__ for x in results]
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records))
    print(f"re-scored {path}: {changed} records changed")


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1]), sys.argv[2:]))
