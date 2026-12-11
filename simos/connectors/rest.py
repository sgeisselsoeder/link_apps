"""SIMOS-Konnektor Variante A: REST."""
from __future__ import annotations

from typing import Any

import httpx

from common.config import app_url
from common.http import shared_client

from . import ChannelError


async def _call(method: str, app: str, path: str, json: Any = None, params: dict | None = None) -> Any:
    try:
        r = await shared_client().request(method, app_url(app) + path, json=json, params=params, timeout=30)
    except httpx.HTTPError as exc:
        raise ChannelError("unavailable", f"{type(exc).__name__}: {exc}")
    if r.status_code >= 400:
        try:
            body = r.json()
            raise ChannelError(body.get("error", str(r.status_code)), body.get("message") or str(body.get("detail")))
        except ValueError:
            raise ChannelError(str(r.status_code), r.text[:300])
    return r.json()


class RestConnector:
    channel = "rest"

    # >>> feature: get_state
    async def get_state(self) -> dict:
        return await _call("GET", "sisit", "/api/state", params={"events": "false"})
    # <<< feature: get_state

    # >>> feature: get_plant
    async def get_plant(self) -> dict:
        return await _call("GET", "sisit", "/api/plant")
    # <<< feature: get_plant

    # >>> feature: set_param
    async def set_param(self, component_id: str, param: str, value: float) -> dict:
        return await _call("PUT", "sisit", f"/api/components/{component_id}/params/{param}", {"value": value})
    # <<< feature: set_param

    # >>> feature: component_command
    async def command(self, component_id: str, command: str) -> dict:
        return await _call("POST", "sisit", f"/api/components/{component_id}/command", {"command": command})
    # <<< feature: component_command

    # >>> feature: fault
    async def inject_fault(self, component_id: str, reason: str = "manual") -> dict:
        return await _call("POST", "sisit", f"/api/components/{component_id}/fault", {"reason": reason})

    async def clear_fault(self, component_id: str) -> dict:
        return await _call("DELETE", "sisit", f"/api/components/{component_id}/fault")
    # <<< feature: fault

    # >>> feature: sim_control
    async def sim_control(self, action: str, seconds: float = 60.0, speed: float = 10.0) -> dict:
        if action == "step":
            return await _call("POST", "sisit", "/api/sim/step", {"seconds": seconds})
        if action == "speed":
            return await _call("PUT", "sisit", "/api/sim/speed", {"speed": speed})
        if action not in ("start", "stop", "reset"):
            raise ChannelError("invalid", f"unknown action '{action}'")
        return await _call("POST", "sisit", f"/api/sim/{action}")
    # <<< feature: sim_control

    # >>> feature: emergency_stop
    async def emergency_stop(self, reason: str = "operator") -> dict:
        return await _call("POST", "sisit", "/api/emergency-stop", {"reason": reason})
    # <<< feature: emergency_stop

    # >>> feature: asset_check
    async def asset_check(self, asset_id: str, duration_s: float = 600.0, load: float = 1.0) -> dict:
        asset = await _call("GET", "siproms", f"/api/assets/{asset_id}")
        inputs = {"inflow": load} if asset["asset_type"] == "tank" else {"load": load}
        return await _call("POST", "siproms", f"/api/assets/{asset_id}/simulate",
                           {"duration_s": duration_s, "inputs": inputs, "summary_only": True})
    # <<< feature: asset_check
