"""Der Offline-Mock muss die Formulierungen der Konnektoren verstehen (sonst sind Mock-Läufe wertlos)."""
import asyncio

import pytest

from common.llm_mock import MockChatModel
from sisit.api_mcp import build_mcp
from sisit.core.service import PlantService


def _tools():
    mcp = build_mcp(PlantService())
    return [{"type": "function", "function": {"name": t.name, "description": t.description,
                                               "parameters": t.input_schema}}
            for t in asyncio.run(mcp.list_tools())]


@pytest.mark.parametrize("text,tool,args", [
    ("Setze in SISIT den Parameter param=speed_m_s der Komponente component_id=conveyor_1 auf value=1.2.",
     "set_parameter", {"component_id": "conveyor_1", "param": "speed_m_s", "value": 1.2}),
    ("Stoppe in SISIT die Komponente component_id=machine_1 (command=stop).",
     "command_component", {"component_id": "machine_1", "command": "stop"}),
    ("Quittiere in SISIT die Störung der Komponente component_id=machine_2.", "clear_fault", {"component_id": "machine_2"}),
    ("Löse in SISIT eine Störung an der Komponente component_id=machine_2 aus (reason=x).", "inject_fault",
     {"component_id": "machine_2", "reason": "x"}),
    ("Löse in SISIT sofort einen NOT-HALT der gesamten Anlage aus (reason=op).", "emergency_stop", {"reason": "op"}),
    ("Steuere die Simulation in SISIT: action=step, seconds=300.", "control_simulation", {"action": "step", "seconds": 300.0}),
    ("Frage SISIT nach dem aktuellen Zustand der Anlage.", "get_state", {}),
])
def test_mock_maps_connector_phrases_to_tools(text, tool, args):
    resp = asyncio.run(MockChatModel().complete([{"role": "user", "content": text}], _tools()))
    assert resp.tool_calls and resp.tool_calls[0].name == tool
    for k, v in args.items():
        assert resp.tool_calls[0].arguments[k] == v
