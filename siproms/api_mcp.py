"""SIPROMS – Variante B: MCP-Server (Streamable HTTP unter /mcp)."""
from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from common.mcp_util import tool_errors

from .core.service import AssetService


def build_mcp(svc: AssetService) -> MCPServer:
    mcp = MCPServer("siproms", instructions=(
        "SIPROMS simuliert einzelne Assets (motor_drive, pump, tank) physikalisch genauer "
        "und exportiert sie im AssetDefinition-Format für SISIT."))

    # >>> feature: asset_types
    @mcp.tool()
    @tool_errors
    async def list_asset_types() -> list[dict]:
        """Verfügbare Asset-Typen mit Parametern (Einheit, Grenzen) und Simulationseingängen."""
        return svc.asset_types()
    # <<< feature: asset_types

    # >>> feature: create_asset
    @mcp.tool()
    @tool_errors
    async def create_asset(asset_type: str, name: str = "", params: dict[str, float] | None = None) -> dict:
        """Legt ein neues Asset an. asset_type: motor_drive|pump|tank. Nicht angegebene Parameter = Standard."""
        return svc.create_asset(asset_type, name, params)
    # <<< feature: create_asset

    # >>> feature: list_assets
    @mcp.tool()
    @tool_errors
    async def list_assets() -> list[dict]:
        """Alle Assets mit Parametern und berechnetem Nennarbeitspunkt."""
        return svc.list_assets()

    @mcp.tool()
    @tool_errors
    async def get_asset(asset_id: str) -> dict:
        """Ein Asset mit Parametern und Nennarbeitspunkt."""
        return svc.get_asset(asset_id)
    # <<< feature: list_assets

    # >>> feature: update_asset
    @mcp.tool()
    @tool_errors
    async def update_asset_params(asset_id: str, params: dict[str, float]) -> dict:
        """Ändert Parameter eines Assets, z. B. {"max_temp_c": 130}."""
        return svc.update_params(asset_id, params)
    # <<< feature: update_asset

    # >>> feature: delete_asset
    @mcp.tool()
    @tool_errors
    async def delete_asset(asset_id: str) -> dict:
        """Löscht ein Asset."""
        return svc.delete_asset(asset_id)
    # <<< feature: delete_asset

    # >>> feature: simulate_asset
    @mcp.tool()
    @tool_errors
    async def simulate_asset(asset_id: str, duration_s: float = 600.0, load: float = 1.0,
                             voltage: float = 1.0, inflow: float = 1.0) -> dict:
        """Simuliert ein Asset für duration_s Sekunden bei konstanten Eingängen und liefert eine
        Zusammenfassung (Endwerte, Maxima, Grenzwertverletzung ja/nein, Zeitpunkt).
        motor_drive/pump nutzen load und voltage, tank nutzt inflow (Faktoren, 1.0 = Nennwert)."""
        from siproms.core.models import MODELS
        mtype = svc._get(asset_id).model.asset_type
        candidates = {"load": load, "voltage": voltage, "inflow": inflow}
        inputs = {k: v for k, v in candidates.items() if k in MODELS[mtype].INPUTS}
        return svc.simulate(asset_id, duration_s, inputs, summary_only=True)
    # <<< feature: simulate_asset

    # >>> feature: export_asset
    @mcp.tool()
    @tool_errors
    async def export_asset(asset_id: str) -> dict:
        """Exportiert ein Asset als AssetDefinition (JSON), das SISIT mit import_asset einbinden kann."""
        return svc.export_asset(asset_id).model_dump()
    # <<< feature: export_asset

    return mcp
