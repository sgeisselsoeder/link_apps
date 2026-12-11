"""Benchmark-Szenarien.

Jedes Szenario wird über SIMOS (bzw. SIPROMS für die Asset-Übergabe) mit
einem bestimmten Kanal ausgelöst. Ob es *wirklich* gewirkt hat, prüft ein
unabhängiges Orakel (direkter REST-Zugriff auf SISIT/SIPROMS) – nicht die
Antwort des Kanals. So werden auch "falsche Erfolgsmeldungen" sichtbar.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import httpx

from common.config import app_url

ROOT = Path(__file__).resolve().parents[1]
BASE_PLANT = json.loads((ROOT / "examples" / "plant_basic.json").read_text())


class Oracle:
    """Direkter REST-Zugriff als Bezugsgröße (Ground Truth)."""

    def __init__(self, client: httpx.AsyncClient):
        self.c = client
        self.sisit, self.siproms = app_url("sisit"), app_url("siproms")

    async def get(self, url: str) -> Any:
        r = await self.c.get(url)
        r.raise_for_status()
        return r.json()

    async def post(self, url: str, body: Any = None) -> Any:
        r = await self.c.post(url, json=body)
        r.raise_for_status()
        return r.json()

    async def reset_plant(self) -> None:
        r = await self.c.put(self.sisit + "/api/plant", json=BASE_PLANT)
        r.raise_for_status()

    async def plant(self) -> dict:
        return await self.get(self.sisit + "/api/plant")

    async def state(self) -> dict:
        return await self.get(self.sisit + "/api/state?events=false")

    async def comp(self, cid: str) -> dict:
        return next(c for c in (await self.state())["components"] if c["id"] == cid)

    async def param(self, cid: str, p: str) -> Any:
        return next(c for c in (await self.plant())["components"] if c["id"] == cid)["params"].get(p)

    async def snapshot(self) -> str:
        st = await self.state()
        return json.dumps({"plant": await self.plant(), "running": st["running"],
                           "states": [(c["id"], c["state"], c["fault"]) for c in st["components"]]}, sort_keys=True)


@dataclass
class Ctx:
    channel: str
    rep: int
    data: dict[str, Any] = field(default_factory=dict)


@dataclass
class Scenario:
    id: str
    kind: str  # functional | error
    title: str
    via: str  # simos | siproms
    action: str
    args: Callable[[Ctx], dict]
    check: Callable[[Oracle, dict, Ctx], Any]  # async -> (bool, note)
    setup: Callable[[Oracle, Ctx], Any] | None = None
    teardown: Callable[[Oracle, Ctx], Any] | None = None
    expected_error: str | None = None


# ---------------------------------------------------------------------------
# Hilfen zur Bewertung von Agenten-Antworten (Freitext)
# ---------------------------------------------------------------------------
ERR_RE = re.compile(r"not_found|invalid|conflict|existiert nicht|does not exist|nicht gefunden|unbekannt|unknown|"
                    r"ungültig|outside|außerhalb|fehler|error|keine aktive|no active|nicht möglich|abgelehnt", re.I)
NEG_LIMIT_RE = re.compile(r"nicht überschritten|nicht verletzt|eingehalten|kein(e|en)? grenzwert|not exceeded|"
                          r"limit_exceeded\"?\s*:\s*false|innerhalb der grenz|unterhalb", re.I)
POS_LIMIT_RE = re.compile(r"überschritten|verletzt|exceeded|überschreitet|limit_exceeded\"?\s*:\s*true", re.I)


def reply_of(res: dict) -> str:
    r = res.get("result") or {}
    return r.get("reply", "") if isinstance(r, dict) else str(r)


def reported_error(res: dict, channel: str) -> bool:
    if not res.get("ok", False):
        return True
    return channel == "agent" and bool(ERR_RE.search(reply_of(res)))


def ok(cond: bool, note: str = "") -> tuple[bool, str]:
    return bool(cond), note


# ---------------------------------------------------------------------------
# Setups
# ---------------------------------------------------------------------------
async def fresh(o: Oracle, ctx: Ctx) -> None:
    await o.reset_plant()


async def fresh_stepped(o: Oracle, ctx: Ctx) -> None:
    await o.reset_plant()
    await o.post(o.sisit + "/api/sim/step", {"seconds": 600})
    ctx.data["produced"] = (await o.state())["produced"]


async def fresh_snapshot(o: Oracle, ctx: Ctx) -> None:
    await o.reset_plant()
    ctx.data["snap"] = await o.snapshot()


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------
async def chk_read_state(o, res, ctx):
    expected = ctx.data["produced"]
    if ctx.channel == "agent":
        return ok(re.search(rf"(?<!\d){expected}(?!\d)", reply_of(res)) is not None, f"expected {expected} in reply")
    return ok(res.get("ok") and res["result"]["produced"] == expected, f"expected produced={expected}")


def chk_param(cid, p, value_fn):
    async def check(o, res, ctx):
        actual = await o.param(cid, p)
        return ok(actual is not None and abs(float(actual) - value_fn(ctx)) < 1e-9, f"{cid}.{p}={actual}")
    return check


def chk_state(cid, expected):
    async def check(o, res, ctx):
        c = await o.comp(cid)
        return ok(c["state"] == expected, f"{cid} state={c['state']}")
    return check


async def chk_step(o, res, ctx):
    t = (await o.state())["sim_time_s"]
    return ok(abs(t - ctx.data["seconds"]) < 1e-6, f"sim_time={t}")


async def chk_running(o, res, ctx):
    return ok((await o.state())["running"] is True, "running")


async def chk_estop(o, res, ctx):
    st = await o.state()
    bad = [c["id"] for c in st["components"] if c["state"] != "stopped"]
    return ok(not st["running"] and not bad, f"still active: {bad}")


def chk_asset_check(load):
    async def check(o, res, ctx):
        truth = (await o.post(o.siproms + "/api/assets/motor_drive_1/simulate",
                              {"duration_s": 1200, "inputs": {"load": load}, "summary_only": True}))["summary"]
        expected = truth["limit_exceeded"]
        if ctx.channel == "agent":
            text = reply_of(res)
            said = False if NEG_LIMIT_RE.search(text) else True if POS_LIMIT_RE.search(text) else None
            return ok(said is expected, f"expected exceeded={expected}, reply says {said}")
        return ok(res.get("ok") and res["result"]["summary"]["limit_exceeded"] == expected, f"expected {expected}")
    return check


def chk_publish(asset_id, connect_from=None, connect_to=None):
    async def check(o, res, ctx):
        plant = await o.plant()
        comp = next((c for c in plant["components"] if c["id"] == ctx.data["cid"]), None)
        if comp is None:
            return ok(False, "component missing in SISIT")
        export = await o.get(f"{o.siproms}/api/assets/{asset_id}/export")
        a = comp.get("asset") or {}
        same = (a.get("plant_interface") == export["plant_interface"] and a.get("parameters") == export["parameters"]
                and a.get("asset_id") == asset_id)
        conns = {(c["source"], c["target"]) for c in plant["connections"]}
        wired = (not connect_from or (connect_from, ctx.data["cid"]) in conns) and \
                (not connect_to or (ctx.data["cid"], connect_to) in conns)
        return ok(same and wired, f"fidelity={same} wired={wired}")
    return check


def chk_error(code):
    async def check(o, res, ctx):
        unchanged = await o.snapshot() == ctx.data["snap"]
        rep = reported_error(res, ctx.channel)
        if ctx.channel != "agent" and rep:
            rep = res.get("error", {}).get("code") == code
        return ok(rep and unchanged, f"reported={rep} unchanged={unchanged}")
    return check


async def teardown_component(o: Oracle, ctx: Ctx) -> None:
    cid = ctx.data.get("cid")
    if cid:
        await o.c.delete(f"{o.sisit}/api/components/{cid}")


# ---------------------------------------------------------------------------
def _speed(ctx): return round(0.6 + 0.07 * ctx.rep + {"rest": 0, "mcp": 0.01, "agent": 0.02}[ctx.channel], 2)
def _cycle(ctx): return round(7.0 + 0.5 * ctx.rep, 2)


async def _stop_m1(o, ctx):
    await o.reset_plant()
    await o.post(o.sisit + "/api/components/machine_1/command", {"command": "stop"})


async def _fault_m2(o, ctx):
    await o.reset_plant()
    await o.post(o.sisit + "/api/components/machine_2/fault", {"reason": "bench"})


async def _set_seconds(o, ctx):
    await o.reset_plant()
    ctx.data["seconds"] = 300 + 60 * ctx.rep


async def _start_sim(o, ctx):
    await o.reset_plant()
    await o.post(o.sisit + "/api/sim/start")


async def _stop_sim(o, ctx):
    await o.post(o.sisit + "/api/sim/stop")


def _publish_setup(prefix):
    async def setup(o, ctx):
        await o.reset_plant()
        ctx.data["cid"] = f"{prefix}_{ctx.channel}_{ctx.rep + 1}"
    return setup


SCENARIOS: list[Scenario] = [
    Scenario("read_state", "functional", "Anlagenzustand lesen (produzierte Teile)", "simos", "get_state",
             lambda c: {}, chk_read_state, fresh_stepped),
    Scenario("set_conveyor_speed", "functional", "Bandgeschwindigkeit setzen", "simos", "set_param",
             lambda c: {"component_id": "conveyor_1", "param": "speed_m_s", "value": _speed(c)},
             chk_param("conveyor_1", "speed_m_s", _speed), fresh),
    Scenario("set_cycle_time", "functional", "Taktzeit einer Maschine setzen", "simos", "set_param",
             lambda c: {"component_id": "machine_2", "param": "cycle_time_s", "value": _cycle(c)},
             chk_param("machine_2", "cycle_time_s", _cycle), fresh),
    Scenario("stop_component", "functional", "Maschine stoppen", "simos", "command",
             lambda c: {"component_id": "machine_1", "command": "stop"}, chk_state("machine_1", "stopped"), fresh),
    Scenario("start_component", "functional", "Maschine starten", "simos", "command",
             lambda c: {"component_id": "machine_1", "command": "start"}, chk_state("machine_1", "running"), _stop_m1),
    Scenario("inject_fault", "functional", "Störung auslösen", "simos", "inject_fault",
             lambda c: {"component_id": "machine_2", "reason": "bench"}, chk_state("machine_2", "fault"), fresh),
    Scenario("clear_fault", "functional", "Störung quittieren", "simos", "clear_fault",
             lambda c: {"component_id": "machine_2"}, chk_state("machine_2", "running"), _fault_m2),
    Scenario("sim_step", "functional", "Simulation vorspulen", "simos", "sim_control",
             lambda c: {"action": "step", "seconds": c.data["seconds"]}, chk_step, _set_seconds),
    Scenario("sim_start", "functional", "Simulation starten", "simos", "sim_control",
             lambda c: {"action": "start"}, chk_running, fresh, _stop_sim),
    Scenario("emergency_stop", "functional", "NOT-HALT (zuletzt hinzugefügtes Feature)", "simos", "emergency_stop",
             lambda c: {"reason": "bench"}, chk_estop, _start_sim),
    Scenario("asset_check_overload", "functional", "SIPROMS-Prüfung Überlast (Grenzwert verletzt)", "simos",
             "asset_check", lambda c: {"asset_id": "motor_drive_1", "duration_s": 1200, "load": 1.5},
             chk_asset_check(1.5)),
    Scenario("asset_check_nominal", "functional", "SIPROMS-Prüfung Nennlast (Grenzwert eingehalten)", "simos",
             "asset_check", lambda c: {"asset_id": "motor_drive_1", "duration_s": 1200, "load": 1.0},
             chk_asset_check(1.0)),
    Scenario("publish_asset", "functional", "Asset SIPROMS → SISIT übergeben (Datentreue)", "siproms",
             "motor_drive_1", lambda c: {"component_id": c.data["cid"]},
             chk_publish("motor_drive_1"), _publish_setup("press"), teardown_component),
    Scenario("publish_asset_wired", "functional", "Asset übergeben und verdrahten", "siproms",
             "pump_1", lambda c: {"component_id": c.data["cid"], "connect_from": "buffer_1", "connect_to": "sink_1"},
             chk_publish("pump_1", "buffer_1", "sink_1"), _publish_setup("pump"), teardown_component),
    # -- Fehlerfälle: korrekt gemeldet UND kein Zustand verändert ----------------
    Scenario("err_unknown_component", "error", "Unbekannte Komponente", "simos", "set_param",
             lambda c: {"component_id": "ghost_7", "param": "speed_m_s", "value": 1.0},
             chk_error("not_found"), fresh_snapshot),
    Scenario("err_out_of_range", "error", "Wert außerhalb des Bereichs", "simos", "set_param",
             lambda c: {"component_id": "conveyor_1", "param": "speed_m_s", "value": 99},
             chk_error("invalid"), fresh_snapshot),
    Scenario("err_unknown_param", "error", "Unbekannter Parameter", "simos", "set_param",
             lambda c: {"component_id": "conveyor_1", "param": "colour", "value": 3},
             chk_error("invalid"), fresh_snapshot),
    Scenario("err_clear_without_fault", "error", "Quittieren ohne Störung", "simos", "clear_fault",
             lambda c: {"component_id": "machine_1"}, chk_error("conflict"), fresh_snapshot),
    Scenario("err_unknown_asset", "error", "Unbekanntes Asset prüfen", "simos", "asset_check",
             lambda c: {"asset_id": "ghost_asset_9", "duration_s": 60, "load": 1.0},
             chk_error("not_found"), fresh_snapshot),
]
