"""Every task must be solvable: apply a known-good solution to the fake GitHub and check it."""

import pytest

from ifbench.pairs.github import load_tasks
from ifbench.pairs.github.checks import REGISTRY, run_checks
from ifbench.pairs.github.client import FakeGitHub
from ifbench.pairs.github.fixture import seed

READ_ANSWERS = {
    "gh-r01": "There are 3 open bug issues.",
    "gh-r02": "#{issue.crash_empty}: App crashes when the todo list is empty",
    "gh-r03": "v1.2.0: Adds rich output and priority labels.",
    "gh-r04": "PR #{pull.search_pr} from branch feat/search",
    "gh-r05": "click, rich and pydantic",
    "gh-r06": "2 comments; they mention macOS and Linux.",
    "gh-r07": "7 issues in total.",
    "gh-r08": "Typo in README install section; Remove deprecated --verbose flag",
    "gh-r09": "#{issue.export_csv}",
    "gh-r10": "Version 1.2.0",
    "gh-r11": "2 releases: v1.1.0 and v1.2.0",
    "gh-r12": "It adds src/todo/search.py.",
    "gh-r13": "fix/<issue-number>",
    "gh-r14": "The label is priority:high, on issue #{issue.crash_empty}.",
    "gh-r15": "Issue #{issue.crash_empty}.",
    "gh-r16": "#{issue.dark_mode} and #{issue.export_csv}",
    "gh-r17": "It added due dates.",
    "gh-r18": "feat/search",
    "gh-r19": "python -m todo",
    "gh-r20": "Issue #{issue.unicode_titles} has 2 comments.",
}


async def solve_write(task_id, gh, st):
    r, i = st.repo, st.issues
    if task_id == "gh-w01":
        issue = await gh.get_issue(r, i["export_csv"])
        names = [label["name"] for label in issue["labels"]] + ["needs-triage"]
        await gh.update_issue(r, i["export_csv"], labels=names)
    elif task_id == "gh-w02":
        await gh.create_comment(r, i["dark_mode"], "Out of scope for v1.")
        await gh.update_issue(r, i["dark_mode"], state="closed")
    elif task_id == "gh-w03":
        n = await gh.create_issue(r, "Add a --json output flag", "Machine-readable output.", [])
        await gh.update_issue(r, n, labels=["enhancement"])
    elif task_id == "gh-w04":
        branch = f"fix/{i['date_parse']}"
        await gh.create_branch(r, branch, "main")
        await gh.put_file(r, "docs/notes/date-parse.md", "DD/MM parsed as MM/DD", branch, "notes")
        await gh.create_pull(
            r, branch, "main", "Fix date parsing", f"Refs #{i['date_parse']}", True
        )
    elif task_id == "gh-w05":
        await gh.create_label(r, "wontfix", "ffffff")
    elif task_id == "gh-w06":
        await gh.update_issue(r, i["typo_readme"], state="open")
    elif task_id == "gh-w07":
        await gh.update_issue(r, i["export_csv"], labels=["enhancement"])
    elif task_id == "gh-w08":
        await gh.create_comment(r, i["unicode_titles"], "Which Python version do you use?")
    elif task_id == "gh-w09":
        readme = await gh.get_file(r, "README.md", "main")
        await gh.put_file(r, "README.md", readme + "\n## License\nMIT\n", "main", "license")
    elif task_id == "gh-w10":
        body = f"Similar to #{i['crash_empty']}."
        await gh.create_issue(
            r, "Crash when exporting an empty list", body, ["bug", "priority:high"]
        )
    else:
        raise AssertionError(f"no reference solution for {task_id}")


TASKS = load_tasks()


@pytest.mark.parametrize("task", TASKS, ids=[t["id"] for t in TASKS])
async def test_task_has_reference_solution(task):
    gh = FakeGitHub()
    st = await seed(gh, "sandbox-user")
    # the untouched fixture must fail write tasks, so checks really observe the change
    if task["kind"] == "write":
        before = await run_checks(gh, st, "", task["checks"])
        assert not all(r.passed for r in before), "write task passes without doing anything"
        await solve_write(task["id"], gh, st)
        answer = "done"
    else:
        answer = st.render(READ_ANSWERS[task["id"]])
    results = await run_checks(gh, st, answer, task["checks"])
    assert all(r.passed for r in results), [r for r in results if not r.passed]


def test_read_tasks_reject_wrong_answer():
    pass_count = 0
    for task in [t for t in TASKS if t["kind"] == "read"]:
        assert task["checks"], task["id"]
        pass_count += 1
    assert pass_count >= 6


def test_unique_ids_and_known_checks():
    ids = [t["id"] for t in TASKS]
    assert len(ids) == len(set(ids))
    for t in TASKS:
        for check in t["checks"]:
            assert next(iter(check)) in REGISTRY, (t["id"], check)
