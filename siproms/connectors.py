"""SIPROMS -> SISIT: ein exportiertes Asset in die laufende Anlage einbinden.

Je Interop-Variante eine Implementierung mit identischer Signatur.
"""
from __future__ import annotations

import time
from typing import Any

from common.agent_client import ask_agent
from common.config import app_url
from common.http import shared_client
from common.mcp_util import mcp_call

from .core.service import AssetService


# >>> feature: publish_asset [rest]
async def publish_rest(svc: AssetService, asset_id: str, component_id: str | None = None,
                       connect_from: str | None = None, connect_to: str | None = None) -> dict[str, Any]:
    asset = svc.export_asset(asset_id).model_dump()
    body = {"asset": asset, "component_id": component_id, "connect_from": connect_from, "connect_to": connect_to}
    r = await shared_client().post(app_url("sisit") + "/api/assets", json=body, timeout=30)
    if r.status_code >= 400:
        return {"ok": False, "error": r.json()}
    return {"ok": True, "result": r.json()}
# <<< feature: publish_asset


# >>> feature: publish_asset [mcp]
async def publish_mcp(svc: AssetService, asset_id: str, component_id: str | None = None,
                      connect_from: str | None = None, connect_to: str | None = None) -> dict[str, Any]:
    asset = svc.export_asset(asset_id).model_dump()
    args = {"asset": asset, "component_id": component_id, "connect_from": connect_from, "connect_to": connect_to}
    try:
        result = await mcp_call(app_url("sisit"), "import_asset", {k: v for k, v in args.items() if v is not None})
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "result": result}
# <<< feature: publish_asset


# >>> feature: publish_asset [agent]
async def publish_agent(svc: AssetService, asset_id: str, component_id: str | None = None,
                        connect_from: str | None = None, connect_to: str | None = None) -> dict[str, Any]:
    svc.get_asset(asset_id)  # früher Fehler, falls unbekannt
    extra = ", ".join(f"{k}={v}" for k, v in (("component_id", component_id), ("connect_from", connect_from),
                                               ("connect_to", connect_to)) if v)
    message = (f"Exportiere das Asset asset_id={asset_id} und lass es von SISIT als Komponente in die Anlage "
               f"importieren{' (' + extra + ')' if extra else ''}. Übergib die vollständige AssetDefinition.")
    return await ask_agent(app_url("siproms"), message)
# <<< feature: publish_asset


PUBLISHERS = {"rest": publish_rest, "mcp": publish_mcp, "agent": publish_agent}


async def publish(channel: str, svc: AssetService, **kwargs) -> dict[str, Any]:
    if channel not in PUBLISHERS:
        raise ValueError(f"unknown channel '{channel}' (rest|mcp|agent)")
    t0 = time.perf_counter()
    result = await PUBLISHERS[channel](svc, **kwargs)
    result["channel"] = channel
    result["duration_ms"] = round((time.perf_counter() - t0) * 1000, 2)
    return result
