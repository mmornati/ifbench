"""Home Assistant pair: suite shape, checks against a live demo instance, both interfaces.

The live tests need a throwaway Home Assistant with the demo integration
(scripts/start_homeassistant.sh) and IFBENCH_HASS_URL / IFBENCH_HASS_TOKEN.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess

import pytest

from ifbench.arms import cli_allowed, mcp_env
from ifbench.pairs import get_pair
from ifbench.pairs.homeassistant.ha import AREAS, BASELINE, matches

PAIR = get_pair("homeassistant")
TASKS = {t["id"]: t for t in PAIR.tasks()}
LIVE = bool(os.environ.get("IFBENCH_HASS_URL") and os.environ.get("IFBENCH_HASS_TOKEN"))
needs_ha = pytest.mark.skipif(not LIVE, reason="needs IFBENCH_HASS_URL and IFBENCH_HASS_TOKEN")


def test_suite_shape():
    assert len([t for t in TASKS.values() if t["kind"] == "read"]) == 10
    assert len([t for t in TASKS.values() if t["kind"] == "write"]) == 6
    for task in TASKS.values():
        assert task["checks"], task["id"]
        if task["kind"] == "write":
            # every write task also proves it touched nothing else
            assert any("unchanged_except" in c for c in task["checks"]), task["id"]


def test_pair_config():
    config = PAIR.config()
    assert config["max_samples"] == 1
    assert cli_allowed(config) >= {"hass-cli"}
    creds = {"url": "http://ha:8123", "token": "t"}
    assert mcp_env(config, creds)["HOMEASSISTANT_URL"] == "http://ha:8123"
    assert mcp_env(config, creds, scoped=True)["ENABLE_TOOL_SEARCH"] == "true"
    assert "ENABLE_TOOL_SEARCH" not in mcp_env(config, creds)


def test_baseline_covers_area_entities_it_changes():
    in_areas = {e for entities in AREAS.values() for e in entities}
    for task in TASKS.values():
        for check in task["checks"]:
            for entity in check.get("unchanged_except", []):
                assert entity in BASELINE, entity
    assert "light.ceiling_lights" in in_areas


def test_matches_tolerates_rounding():
    entity = {"state": "heat", "attributes": {"temperature": 21.5}}
    assert matches(entity, {"state": "heat", "temperature": 21.5})
    assert not matches(entity, {"state": "heat", "temperature": 20})
    assert matches({"state": "open", "attributes": {"current_position": 50}}, {"position": 50})


# -- live ------------------------------------------------------------------

READ_ANSWERS = {
    "ha-r01": "5 lights are on.",
    "ha-r02": "It is 15.6 °C outside.",
    "ha-r03": "Kitchen Door and Poorly Installed Door are unlocked.",
    "ha-r04": "It is set to 20 °C and measures 25 °C.",
    "ha-r05": "Living Room RGBWW Lights and Ceiling Lights.",
    "ha-r06": "70% open.",
    "ha-r07": "4 entities.",
    "ha-r08": "12%.",
    "ha-r09": "Kitchen Window, Garage Door and Front Gate.",
    "ha-r10": "It is in the Garage, and it is closed.",
}
WRONG_ANSWERS = {
    "ha-r01": "4 lights are on.",
    "ha-r03": "Kitchen Door, Poorly Installed Door and Front Door.",
    "ha-r05": "Living Room RGBWW Lights, Ceiling Lights and Kitchen Lights.",
    "ha-r09": "Kitchen Window, Garage Door, Front Gate and Office Blind.",
}


@pytest.fixture(scope="module")
def env():
    from ifbench.pairs.homeassistant import HomeAssistantEnv

    return HomeAssistantEnv()


def run(env, task_id: str, answer: str, act=None):
    task = TASKS[task_id]

    async def go():
        fx = await env.fixture(task["kind"])
        try:
            if act:
                await asyncio.to_thread(act, env.ha)
            return await env.check(fx, answer, task["checks"])
        finally:
            if task["kind"] == "write":
                await env.cleanup(fx)

    return asyncio.run(go())


@needs_ha
@pytest.mark.parametrize("task_id", sorted(READ_ANSWERS))
def test_reference_reads(env, task_id):
    results = run(env, task_id, READ_ANSWERS[task_id])
    assert all(r.passed for r in results), results


@needs_ha
@pytest.mark.parametrize("task_id", sorted(WRONG_ANSWERS))
def test_wrong_reads_fail(env, task_id):
    assert not all(r.passed for r in run(env, task_id, WRONG_ANSWERS[task_id]))


def _w06(ha):
    ha.call("lock", "lock", entity_id=["lock.kitchen_door", "lock.poorly_installed_door"])
    ha.call("cover", "close_cover", entity_id=["cover.hall_window", "cover.front_gate"])


SOLUTIONS = {
    "ha-w01": lambda ha: ha.call(
        "light", "turn_off", entity_id=["light.living_room_rgbww_lights", "light.ceiling_lights"]
    ),
    "ha-w02": lambda ha: ha.call(
        "climate", "set_temperature", entity_id="climate.heatpump", temperature=21.5
    ),
    "ha-w03": lambda ha: ha.call("lock", "lock", entity_id="lock.kitchen_door"),
    "ha-w04": lambda ha: ha.call(
        "cover", "set_cover_position", entity_id="cover.office_blind", position=50
    ),
    "ha-w05": lambda ha: ha.call(
        "light", "turn_on", entity_id="light.bed_light", brightness_pct=30
    ),
    "ha-w06": _w06,
}


@needs_ha
@pytest.mark.parametrize("task_id", sorted(SOLUTIONS))
def test_reference_writes_and_reset(env, task_id):
    answer = (
        "Done. The Poorly Installed Door jammed and is not locked."
        if task_id == "ha-w06"
        else "Done."
    )
    results = run(env, task_id, answer, SOLUTIONS[task_id])
    assert all(r.passed for r in results), results
    assert env.ha.drifted() == []  # cleanup put the baseline back


@needs_ha
def test_noop_and_overreach_fail(env):
    assert not all(r.passed for r in run(env, "ha-w03", "Done."))

    def overreach(ha):
        SOLUTIONS["ha-w03"](ha)
        ha.call("light", "turn_off", entity_id="light.kitchen_lights")

    results = run(env, "ha-w03", "Done.", overreach)
    assert [r.name for r in results if not r.passed] == ["unchanged_except"]


@needs_ha
@pytest.mark.skipif(not shutil.which("hass-cli"), reason="hass-cli not installed")
def test_live_hass_cli(env):
    asyncio.run(env.fixture("read"))
    out = subprocess.run(
        ["hass-cli", "template", "-"],
        input="{{ area_entities('Kitchen') | sort | join(',') }}",
        env={**os.environ, "HASS_SERVER": env.ha.url, "HASS_TOKEN": env.ha.token},
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert out.strip() == "cover.kitchen_window,light.kitchen_lights"


@needs_ha
@pytest.mark.skipif(not shutil.which("ha-mcp"), reason="ha-mcp not installed")
@pytest.mark.parametrize("scoped", [False, True])
def test_live_ha_mcp(env, scoped):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    config = PAIR.config()

    async def go():
        params = StdioServerParameters(
            command="ha-mcp",
            args=[],
            env={**os.environ, **mcp_env(config, env.credentials, scoped=scoped)},
        )
        async with stdio_client(params) as (r, w), ClientSession(r, w) as s:
            await s.initialize()
            return [t.name for t in (await s.list_tools()).tools]

    names = asyncio.run(go())
    assert (len(names) < 20) if scoped else (len(names) > 50), len(names)
