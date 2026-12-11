"""SIMOS-Konnektor Variante B: MCP (je Aufruf eine kurze, zustandslose Sitzung)."""
from __future__ import annotations

from typing import Any

from common.config import app_url
from common.mcp_util import MCPCallError, mcp_call

from . import ChannelError


async def _tool(app: str, name: str, args: dict | None = None) -> Any:
    try:
        return await mcp_call(app_url(app), name, args or {})
    except MCPCallError as exc:
        raise ChannelError(exc.code, exc.message)
    except Exception as exc:  # Verbindungsfehler etc.
        raise ChannelError("unavailable", f"{type(exc).__name__}: {exc}")


class McpConnector:
    channel = "mcp"

    # >>> feature: get_state
    async def get_state(self) -> dict:
        return await _tool("sisit", "get_state")
    # <<< feature: get_state

    # >>> feature: get_plant
    async def get_plant(self) -> dict:
        return await _tool("sisit", "get_plant")
    # <<< feature: get_plant

    # >>> feature: set_param
    async def set_param(self, component_id: str, param: str, value: float) -> dict:
        return await _tool("sisit", "set_parameter", {"component_id": component_id, "param": param, "value": value})
    # <<< feature: set_param

    # >>> feature: component_command
    async def command(self, component_id: str, command: str) -> dict:
        return await _tool("sisit", "command_component", {"component_id": component_id, "command": command})
    # <<< feature: component_command

    # >>> feature: fault
    async def inject_fault(self, component_id: str, reason: str = "manual") -> dict:
        return await _tool("sisit", "inject_fault", {"component_id": component_id, "reason": reason})

    async def clear_fault(self, component_id: str) -> dict:
        return await _tool("sisit", "clear_fault", {"component_id": component_id})
    # <<< feature: fault

    # >>> feature: sim_control
    async def sim_control(self, action: str, seconds: float = 60.0, speed: float = 10.0) -> dict:
        return await _tool("sisit", "control_simulation", {"action": action, "seconds": seconds, "speed": speed})
    # <<< feature: sim_control

    # >>> feature: emergency_stop
    async def emergency_stop(self, reason: str = "operator") -> dict:
        return await _tool("sisit", "emergency_stop", {"reason": reason})
    # <<< feature: emergency_stop

    # >>> feature: asset_check
    async def asset_check(self, asset_id: str, duration_s: float = 600.0, load: float = 1.0) -> dict:
        return await _tool("siproms", "simulate_asset",
                           {"asset_id": asset_id, "duration_s": duration_s, "load": load, "inflow": load})
    # <<< feature: asset_check
