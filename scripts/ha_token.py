"""Mint a long-lived access token for a local Home Assistant user (no browser).

    uv run python scripts/ha_token.py URL USER PASSWORD > token

Logs in through the login flow, then asks for a long-lived token over the
WebSocket API. Prints only the token, on stdout.
"""

from __future__ import annotations

import asyncio
import sys

import aiohttp


async def mint(url: str, user: str, password: str) -> str:
    client = f"{url}/"
    async with aiohttp.ClientSession() as s:
        r = await s.post(
            f"{url}/auth/login_flow",
            json={"client_id": client, "handler": ["homeassistant", None], "redirect_uri": client},
        )
        flow = await r.json()
        r = await s.post(
            f"{url}/auth/login_flow/{flow['flow_id']}",
            json={"client_id": client, "username": user, "password": password},
        )
        result = await r.json()
        if "result" not in result:
            raise SystemExit(f"login failed: {result.get('errors') or result.get('type')}")
        r = await s.post(
            f"{url}/auth/token",
            data={
                "grant_type": "authorization_code",
                "code": result["result"],
                "client_id": client,
            },
        )
        access = (await r.json())["access_token"]
        async with s.ws_connect(f"{url}/api/websocket") as ws:
            await ws.receive_json()
            await ws.send_json({"type": "auth", "access_token": access})
            await ws.receive_json()
            await ws.send_json(
                {
                    "id": 1,
                    "type": "auth/long_lived_access_token",
                    "client_name": "ifbench",
                    "lifespan": 3650,
                }
            )
            return (await ws.receive_json())["result"]


if __name__ == "__main__":
    url, user, password = sys.argv[1].rstrip("/"), sys.argv[2], sys.argv[3]
    print(asyncio.run(mint(url, user, password)))
