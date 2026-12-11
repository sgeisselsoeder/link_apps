"""SISIT – plant_sim. Start: uvicorn sisit.app:app --port 8101"""
from __future__ import annotations

import asyncio
import contextlib
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from common.agent import agent_router
from common.mcp_util import mount_mcp
from common.schemas import ServiceError
from common.web import setup_web

from .agent import build_agent
from .api_mcp import build_mcp
from .api_rest import rest_router
from .core.service import PlantService

STATIC = Path(__file__).parent / "static"


def create_app(service: PlantService | None = None) -> FastAPI:
    svc = service or PlantService()

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI):
        task = asyncio.create_task(svc.run_forever())
        yield
        task.cancel()

    app = FastAPI(title="SISIT – Plant Simulator", lifespan=lifespan)
    app.state.service = svc

    @app.exception_handler(ServiceError)
    async def service_error(_req: Request, exc: ServiceError):
        return JSONResponse(status_code=exc.http_status, content=exc.to_dict())

    mcp = build_mcp(svc)
    app.include_router(rest_router(svc))                 # Variante A
    mount_mcp(app, mcp)                                  # Variante B
    app.include_router(agent_router(build_agent(mcp)))   # Variante C

    @app.get("/health")
    async def health():
        return {"app": "sisit", "ok": True}

    setup_web(app)
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/")
    async def index():
        return FileResponse(STATIC / "index.html")

    return app


app = create_app()
