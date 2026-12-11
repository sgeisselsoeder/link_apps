"""SIPROMS – device_sim. Start: uvicorn siproms.app:app --port 8102"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from common.agent import agent_router
from common.mcp_util import mount_mcp
from common.schemas import ServiceError
from common.web import setup_web

from .agent import build_agent
from .api_mcp import build_mcp
from .api_rest import rest_router
from .connectors import publish
from .core.service import AssetService

STATIC = Path(__file__).parent / "static"


class PublishBody(BaseModel):
    channel: str = "rest"
    component_id: str | None = None
    connect_from: str | None = None
    connect_to: str | None = None


def create_app(service: AssetService | None = None) -> FastAPI:
    svc = service or AssetService()
    app = FastAPI(title="SIPROMS – Device Simulator")
    app.state.service = svc

    @app.exception_handler(ServiceError)
    async def service_error(_req: Request, exc: ServiceError):
        return JSONResponse(status_code=exc.http_status, content=exc.to_dict())

    mcp = build_mcp(svc)
    app.include_router(rest_router(svc))                 # Variante A
    mount_mcp(app, mcp)                                  # Variante B
    app.include_router(agent_router(build_agent(mcp)))   # Variante C

    # Integrationsaktion: Asset an SISIT übergeben (Kanal wählbar)
    @app.post("/api/assets/{asset_id}/publish")
    async def publish_asset(asset_id: str, body: PublishBody):
        svc.get_asset(asset_id)
        try:
            return await publish(body.channel, svc, asset_id=asset_id, component_id=body.component_id,
                                 connect_from=body.connect_from, connect_to=body.connect_to)
        except ValueError as exc:
            raise ServiceError("invalid", str(exc))

    @app.get("/health")
    async def health():
        return {"app": "siproms", "ok": True}

    setup_web(app)
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/")
    async def index():
        return FileResponse(STATIC / "index.html")

    return app


app = create_app()
