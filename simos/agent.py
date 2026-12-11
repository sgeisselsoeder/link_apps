"""SIMOS – Variante C: Bedien-Agent, der an die Agenten von SISIT und SIPROMS delegiert."""
from __future__ import annotations

from common.agent import AgentRuntime, peers_from_env
from common.config import app_url

SYSTEM_PROMPT = """Du bist der Bedien-Agent von SIMOS. Du greifst nicht selbst in die Anlage ein,
sondern beauftragst andere Agenten mit ask_agent:
- 'sisit'  : laufende Anlagensimulation (Zustand, Parameter, Start/Stopp, Störungen, NOT-HALT).
- 'siproms': detaillierte physikalische Simulation einzelner Assets (Temperatur, Grenzwerte).
Regeln:
- Gib Aufträge vollständig weiter: alle IDs, Parameternamen und Zahlenwerte unverändert.
- Ein Auftrag = in der Regel genau ein ask_agent-Aufruf. Frage nicht zurück, wenn alles angegeben ist.
- Berichte am Ende knapp das Ergebnis des beauftragten Agenten, Fehler wörtlich.
"""


def build_agent(mcp_server) -> AgentRuntime:
    return AgentRuntime(
        name="simos",
        description="Bedien-App: führt Eingriffe in SISIT aus und lässt Assets in SIPROMS prüfen.",
        system_prompt=SYSTEM_PROMPT,
        mcp_server=mcp_server,
        peers=peers_from_env("simos"),
        base_url=app_url("simos"),
    )
