"""Allereinfachste diskrete Materialflusssimulation (fester Zeitschritt).

Teile werden nicht als Objekte verfolgt, sondern als Zähler bzw. Positionen.
Jede Komponente bietet ``accept()`` (nimmt ein Teil von stromaufwärts an)
und ``step(dt)`` (interne Verarbeitung, schiebt fertige Teile weiter).
"""
from __future__ import annotations

import random
from collections import deque
from typing import Any

from common.schemas import ComponentInstance, ComponentState, PlantDefinition

from .catalog import default_params


class Node:
    def __init__(self, inst: ComponentInstance, sim: "Simulation"):
        self.id = inst.id
        self.type = inst.type
        self.sim = sim
        self.enabled = True
        self.fault: str | None = None
        self.processed = 0
        self.busy_time = 0.0
        self.blocked_time = 0.0
        self.energy_kwh = 0.0
        self.params: dict[str, Any] = {}
        self.configure(inst)

    def configure(self, inst: ComponentInstance) -> None:
        self.params = {**default_params(inst.type), **inst.params}

    @property
    def active(self) -> bool:
        return self.enabled and self.fault is None

    def accept(self) -> bool:
        return False

    def step(self, dt: float) -> None:
        pass

    @property
    def queue(self) -> int:
        return 0

    def display_state(self) -> str:
        if self.fault:
            return "fault"
        if not self.enabled:
            return "stopped"
        return "running"

    def temperature(self) -> float | None:
        return None

    def to_state(self) -> ComponentState:
        t = self.sim.time or 1.0
        return ComponentState(id=self.id, type=self.type, state=self.display_state(), fault=self.fault,
                              queue=self.queue, processed=self.processed,
                              utilization=round(min(self.busy_time / t, 1.0), 3),
                              energy_kwh=round(self.energy_kwh, 3), temperature_c=self.temperature(),
                              params=dict(self.params))


class Source(Node):
    def __init__(self, inst, sim):
        super().__init__(inst, sim)
        self.acc = 0.0

    def step(self, dt):
        if not self.active:
            return
        self.acc += float(self.params["rate_per_min"]) / 60.0 * dt
        while self.acc >= 1.0:
            if self.sim.push(self):
                self.acc -= 1.0
                self.processed += 1
            else:
                self.blocked_time += dt
                self.acc = min(self.acc, 1.0)
                break


class Conveyor(Node):
    def __init__(self, inst, sim):
        super().__init__(inst, sim)
        self.items: list[float] = []  # zurückgelegter Weg je Teil (m)

    @property
    def queue(self):
        return len(self.items)

    def accept(self):
        if self.active and len(self.items) < int(self.params["capacity"]):
            self.items.append(0.0)
            return True
        return False

    def step(self, dt):
        if not self.active:
            return
        speed, length = float(self.params["speed_m_s"]), float(self.params["length_m"])
        if self.items:
            self.busy_time += dt
        self.items = [min(p + speed * dt, length) for p in self.items]
        while self.items and self.items[0] >= length:
            if self.sim.push(self):
                self.items.pop(0)
                self.processed += 1
            else:
                self.blocked_time += dt
                break


class Machine(Node):
    def __init__(self, inst, sim):
        super().__init__(inst, sim)
        self.holding = False
        self.done = False
        self.remaining = 0.0

    @property
    def queue(self):
        return int(self.holding)

    def cycle_time(self) -> float:
        return float(self.params["cycle_time_s"])

    def power_kw(self) -> float:
        return float(self.params["power_kw"])

    def mtbf_h(self) -> float:
        return float(self.params.get("mtbf_h", 0) or 0)

    def accept(self):
        if self.active and not self.holding:
            self.holding, self.done, self.remaining = True, False, self.cycle_time()
            return True
        return False

    def step(self, dt):
        busy = self.active and self.holding and not self.done
        self.thermal(dt, busy)
        if not self.active:
            return
        if busy:
            self.remaining -= dt
            self.busy_time += dt
            self.energy_kwh += self.power_kw() * dt / 3600
            mtbf = self.mtbf_h()
            if mtbf > 0 and self.sim.rng.random() < dt / (mtbf * 3600):
                self.sim.set_fault(self, "random_failure")
                return
            if self.remaining <= 0:
                self.done = True
        if self.done:
            if self.sim.push(self):
                self.holding = self.done = False
                self.processed += 1
            else:
                self.blocked_time += dt

    def thermal(self, dt: float, busy: bool) -> None:
        pass


class AssetMachine(Machine):
    """Maschine, deren Verhalten aus dem SIPROMS-plant_interface stammt."""

    def __init__(self, inst, sim):
        self.iface = inst.asset.plant_interface  # type: ignore[union-attr]
        th = self.iface.thermal
        self.temp = th.ambient_c if th else None
        super().__init__(inst, sim)

    def load(self) -> float:
        return max(float(self.params.get("load", 1.0)), 0.01)

    def cycle_time(self):
        return float(self.iface.cycle_time_s or 1.0) / self.load()

    def power_kw(self):
        return self.iface.power_kw * self.load() ** 2

    def mtbf_h(self):
        return 0.0

    def thermal(self, dt, busy):
        th = self.iface.thermal
        if th is None or self.temp is None:
            return
        target = th.ambient_c + (th.temp_rise_k_at_nominal * self.load() ** 2 if busy else 0.0)
        self.temp += (target - self.temp) * min(dt / th.tau_s, 1.0)
        if self.temp > th.max_temp_c and self.fault is None:
            self.sim.set_fault(self, "overtemperature")

    def temperature(self):
        return None if self.temp is None else round(self.temp, 2)


class Buffer(Node):
    def __init__(self, inst, sim):
        super().__init__(inst, sim)
        self.count = 0

    @property
    def queue(self):
        return self.count

    def capacity(self) -> int:
        return int(self.params["capacity"])

    def accept(self):
        if self.active and self.count < self.capacity():
            self.count += 1
            return True
        return False

    def step(self, dt):
        if not self.active:
            return
        if self.count:
            self.busy_time += dt
        while self.count > 0 and self.sim.push(self):
            self.count -= 1
            self.processed += 1


class AssetBuffer(Buffer):
    def __init__(self, inst, sim):
        self.iface = inst.asset.plant_interface  # type: ignore[union-attr]
        super().__init__(inst, sim)

    def capacity(self):
        return int(self.iface.capacity or 1)


class Sink(Node):
    def accept(self):
        if self.active:
            self.processed += 1
            return True
        return False


def make_node(inst: ComponentInstance, sim: "Simulation") -> Node:
    if inst.type == "asset":
        if inst.asset is None:
            raise ValueError("asset component requires an asset definition")
        cls = AssetMachine if inst.asset.plant_interface.role == "machine" else AssetBuffer
        return cls(inst, sim)
    return {"source": Source, "conveyor": Conveyor, "machine": Machine, "buffer": Buffer, "sink": Sink}[inst.type](inst, sim)


class Simulation:
    def __init__(self, seed: int = 42):
        self.time = 0.0
        self.rng = random.Random(seed)
        self.nodes: dict[str, Node] = {}
        self.succ: dict[str, list[str]] = {}
        self._rr: dict[str, int] = {}
        self.order: list[str] = []
        self.events: deque[dict[str, Any]] = deque(maxlen=200)

    def rebuild(self, plant: PlantDefinition) -> None:
        """Struktur übernehmen; bestehende Laufzeitobjekte bleiben erhalten."""
        new_nodes: dict[str, Node] = {}
        for inst in plant.components:
            node = self.nodes.get(inst.id)
            if node is not None and node.type == inst.type and inst.type != "asset":
                node.configure(inst)
            elif node is not None and inst.type == "asset" and getattr(node, "iface", None) == inst.asset.plant_interface:
                node.configure(inst)
            else:
                node = make_node(inst, self)
            new_nodes[inst.id] = node
        self.nodes = new_nodes
        self.succ = {cid: [] for cid in self.nodes}
        for c in plant.connections:
            if c.source in self.nodes and c.target in self.nodes:
                self.succ[c.source].append(c.target)
        self.order = self._downstream_first()

    def _downstream_first(self) -> list[str]:
        seen, order = set(), []

        def visit(n: str) -> None:
            if n in seen:
                return
            seen.add(n)
            for s in self.succ.get(n, []):
                visit(s)
            order.append(n)  # Post-Order: Nachfolger zuerst

        for n in self.nodes:
            visit(n)
        return order

    def push(self, node: Node) -> bool:
        targets = self.succ.get(node.id, [])
        if not targets:
            return False
        start = self._rr.get(node.id, 0)
        for i in range(len(targets)):
            tgt = self.nodes[targets[(start + i) % len(targets)]]
            if tgt.accept():
                self._rr[node.id] = (start + i + 1) % len(targets)
                return True
        return False

    def set_fault(self, node: Node, reason: str) -> None:
        node.fault = reason
        self.log(node.id, "fault", reason)

    def log(self, component: str, event: str, detail: str = "") -> None:
        self.events.append({"t": round(self.time, 1), "component": component, "event": event, "detail": detail})

    def step(self, dt: float = 1.0) -> None:
        for nid in self.order:
            self.nodes[nid].step(dt)
        self.time += dt

    def reset(self, plant: PlantDefinition) -> None:
        seed = 42
        self.__init__(seed)
        self.rebuild(plant)
