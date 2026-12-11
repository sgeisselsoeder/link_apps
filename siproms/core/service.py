"""SIPROMS-Fachlogik: Assets anlegen, parametrieren, simulieren, exportieren."""
from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Any

from common.schemas import AssetDefinition, ServiceError, now_iso

from .models import MODELS, AssetModel


@dataclass
class AssetRecord:
    asset_id: str
    name: str
    model: AssetModel
    created_at: str

    def summary(self) -> dict[str, Any]:
        return {"asset_id": self.asset_id, "name": self.name, "asset_type": self.model.asset_type,
                "parameters": dict(self.model.p), "operating_point": self.model.operating_point(),
                "created_at": self.created_at}


class AssetService:
    def __init__(self, seed_demo: bool = True):
        self.lock = threading.RLock()
        self.assets: dict[str, AssetRecord] = {}
        if seed_demo:
            self.create_asset("motor_drive", "Antrieb Presse")
            self.create_asset("pump", "Kühlmittelpumpe")
            self.create_asset("tank", "Pufferbehälter")

    def _get(self, asset_id: str) -> AssetRecord:
        try:
            return self.assets[asset_id]
        except KeyError:
            raise ServiceError("not_found", f"asset '{asset_id}' does not exist (known: {sorted(self.assets)})")

    # >>> feature: asset_types
    def asset_types(self) -> list[dict]:
        return [{"asset_type": m.asset_type, "label": m.label, "description": m.description,
                 "params": [s.model_dump() for s in m.PARAMS], "inputs": m.INPUTS} for m in MODELS.values()]
    # <<< feature: asset_types

    # >>> feature: create_asset
    def create_asset(self, asset_type: str, name: str = "", params: dict[str, float] | None = None) -> dict:
        if asset_type not in MODELS:
            raise ServiceError("invalid", f"unknown asset type '{asset_type}' (known: {sorted(MODELS)})")
        try:
            model = MODELS[asset_type](params)
        except ValueError as exc:
            raise ServiceError("invalid", str(exc))
        with self.lock:
            i = 1
            while f"{asset_type}_{i}" in self.assets:
                i += 1
            aid = f"{asset_type}_{i}"
            self.assets[aid] = AssetRecord(aid, name or aid, model, now_iso())
            return self.assets[aid].summary()
    # <<< feature: create_asset

    # >>> feature: list_assets
    def list_assets(self) -> list[dict]:
        with self.lock:
            return [r.summary() for r in self.assets.values()]

    def get_asset(self, asset_id: str) -> dict:
        with self.lock:
            return self._get(asset_id).summary()
    # <<< feature: list_assets

    # >>> feature: update_asset
    def update_params(self, asset_id: str, params: dict[str, float]) -> dict:
        with self.lock:
            rec = self._get(asset_id)
            try:
                rec.model.update(params)
            except (ValueError, TypeError) as exc:
                raise ServiceError("invalid", str(exc))
            return rec.summary()
    # <<< feature: update_asset

    # >>> feature: delete_asset
    def delete_asset(self, asset_id: str) -> dict:
        with self.lock:
            self._get(asset_id)
            del self.assets[asset_id]
            return {"deleted": asset_id}
    # <<< feature: delete_asset

    # >>> feature: simulate_asset
    def simulate(self, asset_id: str, duration_s: float = 600.0, inputs: dict[str, Any] | None = None,
                 dt: float | None = None, samples: int = 200, summary_only: bool = False) -> dict:
        if not 0 < duration_s <= 24 * 3600:
            raise ServiceError("invalid", "duration_s must be in (0, 86400]")
        with self.lock:
            rec = self._get(asset_id)
            try:
                result = rec.model.simulate(duration_s, inputs, dt, samples)
            except (ValueError, TypeError) as exc:
                raise ServiceError("invalid", str(exc))
        result["asset_id"] = asset_id
        if summary_only:
            return {"asset_id": asset_id, "summary": result["summary"]}
        return result
    # <<< feature: simulate_asset

    # >>> feature: export_asset
    def export_asset(self, asset_id: str) -> AssetDefinition:
        with self.lock:
            rec = self._get(asset_id)
            return AssetDefinition(asset_id=rec.asset_id, name=rec.name, asset_type=rec.model.asset_type,
                                   parameters=dict(rec.model.p), operating_point=rec.model.operating_point(),
                                   plant_interface=rec.model.plant_interface())
    # <<< feature: export_asset
