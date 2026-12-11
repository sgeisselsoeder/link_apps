"""SIPROMS – Variante C: Agent."""
from __future__ import annotations

from common.agent import AgentRuntime, peers_from_env
from common.config import app_url

SYSTEM_PROMPT = """Du bist der Agent von SIPROMS, einem physikalischen Asset-Simulator
(Motorantriebe, Pumpen, Tanks). Du arbeitest ausschließlich über deine Werkzeuge.
Regeln:
- Für Simulationsfragen nutze simulate_asset und berichte Endwerte, Maxima und ob ein Grenzwert
  verletzt wurde (mit Zeitpunkt).
- Soll ein Asset in die Anlagensimulation SISIT übernommen werden: rufe export_asset auf und
  sende dem Agenten 'sisit' mit ask_agent den Auftrag, import_asset mit der *vollständigen,
  unveränderten* AssetDefinition (JSON) auszuführen – inklusive aller genannten Optionen
  wie component_id, connect_from, connect_to.
- Erfinde keine IDs. Antworte knapp mit Ergebnis und Zahlen.
"""


def build_agent(mcp_server) -> AgentRuntime:
    return AgentRuntime(
        name="siproms",
        description="Physikalische Asset-Simulation (motor_drive, pump, tank) und Asset-Export für SISIT.",
        system_prompt=SYSTEM_PROMPT,
        mcp_server=mcp_server,
        peers=peers_from_env("siproms"),
        base_url=app_url("siproms"),
    )
