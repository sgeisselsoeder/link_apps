"""SIMOS-Fachlogik: Eingriffe über einen wählbaren Kanal ausführen und protokollieren."""
from __future__ import annotations

import time
from collections import deque
from typing import Any

from common.schemas import ServiceError, now_iso

from ..connectors import ChannelError, get_connector

# Aktion -> (Methode am Konnektor, erlaubte Argumente)
# >>> feature: operator_actions
ACTIONS: dict[str, tuple[str, set[str]]] = {
    "get_state": ("get_state", set()),
    "get_plant": ("get_plant", set()),
    "set_param": ("set_param", {"component_id", "param", "value"}),
    "command": ("command", {"component_id", "command"}),
    "inject_fault": ("inject_fault", {"component_id", "reason"}),
    "clear_fault": ("clear_fault", {"component_id"}),
    "sim_control": ("sim_control", {"action", "seconds", "speed"}),
    "emergency_stop": ("emergency_stop", {"reason"}),
    "asset_check": ("asset_check", {"asset_id", "duration_s", "load"}),
}
# <<< feature: operator_actions

READ_ONLY = {"get_state", "get_plant", "asset_check"}


class OperatorService:
    def __init__(self):
        self.journal: deque[dict[str, Any]] = deque(maxlen=500)
        self.last_state: dict[str, Any] | None = None

    async def execute(self, channel: str, action: str, args: dict[str, Any] | None = None,
                      operator: str = "operator") -> dict[str, Any]:
        if action not in ACTIONS:
            raise ServiceError("invalid", f"unknown action '{action}' (known: {sorted(ACTIONS)})")
        method, allowed = ACTIONS[action]
        args = args or {}
        extra = set(args) - allowed
        if extra:
            raise ServiceError("invalid", f"unexpected arguments {sorted(extra)} for '{action}'")
        try:
            connector = get_connector(channel)
        except ChannelError as exc:
            raise ServiceError("invalid", exc.message)
        t0 = time.perf_counter()
        entry: dict[str, Any] = {"time": now_iso(), "operator": operator, "channel": channel,
                                 "action": action, "args": args}
        try:
            result = await getattr(connector, method)(**args)
            entry.update(ok=True, result=result)
            if action == "get_state" and channel != "agent":
                self.last_state = result
        except ChannelError as exc:
            entry.update(ok=False, error={"code": exc.code, "message": exc.message})
        entry["duration_ms"] = round((time.perf_counter() - t0) * 1000, 2)
        if action not in READ_ONLY:
            self.journal.append({k: v for k, v in entry.items() if k != "result"} | {"ok": entry["ok"]})
        return entry

    # >>> feature: journal
    def get_journal(self, limit: int = 50) -> list[dict[str, Any]]:
        return list(self.journal)[-limit:]
    # <<< feature: journal

    # >>> feature: alarms
    def alarms(self) -> list[dict[str, Any]]:
        if not self.last_state:
            return []
        return [{"component": c["id"], "fault": c.get("fault"), "state": c["state"]}
                for c in self.last_state.get("components", []) if c["state"] == "fault"]
    # <<< feature: alarms
