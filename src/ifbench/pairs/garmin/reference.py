"""Reference values, read from Garmin Connect at scoring time.

They come straight from Garmin's API through python-garminconnect, with the
same saved tokens as the MCP server, so neither arm's own output is used as the
answer key. Each value is fetched once per evaluation.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .fixture import GarminFixture

RefFn = Callable[["Reference", GarminFixture], Any]
REFS: dict[str, RefFn] = {}


def ref(name: str) -> Callable[[RefFn], RefFn]:
    def deco(fn: RefFn) -> RefFn:
        REFS[name] = fn
        return fn

    return deco


class NoData(LookupError):
    """The account has no value for this reference (no device data that day)."""


def _need(value: Any, what: str) -> Any:
    if value is None or value == []:
        raise NoData(f"Garmin Connect has no {what}")
    return value


def _is_run(activity: dict[str, Any]) -> bool:
    return "running" in (activity.get("activityType") or {}).get("typeKey", "")


class Reference:
    def __init__(self, tokens: str):
        from garminconnect import Garmin

        self.api = Garmin()
        self.api.login(tokenstore=tokens)
        self._cache: dict[tuple[str, ...], Any] = {}

    def _memo(self, key: tuple[str, ...], fetch: Callable[[], Any]) -> Any:
        if key not in self._cache:
            self._cache[key] = fetch()
        return self._cache[key]

    def summary(self, day: str) -> dict[str, Any]:
        return self._memo(("summary", day), lambda: self.api.get_user_summary(day))

    def activities(self, start: str, end: str) -> list[dict[str, Any]]:
        """Activities from `start` to `end` inclusive, newest first."""
        return self._memo(
            ("activities", start, end), lambda: self.api.get_activities_by_date(start, end)
        )

    def value(self, name: str, fixture: GarminFixture) -> Any:
        return self._memo(("ref", name, fixture.to_json()), lambda: REFS[name](self, fixture))


@ref("steps")
def steps(r: Reference, f: GarminFixture) -> int:
    return _need(r.summary(f.date).get("totalSteps"), f"step count on {f.date}")


@ref("resting_hr")
def resting_hr(r: Reference, f: GarminFixture) -> int:
    return _need(r.summary(f.date).get("restingHeartRate"), f"resting heart rate on {f.date}")


@ref("body_battery_high")
def body_battery_high(r: Reference, f: GarminFixture) -> int:
    return _need(r.summary(f.date).get("bodyBatteryHighestValue"), "body battery high")


@ref("body_battery_low")
def body_battery_low(r: Reference, f: GarminFixture) -> int:
    return _need(r.summary(f.date).get("bodyBatteryLowestValue"), "body battery low")


@ref("sleep_seconds")
def sleep_seconds(r: Reference, f: GarminFixture) -> int:
    data = r._memo(("sleep", f.date), lambda: r.api.get_sleep_data(f.date))
    return _need((data or {}).get("dailySleepDTO", {}).get("sleepTimeSeconds"), "sleep data")


@ref("hrv_last_night")
def hrv_last_night(r: Reference, f: GarminFixture) -> int:
    data = r._memo(("hrv", f.date), lambda: r.api.get_hrv_data(f.date))
    return _need(((data or {}).get("hrvSummary") or {}).get("lastNightAvg"), "HRV data")


@ref("activities_7d")
def activities_7d(r: Reference, f: GarminFixture) -> int:
    return len(r.activities(f.start7, f.date))


@ref("run_km_30d")
def run_km_30d(r: Reference, f: GarminFixture) -> float:
    runs = [a for a in r.activities(f.start30, f.date) if _is_run(a)]
    _need(runs, f"runs between {f.start30} and {f.date}")
    return round(sum(a.get("distance") or 0 for a in runs) / 1000, 2)


@ref("latest_activity_name")
def latest_activity_name(r: Reference, f: GarminFixture) -> str:
    acts = _need(r.activities(f.start30, f.date), "activity in the last 30 days")
    return acts[0]["activityName"]


@ref("longest_activity_name")
def longest_activity_name(r: Reference, f: GarminFixture) -> str:
    acts = _need(r.activities(f.start30, f.date), "activity in the last 30 days")
    return max(acts, key=lambda a: a.get("duration") or 0)["activityName"]


@ref("longest_activity_seconds")
def longest_activity_seconds(r: Reference, f: GarminFixture) -> float:
    acts = _need(r.activities(f.start30, f.date), "activity in the last 30 days")
    return max(a.get("duration") or 0 for a in acts)


@ref("latest_run_avg_hr")
def latest_run_avg_hr(r: Reference, f: GarminFixture) -> float:
    runs = [a for a in r.activities(f.start30, f.date) if _is_run(a)]
    return _need(_need(runs, "run in the last 30 days")[0].get("averageHR"), "run heart rate")
