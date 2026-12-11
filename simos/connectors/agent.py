"""SIMOS-Konnektor Variante C: Auftrag in natürlicher Sprache an den eigenen SIMOS-Agenten,
der ihn an die Agenten von SISIT bzw. SIPROMS weiterreicht."""
from __future__ import annotations

from typing import Any

from common.agent_client import ask_agent
from common.config import app_url

from . import ChannelError


async def _ask(message: str) -> dict[str, Any]:
    res = await ask_agent(app_url("simos"), message)
    if not res["ok"]:
        raise ChannelError("agent", res.get("error") or res.get("reply") or "agent failed")
    return {"reply": res["reply"], "trace": res.get("trace", {})}


class AgentConnector:
    channel = "agent"

    # >>> feature: get_state
    async def get_state(self) -> dict:
        return await _ask("Frage SISIT nach dem aktuellen Zustand der Anlage und nenne Simulationszeit, "
                          "produzierte Teile, Durchsatz pro Stunde und alle Komponenten mit Störung.")
    # <<< feature: get_state

    # >>> feature: get_plant
    async def get_plant(self) -> dict:
        return await _ask("Frage SISIT nach der Anlagendefinition und liste alle Komponenten-IDs mit Typ.")
    # <<< feature: get_plant

    # >>> feature: set_param
    async def set_param(self, component_id: str, param: str, value: float) -> dict:
        return await _ask(f"Setze in SISIT den Parameter param={param} der Komponente "
                          f"component_id={component_id} auf value={value}.")
    # <<< feature: set_param

    # >>> feature: component_command
    async def command(self, component_id: str, command: str) -> dict:
        verb = "Starte" if command == "start" else "Stoppe"
        return await _ask(f"{verb} in SISIT die Komponente component_id={component_id} (command={command}).")
    # <<< feature: component_command

    # >>> feature: fault
    async def inject_fault(self, component_id: str, reason: str = "manual") -> dict:
        return await _ask(f"Löse in SISIT eine Störung an der Komponente component_id={component_id} "
                          f"aus (reason={reason}).")

    async def clear_fault(self, component_id: str) -> dict:
        return await _ask(f"Quittiere in SISIT die Störung der Komponente component_id={component_id}.")
    # <<< feature: fault

    # >>> feature: sim_control
    async def sim_control(self, action: str, seconds: float = 60.0, speed: float = 10.0) -> dict:
        detail = {"step": f", seconds={seconds}", "speed": f", speed={speed}"}.get(action, "")
        return await _ask(f"Steuere die Simulation in SISIT: action={action}{detail}.")
    # <<< feature: sim_control

    # >>> feature: emergency_stop
    async def emergency_stop(self, reason: str = "operator") -> dict:
        return await _ask(f"Löse in SISIT sofort einen NOT-HALT der gesamten Anlage aus (reason={reason}).")
    # <<< feature: emergency_stop

    # >>> feature: asset_check
    async def asset_check(self, asset_id: str, duration_s: float = 600.0, load: float = 1.0) -> dict:
        return await _ask(f"Lass SIPROMS das Asset asset_id={asset_id} für duration_s={duration_s} Sekunden "
                          f"bei load={load} simulieren und berichte, ob ein Grenzwert überschritten wird.")
    # <<< feature: asset_check
