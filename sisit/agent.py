"""SISIT – Variante C: Agent. Werkzeuge = eigene MCP-Tools (in-process) + ask_agent."""
from __future__ import annotations

from common.agent import AgentRuntime, peers_from_env
from common.config import app_url

SYSTEM_PROMPT = """Du bist der Agent des Anlagensimulators SISIT.
Du steuerst eine laufende Anlagensimulation ausschließlich über deine Werkzeuge.
Regeln:
- Führe Aufträge direkt aus. Wenn dir eine Komponenten-ID fehlt, rufe zuerst get_state auf.
- Erfinde keine IDs oder Werte. Wenn ein Werkzeug einen Fehler meldet, berichte ihn wörtlich.
- Antworte knapp: was du getan hast und das relevante Ergebnis (Zahlen mit Einheit).
"""


def build_agent(mcp_server) -> AgentRuntime:
    return AgentRuntime(
        name="sisit",
        description="Anlagensimulator: Anlage aufbauen, Simulation steuern, Parameter setzen, Störungen, Assets einbinden.",
        system_prompt=SYSTEM_PROMPT,
        mcp_server=mcp_server,
        peers=peers_from_env("sisit"),
        base_url=app_url("sisit"),
    )
