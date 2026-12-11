"""SIMOS – eigene REST-Schnittstelle (für UI, Benchmark und andere Apps)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from common.agent_client import ask_agent
from common.config import app_url

from .core.service import ACTIONS, OperatorService


class OpBody(BaseModel):
    channel: str = "rest"
    args: dict[str, Any] = Field(default_factory=dict)
    operator: str = "operator"


class ChatBody(BaseModel):
    message: str
    context_id: str | None = None


def rest_router(svc: OperatorService) -> APIRouter:
    r = APIRouter(prefix="/api", tags=["rest"])

    @r.get("/actions")
    async def actions():
        return {name: sorted(args) for name, (_m, args) in ACTIONS.items()}

    @r.post("/ops/{action}")
    async def op(action: str, body: OpBody):
        return await svc.execute(body.channel, action, body.args, body.operator)

    # >>> feature: journal
    @r.get("/journal")
    async def journal(limit: int = 50):
        return svc.get_journal(limit)
    # <<< feature: journal

    # >>> feature: alarms
    @r.get("/alarms")
    async def alarms():
        return svc.alarms()
    # <<< feature: alarms

    @r.post("/chat")
    async def chat(body: ChatBody):
        """Freitext an den eigenen SIMOS-Agenten (Variante C, interaktiv)."""
        return await ask_agent(app_url("simos"), body.message, body.context_id)

    return r
