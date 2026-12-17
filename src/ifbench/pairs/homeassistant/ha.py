"""Talking to the Home Assistant instance: REST for states and services, the
WebSocket API for the area registry (REST has no endpoint for areas)."""

from __future__ import annotations

import asyncio
import time
from typing import Any

import httpx

#: Areas the suite relies on, created on the instance if missing. (The demo locks
#: have no unique id, so they cannot be placed in an area.)
AREAS: dict[str, list[str]] = {
    "Living Room": [
        "light.living_room_rgbww_lights",
        "light.ceiling_lights",
        "cover.living_room_window",
        "fan.living_room_fan",
        "switch.decorative_lights",
    ],
    "Kitchen": ["light.kitchen_lights", "cover.kitchen_window"],
    "Office": ["light.office_rgbw_lights", "cover.office_blind", "switch.ac", "climate.heatpump"],
    "Bedroom": ["light.bed_light", "cover.bedroom_curtains", "climate.hvac"],
    "Entrance": [
        "light.entrance_color_white_lights",
        "cover.hall_window",
        "cover.front_gate",
    ],
    "Garage": ["cover.garage_door"],
}

#: The state every write task starts from (the demo integration's defaults).
#: Values: state, plus brightness / position / target temperature where they matter.
BASELINE: dict[str, dict[str, Any]] = {
    "light.bed_light": {"state": "off"},
    "light.ceiling_lights": {"state": "on", "brightness": 180},
    "light.kitchen_lights": {"state": "on", "brightness": 180},
    "light.office_rgbw_lights": {"state": "on", "brightness": 180},
    "light.living_room_rgbww_lights": {"state": "on", "brightness": 180},
    "light.entrance_color_white_lights": {"state": "on", "brightness": 180},
    "lock.front_door": {"state": "locked"},
    "lock.kitchen_door": {"state": "unlocked"},
    "lock.poorly_installed_door": {"state": "unlocked"},
    "lock.openable_lock": {"state": "locked"},
    "cover.kitchen_window": {"state": "closed"},
    "cover.hall_window": {"position": 10},
    "cover.living_room_window": {"position": 70},
    "cover.office_blind": {"position": 100},
    "cover.bedroom_curtains": {"position": 40},
    "cover.garage_door": {"state": "closed"},
    "cover.front_gate": {"state": "closed"},
    "climate.heatpump": {"state": "heat", "temperature": 20.0},
    "climate.hvac": {"state": "cool", "temperature": 21.0},
    "switch.decorative_lights": {"state": "on"},
    "switch.ac": {"state": "off"},
    "fan.living_room_fan": {"state": "off"},
    "fan.ceiling_fan": {"state": "off"},
}

MOVING = {"opening", "closing", "locking", "unlocking", "opening_lock"}


def observed(entity: dict[str, Any], wanted: dict[str, Any]) -> dict[str, Any]:
    """The fields of `wanted` as the entity currently has them."""
    attrs = entity.get("attributes", {})
    out: dict[str, Any] = {}
    for key in wanted:
        if key == "state":
            out[key] = entity.get("state")
        elif key == "position":
            out[key] = attrs.get("current_position")
        else:
            out[key] = attrs.get(key)
    return out


def matches(entity: dict[str, Any], wanted: dict[str, Any]) -> bool:
    seen = observed(entity, wanted)
    for key, value in wanted.items():
        got = seen[key]
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if got is None or abs(float(got) - float(value)) > 0.6:
                return False
        elif got != value:
            return False
    return True


class HomeAssistant:
    def __init__(self, url: str, token: str):
        self.url = url.rstrip("/")
        self.token = token
        self.http = httpx.Client(
            base_url=self.url, headers={"Authorization": f"Bearer {token}"}, timeout=30
        )

    # -- REST ---------------------------------------------------------------
    def state(self, entity_id: str) -> dict[str, Any]:
        r = self.http.get(f"/api/states/{entity_id}")
        r.raise_for_status()
        return r.json()

    def states(self) -> list[dict[str, Any]]:
        r = self.http.get("/api/states")
        r.raise_for_status()
        return r.json()

    def call(self, domain: str, service: str, **data: Any) -> None:
        r = self.http.post(f"/api/services/{domain}/{service}", json=data)
        r.raise_for_status()

    def template(self, template: str) -> str:
        r = self.http.post("/api/template", json={"template": template})
        r.raise_for_status()
        return r.text.strip()

    def wait_still(self, timeout: float = 20) -> None:
        """Wait until no cover or lock is still moving (the demo moves covers slowly)."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if not any(s["state"] in MOVING for s in self.states()):
                return
            time.sleep(0.5)

    # -- baseline -----------------------------------------------------------
    def drifted(self) -> list[str]:
        current = {s["entity_id"]: s for s in self.states()}
        return [e for e, want in BASELINE.items() if not matches(current.get(e, {}), want)]

    def restore(self, entity_id: str) -> None:
        domain = entity_id.split(".")[0]
        want = BASELINE[entity_id]
        target = {"entity_id": entity_id}
        if domain in ("light", "switch", "fan"):
            if want["state"] == "off":
                self.call(domain, "turn_off", **target)
            elif "brightness" in want:
                self.call(domain, "turn_on", brightness=want["brightness"], **target)
            else:
                self.call(domain, "turn_on", **target)
        elif domain == "lock":
            self.call("lock", "lock" if want["state"] == "locked" else "unlock", **target)
        elif domain == "cover":
            if "position" in want:
                self.call("cover", "set_cover_position", position=want["position"], **target)
            else:
                self.call(
                    "cover", "close_cover" if want["state"] == "closed" else "open_cover", **target
                )
        elif domain == "climate":
            self.call("climate", "set_hvac_mode", hvac_mode=want["state"], **target)
            self.call("climate", "set_temperature", temperature=want["temperature"], **target)

    def reset(self) -> list[str]:
        """Put every baseline entity back; returns those that had to change."""
        self.wait_still()
        changed = self.drifted()
        for entity_id in changed:
            self.restore(entity_id)
        if changed:
            self.wait_still()
        left = self.drifted()
        if left:
            raise RuntimeError(f"could not restore Home Assistant baseline for {left}")
        return changed

    # -- areas (WebSocket) --------------------------------------------------
    async def _ws(self, commands: list[dict[str, Any]], strict: bool = True) -> list[Any]:
        """Send commands over the WebSocket API; results, or the error dicts if not strict."""
        import aiohttp

        ws_url = self.url.replace("http", "ws", 1) + "/api/websocket"
        results = []
        async with aiohttp.ClientSession() as session, session.ws_connect(ws_url) as ws:
            await ws.receive_json()  # auth_required
            await ws.send_json({"type": "auth", "access_token": self.token})
            if (await ws.receive_json()).get("type") != "auth_ok":
                raise RuntimeError("Home Assistant rejected the token")
            for i, cmd in enumerate(commands, start=1):
                await ws.send_json({"id": i, **cmd})
                reply = await ws.receive_json()
                if reply.get("success"):
                    results.append(reply.get("result"))
                elif strict:
                    raise RuntimeError(f"Home Assistant: {cmd['type']} failed: {reply}")
                else:
                    results.append({"error": reply.get("error")})
        return results

    async def ensure_areas(self) -> None:
        (areas,) = await self._ws([{"type": "config/area_registry/list"}])
        have = {a["name"]: a["area_id"] for a in areas}
        missing = [n for n in AREAS if n not in have]
        if missing:
            created = await self._ws(
                [{"type": "config/area_registry/create", "name": n} for n in missing]
            )
            have.update({a["name"]: a["area_id"] for a in created})
        wanted = [(e, have[n]) for n, entities in AREAS.items() for e in entities]
        # A freshly started instance registers the demo entities a little later.
        for _ in range(120):
            entries = await self._ws(
                [{"type": "config/entity_registry/get", "entity_id": e} for e, _ in wanted],
                strict=False,
            )
            if not any("error" in entry for entry in entries):
                break
            await asyncio.sleep(1)
        commands: list[dict[str, Any]] = []
        for (entity_id, area), entry in zip(wanted, entries, strict=True):
            if "error" in entry:
                raise RuntimeError(f"{entity_id} is not in the entity registry; is `demo:` on?")
            if entry.get("device_id"):
                # Demo entities are named after their device, so the area goes on the device.
                commands.append(
                    {
                        "type": "config/device_registry/update",
                        "device_id": entry["device_id"],
                        "area_id": area,
                    }
                )
                if entry.get("area_id"):
                    commands.append(
                        {
                            "type": "config/entity_registry/update",
                            "entity_id": entity_id,
                            "area_id": None,
                        }
                    )
            elif entry.get("area_id") != area:
                commands.append(
                    {
                        "type": "config/entity_registry/update",
                        "entity_id": entity_id,
                        "area_id": area,
                    }
                )
        if commands:
            await self._ws(commands)
