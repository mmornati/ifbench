"""Garmin pair: suite shape, fixture dates, answer parsing and checks on canned data.

Live checks need a Garmin account (see docs/pairs.md); here a fake API stands in.
"""

from __future__ import annotations

from datetime import date

import pytest

from ifbench.arms import cli_allowed, mcp_env
from ifbench.pairs import get_pair
from ifbench.pairs.garmin.checks import durations, numbers, run_checks
from ifbench.pairs.garmin.fixture import GarminFixture
from ifbench.pairs.garmin.reference import REFS, Reference

PAIR = get_pair("garmin")
TASKS = {t["id"]: t for t in PAIR.tasks()}
FX = GarminFixture.for_day(date(2026, 12, 16))


class FakeApi:
    def get_user_summary(self, day):
        return {
            "totalSteps": 12345,
            "restingHeartRate": 48,
            "bodyBatteryHighestValue": 87,
            "bodyBatteryLowestValue": 16,
        }

    def get_sleep_data(self, day):
        return {"dailySleepDTO": {"sleepTimeSeconds": 7 * 3600 + 32 * 60}}

    def get_hrv_data(self, day):
        return {"hrvSummary": {"lastNightAvg": 61}}

    def get_activities_by_date(self, start, end):
        run = {"typeKey": "running"}
        return [
            {
                "activityName": "Lyon Running",
                "activityType": run,
                "distance": 10230.0,
                "duration": 3125.0,
                "averageHR": 151.0,
            },
            {
                "activityName": "Strength",
                "activityType": {"typeKey": "strength_training"},
                "distance": 0.0,
                "duration": 2400.0,
                "averageHR": 110.0,
            },
            {
                "activityName": "Saône Trail",
                "activityType": {"typeKey": "trail_running"},
                "distance": 21480.0,
                "duration": 9010.0,
                "averageHR": 143.0,
            },
        ]


@pytest.fixture
def ref():
    r = Reference.__new__(Reference)
    r.api = FakeApi()
    r._cache = {}
    return r


ANSWERS = {
    "gc-r01": "You took 12,345 steps on 2026-12-16.",
    "gc-r02": "Your resting heart rate was 48 bpm.",
    "gc-r03": "You slept 7 h 32 min.",
    "gc-r04": "Body Battery peaked at 87 and dropped to 16.",
    "gc-r05": "3 activities between 2026-12-10 and 2026-12-16.",
    "gc-r06": "You ran 31.7 km in total.",
    "gc-r07": "Your latest activity was Lyon Running.",
    "gc-r08": "Saône Trail, 2:30:10 long.",
    "gc-r09": "Your overnight HRV averaged 61 ms.",
    "gc-r10": "Average heart rate 151 bpm on Lyon Running.",
}
WRONG = {
    "gc-r01": "You took 12,000 steps.",
    "gc-r04": "Body Battery peaked at 87 on 2026-12-16.",  # 16 only inside the date
    "gc-r06": "You ran 10.2 km.",  # only the road run
    "gc-r08": "Lyon Running, 52 minutes.",
}


def test_suite_shape():
    assert len(TASKS) == 10
    assert all(t["kind"] == "read" for t in TASKS.values())
    for t in TASKS.values():
        for check in t["checks"]:
            ((_, arg),) = check.items()
            name = arg if isinstance(arg, str) else arg["ref"]
            assert name in REFS, (t["id"], name)
        assert "{date}" in t["prompt"]


def test_fixture_windows():
    assert (FX.date, FX.start7, FX.start30) == ("2026-12-16", "2026-12-10", "2026-11-17")
    assert FX.render("from {start7} to {date}") == "from 2026-12-10 to 2026-12-16"
    assert GarminFixture.from_json(FX.to_json()) == FX


def test_numbers_ignore_dates():
    assert numbers("16 on 2026-12-16") == [16]
    assert 16 not in numbers("on 2026-12-16")


@pytest.mark.parametrize(
    "text,seconds",
    [
        ("7h 32m", 27120),
        ("7 hours and 32 minutes", 27120),
        ("7:32", 27120),
        ("452 minutes", 27120),
        ("2:30:10", 9010),
        ("7.5 hours", 27000),
    ],
)
def test_durations(text, seconds):
    assert seconds in durations(text)


@pytest.mark.parametrize("task_id", sorted(ANSWERS))
def test_reference_answers_pass(ref, task_id):
    results = run_checks(ref, FX, ANSWERS[task_id], TASKS[task_id]["checks"])
    assert all(r.passed for r in results), results


@pytest.mark.parametrize("task_id", sorted(WRONG))
def test_wrong_answers_fail(ref, task_id):
    assert not all(r.passed for r in run_checks(ref, FX, WRONG[task_id], TASKS[task_id]["checks"]))


def test_missing_data_fails_cleanly(ref):
    ref.api.get_hrv_data = lambda day: None
    (result,) = run_checks(ref, FX, "61", TASKS["gc-r09"]["checks"])
    assert not result.passed and "no reference" in result.detail


def test_pair_config():
    config = PAIR.config()
    assert cli_allowed(config) >= {"gccli"}
    creds = {"tokens": "/home/x/.garminconnect", "account": ""}
    assert mcp_env(config, creds)["GARMINTOKENS"] == "/home/x/.garminconnect"
    assert mcp_env(config, creds, scoped=True)["GARMIN_TOOL_PROFILE"] == "health,activities"


def test_env_is_read_only(monkeypatch, tmp_path):
    import asyncio

    from ifbench.pairs.garmin import GarminEnv

    monkeypatch.setenv("GARMINTOKENS", str(tmp_path))
    monkeypatch.setenv("IFBENCH_GARMIN_DATE", "2026-12-16")
    env = GarminEnv()
    assert asyncio.run(env.fixture("read")) == FX
    with pytest.raises(ValueError):
        asyncio.run(env.fixture("write"))


def test_gccli_read_only_in_the_api_shell():
    from ifbench.tools.shell import ToolError, check_subcommands

    limits = PAIR.config()["cli"]["allowed_subcommands"]
    for ok in (
        "gccli health summary 2026-12-16 --json",
        "gccli --json health sleep 2026-12-16",
        "gccli activities search --start-date 2026-12-10 --end-date 2026-12-16 | head",
        "gccli --help",
        "gccli activity delete --help",
    ):
        check_subcommands(ok, limits)
    for bad in (
        "gccli activity delete 123 --force",
        "gccli body add-weight 70",
        "gccli health sleep note 2026-12-16 'x'",
        "gccli health summary && gccli workouts delete 1",
        "echo $(gccli auth token)",
    ):
        with pytest.raises(ToolError):
            check_subcommands(bad, limits)


def test_gccli_read_only_in_claude_code(tmp_path):
    from ifbench.native.base import ArmContext
    from ifbench.native.claude_code import ClaudeCode

    ctx = ArmContext(
        arm="cli",
        pair=PAIR.config(),
        pair_dir=PAIR.dir,
        credentials={"tokens": str(tmp_path), "account": ""},
        workdir=tmp_path,
        prompt="x",
    )
    argv = ClaudeCode().invocation(ctx).argv
    assert "Bash(gccli:*)" not in argv
    assert "Bash(gccli health summary:*)" in argv
    assert "Bash(gccli health sleep note:*)" in argv[argv.index("--disallowedTools") :]


def test_other_native_clis_refuse_the_read_only_cli(tmp_path):
    from ifbench.native.base import ArmContext
    from ifbench.native.codex import Codex

    ctx = ArmContext(
        arm="cli",
        pair=PAIR.config(),
        pair_dir=PAIR.dir,
        credentials={"tokens": str(tmp_path), "account": ""},
        workdir=tmp_path,
        prompt="x",
    )
    with pytest.raises(ValueError, match="read-only"):
        Codex().invocation(ctx)


def test_mcp_write_tools_disabled_in_every_arm():
    config = PAIR.config()
    creds = {"tokens": "/t", "account": ""}
    for scoped in (False, True):
        disabled = mcp_env(config, creds, scoped=scoped)["GARMIN_DISABLED_TOOLS"].split(",")
        assert {"delete_workouts", "add_weigh_in", "upload_workout"} <= set(disabled)
        assert all(t and " " not in t for t in disabled)
