"""SIPROMS – Variante A: REST-Schnittstelle."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from .core.service import AssetService


# >>> feature: create_asset
class NewAsset(BaseModel):
    asset_type: str
    name: str = ""
    params: dict[str, float] = Field(default_factory=dict)
# <<< feature: create_asset


# >>> feature: update_asset
class ParamsBody(BaseModel):
    params: dict[str, float]
# <<< feature: update_asset


# >>> feature: simulate_asset
class SimulateBody(BaseModel):
    duration_s: float = 600.0
    inputs: dict[str, Any] = Field(default_factory=dict)
    dt: float | None = None
    samples: int = 200
    summary_only: bool = False
# <<< feature: simulate_asset


def rest_router(svc: AssetService) -> APIRouter:
    r = APIRouter(prefix="/api", tags=["rest"])

    # >>> feature: asset_types
    @r.get("/asset-types")
    async def asset_types():
        return svc.asset_types()
    # <<< feature: asset_types

    # >>> feature: create_asset
    @r.post("/assets", status_code=201)
    async def create_asset(body: NewAsset):
        return svc.create_asset(body.asset_type, body.name, body.params)
    # <<< feature: create_asset

    # >>> feature: list_assets
    @r.get("/assets")
    async def list_assets():
        return svc.list_assets()

    @r.get("/assets/{asset_id}")
    async def get_asset(asset_id: str):
        return svc.get_asset(asset_id)
    # <<< feature: list_assets

    # >>> feature: update_asset
    @r.patch("/assets/{asset_id}/params")
    async def update_params(asset_id: str, body: ParamsBody):
        return svc.update_params(asset_id, body.params)
    # <<< feature: update_asset

    # >>> feature: delete_asset
    @r.delete("/assets/{asset_id}")
    async def delete_asset(asset_id: str):
        return svc.delete_asset(asset_id)
    # <<< feature: delete_asset

    # >>> feature: simulate_asset
    @r.post("/assets/{asset_id}/simulate")
    async def simulate(asset_id: str, body: SimulateBody):
        return svc.simulate(asset_id, body.duration_s, body.inputs, body.dt, body.samples, body.summary_only)
    # <<< feature: simulate_asset

    # >>> feature: export_asset
    @r.get("/assets/{asset_id}/export")
    async def export_asset(asset_id: str):
        return svc.export_asset(asset_id)
    # <<< feature: export_asset

    return r
