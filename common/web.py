"""Gemeinsame Web-Einstellungen: CORS (Demo: alle Origins) und Basis-Stylesheet unter /common."""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

COMMON_STATIC = Path(__file__).parent / "static"


def setup_web(app: FastAPI) -> None:
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
    app.mount("/common", StaticFiles(directory=COMMON_STATIC), name="common")

    @app.get("/api/peers", tags=["meta"])
    async def peers():
        from .config import app_url

        return {name: app_url(name) for name in ("sisit", "siproms", "simos")}
