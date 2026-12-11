"""SISIT – Variante B: MCP-Server (Streamable HTTP unter /mcp).

Die Tool-Beschreibungen sind gleichzeitig die Werkzeuge des SISIT-Agenten
(Variante C), deshalb sind sie bewusst ausführlich formuliert.
"""
from __future__ import annotations

from typing import Any

from mcp.server.mcpserver import MCPServer

from common.mcp_util import tool_errors

from .core.service import PlantService


def build_mcp(svc: PlantService) -> MCPServer:
    mcp = MCPServer("sisit", instructions=(
        "SISIT ist ein einfacher Anlagensimulator. Komponenten haben IDs wie 'machine_1'. "
        "Lies zuerst get_state, wenn du IDs oder Werte nicht kennst."))

    # >>> feature: catalog
    @mcp.tool()
    @tool_errors
    async def get_catalog() -> list[dict]:
        """Liste der verfügbaren Komponententypen mit ihren Parametern (Name, Einheit, Grenzen)."""
        return svc.catalog()
    # <<< feature: catalog

    # >>> feature: get_plant
    @mcp.tool()
    @tool_errors
    async def get_plant() -> dict:
        """Aktuelle Anlagendefinition (Komponenten, Parameter, Verbindungen) im PlantDefinition-Format."""
        return svc.get_plant().model_dump()
    # <<< feature: get_plant

    # >>> feature: load_plant
    @mcp.tool()
    @tool_errors
    async def load_plant(plant: dict) -> dict:
        """Ersetzt die gesamte Anlage durch eine PlantDefinition (setzt die Simulation zurück)."""
        return svc.load_plant(plant).model_dump()
    # <<< feature: load_plant

    # >>> feature: add_component
    @mcp.tool()
    @tool_errors
    async def add_component(type: str, component_id: str | None = None, params: dict | None = None,
                            name: str = "", x: float = 0.0, y: float = 0.0) -> dict:
        """Fügt eine Komponente hinzu. type: source|conveyor|machine|buffer|sink. Ohne component_id wird eine ID vergeben."""
        return svc.add_component(type, component_id, params, name, x, y).model_dump()
    # <<< feature: add_component

    # >>> feature: remove_component
    @mcp.tool()
    @tool_errors
    async def remove_component(component_id: str) -> dict:
        """Entfernt eine Komponente samt ihrer Verbindungen."""
        return svc.remove_component(component_id)
    # <<< feature: remove_component

    # >>> feature: connect
    @mcp.tool()
    @tool_errors
    async def connect_components(source: str, target: str) -> dict:
        """Verbindet den Ausgang von source mit dem Eingang von target (Materialfluss)."""
        return svc.connect(source, target).model_dump()

    @mcp.tool()
    @tool_errors
    async def disconnect_components(source: str, target: str) -> dict:
        """Entfernt die Verbindung source -> target."""
        return svc.disconnect(source, target)
    # <<< feature: connect

    # >>> feature: set_param
    @mcp.tool()
    @tool_errors
    async def set_parameter(component_id: str, param: str, value: float) -> dict:
        """Setzt einen Parameter einer Komponente, z. B. param='speed_m_s' bei Förderbändern,
        'cycle_time_s' bei Maschinen, 'rate_per_min' bei Quellen, 'load' bei Assets."""
        return svc.set_param(component_id, param, value).model_dump()
    # <<< feature: set_param

    # >>> feature: component_command
    @mcp.tool()
    @tool_errors
    async def command_component(component_id: str, command: str) -> dict:
        """Startet oder stoppt eine einzelne Komponente. command: 'start' oder 'stop'."""
        return svc.command(component_id, command)
    # <<< feature: component_command

    # >>> feature: fault
    @mcp.tool()
    @tool_errors
    async def inject_fault(component_id: str, reason: str = "manual") -> dict:
        """Versetzt eine Komponente in den Störzustand (z. B. zum Testen)."""
        return svc.inject_fault(component_id, reason)

    @mcp.tool()
    @tool_errors
    async def clear_fault(component_id: str) -> dict:
        """Quittiert die Störung einer Komponente."""
        return svc.clear_fault(component_id)
    # <<< feature: fault

    # >>> feature: import_asset
    @mcp.tool()
    @tool_errors
    async def import_asset(asset: dict, component_id: str | None = None, connect_from: str | None = None,
                           connect_to: str | None = None) -> dict:
        """Bindet ein SIPROMS-Asset (AssetDefinition als JSON-Objekt) als Komponente ein und
        verbindet es optional mit connect_from -> asset -> connect_to."""
        return svc.import_asset(asset, component_id, connect_from, connect_to).model_dump()
    # <<< feature: import_asset

    # >>> feature: sim_control
    @mcp.tool()
    @tool_errors
    async def control_simulation(action: str, seconds: float = 60.0, speed: float = 10.0) -> dict:
        """Steuert die Simulation. action: 'start', 'stop', 'reset', 'step' (um seconds
        Simulationssekunden vorspulen) oder 'speed' (Zeitraffer-Faktor setzen)."""
        actions: dict[str, Any] = {"start": svc.start, "stop": svc.stop, "reset": svc.reset,
                                   "step": lambda: svc.step(seconds), "speed": lambda: svc.set_speed(speed)}
        if action not in actions:
            from common.schemas import ServiceError
            raise ServiceError("invalid", f"unknown action '{action}' ({'|'.join(actions)})")
        return actions[action]()
    # <<< feature: sim_control

    # >>> feature: get_state
    @mcp.tool()
    @tool_errors
    async def get_state(include_events: bool = False) -> dict:
        """Laufzeitzustand: Simulationszeit, produzierte Teile, Durchsatz/h, WIP, Energie und je
        Komponente Zustand, Warteschlange, Auslastung, Temperatur und Parameter."""
        return svc.state(include_events=include_events).model_dump()
    # <<< feature: get_state

    # >>> feature: emergency_stop
    @mcp.tool()
    @tool_errors
    async def emergency_stop(reason: str = "operator") -> dict:
        """NOT-HALT: stoppt sofort alle Komponenten und die Simulation."""
        return svc.emergency_stop(reason)
    # <<< feature: emergency_stop

    return mcp
