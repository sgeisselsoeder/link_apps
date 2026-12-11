"""SISIT-Fachlogik. Alle drei Kanäle (REST, MCP, Agent) rufen nur diese Klasse auf."""
from __future__ import annotations

import asyncio
import json
import threading
from pathlib import Path
from typing import Any

from common.schemas import (AssetDefinition, ComponentInstance, Connection, PlantDefinition, Position,
                            ServiceError, SimState)

from .catalog import CATALOG
from .sim import Simulation

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


class PlantService:
    TICK_REAL_S = 0.1  # Echtzeit-Takt der Hintergrundschleife

    def __init__(self, plant: PlantDefinition | None = None):
        self.lock = threading.RLock()
        self.plant = plant or self._default_plant()
        self.sim = Simulation()
        self.sim.rebuild(self.plant)
        self.running = False
        self.speed = 10.0  # Simulationssekunden je Echtzeitsekunde

    @staticmethod
    def _default_plant() -> PlantDefinition:
        path = EXAMPLES / "plant_basic.json"
        if path.exists():
            return PlantDefinition.model_validate_json(path.read_text())
        return PlantDefinition(name="Leere Anlage")

    # -- Hilfen -----------------------------------------------------------------
    def _component(self, cid: str) -> ComponentInstance:
        for c in self.plant.components:
            if c.id == cid:
                return c
        raise ServiceError("not_found", f"component '{cid}' does not exist")

    def _apply(self) -> None:
        self.sim.rebuild(self.plant)

    @staticmethod
    def _coerce(ctype: str, param: str, value: Any) -> Any:
        specs = {p.name: p for p in CATALOG[ctype].params}
        if param not in specs:
            raise ServiceError("invalid", f"type '{ctype}' has no parameter '{param}' (known: {sorted(specs)})")
        spec = specs[param]
        try:
            if spec.type == "int":
                value = int(float(value))
            elif spec.type == "float":
                value = float(value)
            elif spec.type == "bool":
                value = value if isinstance(value, bool) else str(value).lower() in ("1", "true", "yes", "ja")
        except (TypeError, ValueError):
            raise ServiceError("invalid", f"parameter '{param}' expects {spec.type}, got {value!r}")
        if spec.min is not None and value < spec.min or spec.max is not None and value > spec.max:
            raise ServiceError("invalid", f"parameter '{param}'={value} outside [{spec.min}, {spec.max}]")
        return value

    def _next_id(self, prefix: str) -> str:
        existing = {c.id for c in self.plant.components}
        i = 1
        while f"{prefix}_{i}" in existing:
            i += 1
        return f"{prefix}_{i}"

    # >>> feature: catalog
    def catalog(self) -> list[dict]:
        return [spec.model_dump() for spec in CATALOG.values()]
    # <<< feature: catalog

    # >>> feature: get_plant
    def get_plant(self) -> PlantDefinition:
        with self.lock:
            return self.plant.model_copy(deep=True)
    # <<< feature: get_plant

    # >>> feature: load_plant
    def load_plant(self, plant: PlantDefinition | dict) -> PlantDefinition:
        plant = PlantDefinition.model_validate(plant)
        ids = [c.id for c in plant.components]
        if len(ids) != len(set(ids)):
            raise ServiceError("invalid", "duplicate component ids")
        for c in plant.components:
            if c.type not in CATALOG:
                raise ServiceError("invalid", f"unknown component type '{c.type}'")
            if c.type == "asset" and c.asset is None:
                raise ServiceError("invalid", f"asset component '{c.id}' needs an asset definition")
            c.params = {k: self._coerce(c.type, k, v) for k, v in c.params.items()}
        for conn in plant.connections:
            if conn.source not in ids or conn.target not in ids:
                raise ServiceError("invalid", f"connection {conn.source}->{conn.target} references unknown component")
        with self.lock:
            self.plant = plant
            self.running = False
            self.sim.reset(self.plant)
        return self.get_plant()
    # <<< feature: load_plant

    # >>> feature: add_component
    def add_component(self, ctype: str, component_id: str | None = None, params: dict | None = None,
                      name: str = "", x: float = 0.0, y: float = 0.0,
                      asset: AssetDefinition | None = None) -> ComponentInstance:
        if ctype not in CATALOG:
            raise ServiceError("invalid", f"unknown component type '{ctype}' (known: {sorted(CATALOG)})")
        if ctype == "asset" and asset is None:
            raise ServiceError("invalid", "use import_asset to add asset components")
        with self.lock:
            cid = component_id or self._next_id(ctype)
            if any(c.id == cid for c in self.plant.components):
                raise ServiceError("conflict", f"component '{cid}' already exists")
            p = {k: self._coerce(ctype, k, v) for k, v in (params or {}).items()}
            try:
                inst = ComponentInstance(id=cid, type=ctype, name=name or cid, params=p,
                                         position=Position(x=x, y=y), asset=asset)
            except ValueError as exc:
                raise ServiceError("invalid", str(exc))
            self.plant.components.append(inst)
            self._apply()
            self.sim.log(cid, "added", ctype)
            return inst
    # <<< feature: add_component

    # >>> feature: remove_component
    def remove_component(self, component_id: str) -> dict:
        with self.lock:
            self._component(component_id)
            self.plant.components = [c for c in self.plant.components if c.id != component_id]
            self.plant.connections = [c for c in self.plant.connections
                                      if component_id not in (c.source, c.target)]
            self._apply()
            return {"removed": component_id}
    # <<< feature: remove_component

    # >>> feature: move_component
    def move_component(self, component_id: str, x: float, y: float) -> ComponentInstance:
        with self.lock:
            c = self._component(component_id)
            c.position = Position(x=x, y=y)
            return c
    # <<< feature: move_component

    # >>> feature: connect
    def connect(self, source: str, target: str) -> Connection:
        with self.lock:
            src, tgt = self._component(source), self._component(target)
            if not CATALOG[src.type].has_output:
                raise ServiceError("invalid", f"'{source}' ({src.type}) has no output")
            if not CATALOG[tgt.type].has_input:
                raise ServiceError("invalid", f"'{target}' ({tgt.type}) has no input")
            if source == target:
                raise ServiceError("invalid", "cannot connect a component to itself")
            conn = Connection(source=source, target=target)
            if conn in self.plant.connections:
                raise ServiceError("conflict", f"connection {source}->{target} already exists")
            self.plant.connections.append(conn)
            self._apply()
            return conn

    def disconnect(self, source: str, target: str) -> dict:
        with self.lock:
            conn = Connection(source=source, target=target)
            if conn not in self.plant.connections:
                raise ServiceError("not_found", f"connection {source}->{target} does not exist")
            self.plant.connections.remove(conn)
            self._apply()
            return {"removed": f"{source}->{target}"}
    # <<< feature: connect

    # >>> feature: set_param
    def set_param(self, component_id: str, param: str, value: Any) -> ComponentInstance:
        with self.lock:
            c = self._component(component_id)
            c.params[param] = self._coerce(c.type, param, value)
            self._apply()
            self.sim.log(component_id, "param", f"{param}={c.params[param]}")
            return c
    # <<< feature: set_param

    # >>> feature: import_asset
    def import_asset(self, asset: AssetDefinition | dict, component_id: str | None = None,
                     connect_from: str | None = None, connect_to: str | None = None,
                     x: float = 0.0, y: float = 0.0) -> ComponentInstance:
        try:
            asset = AssetDefinition.model_validate(asset)
        except ValueError as exc:
            raise ServiceError("invalid", f"not a valid asset definition: {exc}")
        iface = asset.plant_interface
        if iface.role == "machine" and not iface.cycle_time_s or iface.role == "buffer" and not iface.capacity:
            raise ServiceError("invalid", "plant_interface incomplete for its role")
        with self.lock:
            for ref in (connect_from, connect_to):
                if ref:
                    self._component(ref)
            cid = component_id or self._next_id(asset.asset_type)
            inst = self.add_component("asset", cid, {}, asset.name, x, y, asset=asset)
            if connect_from:
                self.connect(connect_from, cid)
            if connect_to:
                self.connect(cid, connect_to)
            return inst
    # <<< feature: import_asset

    # >>> feature: sim_control
    def start(self) -> dict:
        with self.lock:
            self.running = True
            self.sim.log("sim", "start")
            return {"running": True}

    def stop(self) -> dict:
        with self.lock:
            self.running = False
            self.sim.log("sim", "stop")
            return {"running": False}

    def reset(self) -> dict:
        with self.lock:
            self.running = False
            self.sim.reset(self.plant)
            return {"running": False, "sim_time_s": 0.0}

    def step(self, seconds: float = 60.0) -> dict:
        if not 0 < seconds <= 7 * 24 * 3600:
            raise ServiceError("invalid", "seconds must be in (0, 604800]")
        with self.lock:
            n = int(seconds)
            for _ in range(n):
                self.sim.step(1.0)
            if seconds - n > 0:
                self.sim.step(seconds - n)
            return {"sim_time_s": self.sim.time}

    def set_speed(self, speed: float) -> dict:
        if not 0 < speed <= 10000:
            raise ServiceError("invalid", "speed must be in (0, 10000]")
        with self.lock:
            self.speed = float(speed)
            return {"speed": self.speed}
    # <<< feature: sim_control

    # >>> feature: get_state
    def state(self, include_events: bool = True) -> SimState:
        with self.lock:
            nodes = self.sim.nodes.values()
            sinks = [n for n in nodes if n.type == "sink"]
            produced = sum(n.processed for n in sinks)
            t = self.sim.time
            return SimState(
                plant_name=self.plant.name, running=self.running, sim_time_s=round(t, 1), speed=self.speed,
                produced=produced, throughput_per_h=round(produced / t * 3600, 2) if t else 0.0,
                wip=sum(n.queue for n in nodes), energy_kwh=round(sum(n.energy_kwh for n in nodes), 3),
                components=[n.to_state() for n in nodes],
                events=list(self.sim.events)[-30:] if include_events else [])
    # <<< feature: get_state

    # >>> feature: component_command
    def command(self, component_id: str, command: str) -> dict:
        if command not in ("start", "stop"):
            raise ServiceError("invalid", f"unknown command '{command}' (start|stop)")
        with self.lock:
            self._component(component_id)
            node = self.sim.nodes[component_id]
            node.enabled = command == "start"
            self.sim.log(component_id, command)
            return {"id": component_id, "state": node.display_state()}
    # <<< feature: component_command

    # >>> feature: fault
    def inject_fault(self, component_id: str, reason: str = "manual") -> dict:
        with self.lock:
            self._component(component_id)
            node = self.sim.nodes[component_id]
            self.sim.set_fault(node, reason or "manual")
            return {"id": component_id, "state": node.display_state(), "fault": node.fault}

    def clear_fault(self, component_id: str) -> dict:
        with self.lock:
            self._component(component_id)
            node = self.sim.nodes[component_id]
            if node.fault is None:
                raise ServiceError("conflict", f"component '{component_id}' has no active fault")
            node.fault = None
            self.sim.log(component_id, "fault_cleared")
            return {"id": component_id, "state": node.display_state()}
    # <<< feature: fault

    # >>> feature: emergency_stop
    def emergency_stop(self, reason: str = "operator") -> dict:
        """Alle Komponenten sofort stoppen und die Simulation anhalten."""
        with self.lock:
            for node in self.sim.nodes.values():
                node.enabled = False
            self.running = False
            self.sim.log("sim", "emergency_stop", reason)
            return {"stopped": sorted(self.sim.nodes), "running": False, "reason": reason}
    # <<< feature: emergency_stop

    # -- Hintergrundschleife -------------------------------------------------------
    async def run_forever(self) -> None:
        while True:
            await asyncio.sleep(self.TICK_REAL_S)
            if not self.running:
                continue
            with self.lock:
                sim_seconds = min(self.speed * self.TICK_REAL_S, 3600)
                whole = int(sim_seconds)
                for _ in range(whole):
                    self.sim.step(1.0)
                if sim_seconds - whole > 1e-9:
                    self.sim.step(sim_seconds - whole)


def dump_plant(plant: PlantDefinition) -> str:
    return json.dumps(plant.model_dump(), indent=2, ensure_ascii=False)
