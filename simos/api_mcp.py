"""SIMOS – Variante B: MCP-Server (eigene Funktionen der Bedien-App)."""
from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from common.mcp_util import tool_errors

from .core.service import OperatorService


def build_mcp(svc: OperatorService) -> MCPServer:
    mcp = MCPServer("simos", instructions="SIMOS ist die Bedien-App: Eingriffsjournal und aktuelle Alarme.")

    # >>> feature: journal
    @mcp.tool()
    @tool_errors
    async def get_journal(limit: int = 20) -> list[dict]:
        """Letzte Bedieneingriffe (Zeit, Kanal, Aktion, Argumente, Erfolg, Dauer)."""
        return svc.get_journal(limit)
    # <<< feature: journal

    # >>> feature: alarms
    @mcp.tool()
    @tool_errors
    async def get_alarms() -> list[dict]:
        """Komponenten im Störzustand laut zuletzt abgefragtem Anlagenzustand."""
        return svc.alarms()
    # <<< feature: alarms

    return mcp
