"""SISIT – Variante A: REST-Schnittstelle."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from common.schemas import AssetDefinition, PlantDefinition

from .core.service import PlantService


# >>> feature: add_component
class NewComponent(BaseModel):
    type: str
    id: str | None = None
    name: str = ""
    params: dict[str, Any] = Field(default_factory=dict)
    x: float = 0.0
    y: float = 0.0
# <<< feature: add_component


# >>> feature: set_param
class ValueBody(BaseModel):
    value: Any
# <<< feature: set_param


# >>> feature: move_component
class XY(BaseModel):
    x: float
    y: float
# <<< feature: move_component


# >>> feature: component_command
class CommandBody(BaseModel):
    command: str
# <<< feature: component_command


# >>> feature: fault
class FaultBody(BaseModel):
    reason: str = "manual"
# <<< feature: fault


# >>> feature: connect
class ConnectionBody(BaseModel):
    source: str
    target: str
# <<< feature: connect


# >>> feature: import_asset
class AssetImport(BaseModel):
    asset: AssetDefinition
    component_id: str | None = None
    connect_from: str | None = None
    connect_to: str | None = None
    x: float = 0.0
    y: float = 0.0
# <<< feature: import_asset


# >>> feature: sim_control
class StepBody(BaseModel):
    seconds: float = 60.0
# <<< feature: sim_control


# >>> feature: sim_control
class SpeedBody(BaseModel):
    speed: float
# <<< feature: sim_control


# >>> feature: emergency_stop
class ReasonBody(BaseModel):
    reason: str = "operator"
# <<< feature: emergency_stop


def rest_router(svc: PlantService) -> APIRouter:
    r = APIRouter(prefix="/api", tags=["rest"])

    # >>> feature: catalog
    @r.get("/catalog")
    async def catalog():
        return svc.catalog()
    # <<< feature: catalog

    # >>> feature: get_plant
    @r.get("/plant")
    async def get_plant():
        return svc.get_plant()
    # <<< feature: get_plant

    # >>> feature: load_plant
    @r.put("/plant")
    async def load_plant(plant: PlantDefinition):
        return svc.load_plant(plant)
    # <<< feature: load_plant

    # >>> feature: add_component
    @r.post("/components", status_code=201)
    async def add_component(body: NewComponent):
        return svc.add_component(body.type, body.id, body.params, body.name, body.x, body.y)
    # <<< feature: add_component

    # >>> feature: remove_component
    @r.delete("/components/{component_id}")
    async def remove_component(component_id: str):
        return svc.remove_component(component_id)
    # <<< feature: remove_component

    # >>> feature: move_component
    @r.patch("/components/{component_id}/position")
    async def move_component(component_id: str, body: XY):
        return svc.move_component(component_id, body.x, body.y)
    # <<< feature: move_component

    # >>> feature: set_param
    @r.put("/components/{component_id}/params/{param}")
    async def set_param(component_id: str, param: str, body: ValueBody):
        return svc.set_param(component_id, param, body.value)
    # <<< feature: set_param

    # >>> feature: component_command
    @r.post("/components/{component_id}/command")
    async def command(component_id: str, body: CommandBody):
        return svc.command(component_id, body.command)
    # <<< feature: component_command

    # >>> feature: fault
    @r.post("/components/{component_id}/fault")
    async def inject_fault(component_id: str, body: FaultBody):
        return svc.inject_fault(component_id, body.reason)

    @r.delete("/components/{component_id}/fault")
    async def clear_fault(component_id: str):
        return svc.clear_fault(component_id)
    # <<< feature: fault

    # >>> feature: connect
    @r.post("/connections", status_code=201)
    async def connect(body: ConnectionBody):
        return svc.connect(body.source, body.target)

    @r.delete("/connections")
    async def disconnect(source: str, target: str):
        return svc.disconnect(source, target)
    # <<< feature: connect

    # >>> feature: import_asset
    @r.post("/assets", status_code=201)
    async def import_asset(body: AssetImport):
        return svc.import_asset(body.asset, body.component_id, body.connect_from, body.connect_to, body.x, body.y)
    # <<< feature: import_asset

    # >>> feature: sim_control
    @r.post("/sim/start")
    async def start():
        return svc.start()

    @r.post("/sim/stop")
    async def stop():
        return svc.stop()

    @r.post("/sim/reset")
    async def reset():
        return svc.reset()

    @r.post("/sim/step")
    async def step(body: StepBody):
        return svc.step(body.seconds)

    @r.put("/sim/speed")
    async def speed(body: SpeedBody):
        return svc.set_speed(body.speed)
    # <<< feature: sim_control

    # >>> feature: get_state
    @r.get("/state")
    async def state(events: bool = True):
        return svc.state(include_events=events)
    # <<< feature: get_state

    # >>> feature: emergency_stop
    @r.post("/emergency-stop")
    async def emergency_stop(body: ReasonBody):
        return svc.emergency_stop(body.reason)
    # <<< feature: emergency_stop

    return r
