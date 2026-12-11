"""Generische Agenten-Runtime (Variante C).

Jede App erzeugt *einen* Agenten:
  * lokale Werkzeuge = die MCP-Tools der eigenen App (in-process aufgerufen),
  * Peer-Werkzeug  = ``ask_agent(agent, message)``, um andere App-Agenten
    in natürlicher Sprache anzusprechen.

Protokoll zwischen Agenten ("a2a-lite", angelehnt an Google A2A, aber
bewusst minimal und *nicht* spec-konform):
  GET  /.well-known/agent.json   -> Agent Card (Name, Beschreibung, Skills)
  POST /agent/message            -> {"message": str, "context_id": str?}
                                  <- {"ok", "reply", "context_id", "trace"}
"""
from __future__ import annotations

import json
import time
import uuid
from collections import OrderedDict
from dataclasses import asdict, dataclass, field
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .config import LLMConfig
from .http import shared_client
from .llm import ChatModel, make_chat_model

PROTOCOL = "a2a-lite/0.1"
MAX_TOOL_RESULT_CHARS = 6000


@dataclass
class ToolTrace:
    name: str
    arguments: dict[str, Any]
    ok: bool
    duration_ms: float
    error: str | None = None


@dataclass
class AgentTrace:
    agent: str
    llm_calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    llm_ms: float = 0.0
    tool_calls: list[ToolTrace] = field(default_factory=list)
    recovered_tool_calls: int = 0
    invalid_tool_args: int = 0
    peer_traces: list[dict] = field(default_factory=list)
    duration_ms: float = 0.0
    steps_exhausted: bool = False

    def totals(self) -> dict[str, Any]:
        """Summe über diesen Agenten und alle angesprochenen Peers."""
        t = {"llm_calls": self.llm_calls, "prompt_tokens": self.prompt_tokens,
             "completion_tokens": self.completion_tokens, "tool_calls": len(self.tool_calls),
             "agents_involved": 1, "recovered_tool_calls": self.recovered_tool_calls,
             "invalid_tool_args": self.invalid_tool_args}
        for p in self.peer_traces:
            for k, v in p.get("totals", {}).items():
                t[k] = t.get(k, 0) + v
        return t

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["totals"] = self.totals()
        return d


class AgentRequest(BaseModel):
    message: str
    context_id: str | None = None


class AgentRuntime:
    def __init__(self, *, name: str, description: str, system_prompt: str, mcp_server: Any | None,
                 peers: dict[str, str] | None = None, model: ChatModel | None = None,
                 max_steps: int | None = None, base_url: str = ""):
        self.name = name
        self.description = description
        self.system_prompt = system_prompt
        self.mcp = mcp_server
        self.peers = peers or {}
        self.model = model or make_chat_model(name)
        self.max_steps = max_steps or LLMConfig.for_app(name).max_steps
        self.base_url = base_url
        self._contexts: OrderedDict[str, list[dict]] = OrderedDict()
        self._tools_cache: list[dict] | None = None

    # -- Werkzeuge -------------------------------------------------------------
    async def tools(self) -> list[dict]:
        if self._tools_cache is None:
            tools: list[dict] = []
            if self.mcp is not None:
                for t in await self.mcp.list_tools():
                    tools.append({"type": "function", "function": {
                        "name": t.name, "description": t.description or "", "parameters": t.input_schema}})
            if self.peers:
                tools.append({"type": "function", "function": {
                    "name": "ask_agent",
                    "description": ("Sende eine Anfrage in natürlicher Sprache an den Agenten einer anderen App "
                                    "und erhalte dessen Antwort. Formuliere vollständig und mit allen IDs/Werten."),
                    "parameters": {"type": "object", "properties": {
                        "agent": {"type": "string", "enum": sorted(self.peers)},
                        "message": {"type": "string"}}, "required": ["agent", "message"]}}})
            self._tools_cache = tools
        return self._tools_cache

    async def card(self) -> dict[str, Any]:
        return {"name": self.name, "description": self.description, "protocol": PROTOCOL,
                "url": self.base_url + "/agent/message",
                "skills": [{"id": t["function"]["name"], "description": t["function"]["description"]}
                           for t in await self.tools() if t["function"]["name"] != "ask_agent"],
                "peers": sorted(self.peers)}

    async def _run_tool(self, name: str, args: dict, trace: AgentTrace) -> str:
        t0 = time.perf_counter()
        try:
            if name == "ask_agent":
                result = await self._ask_peer(args.get("agent", ""), args.get("message", ""), trace)
            elif self.mcp is not None:
                res = await self.mcp.call_tool(name, args)
                result = "\n".join(getattr(c, "text", "") for c in res.content)
            else:
                raise ValueError(f"unknown tool {name}")
            trace.tool_calls.append(ToolTrace(name, args, True, (time.perf_counter() - t0) * 1000))
            return result[:MAX_TOOL_RESULT_CHARS]
        except Exception as exc:  # Fehler gehen als Tool-Ergebnis an das Modell zurück
            msg = str(exc)
            trace.tool_calls.append(ToolTrace(name, args, False, (time.perf_counter() - t0) * 1000, msg))
            return json.dumps({"error": msg})

    async def _ask_peer(self, agent: str, message: str, trace: AgentTrace) -> str:
        if agent not in self.peers:
            raise ValueError(f"unknown agent '{agent}', known: {sorted(self.peers)}")
        r = await shared_client().post(self.peers[agent] + "/agent/message", json={"message": message},
                                       timeout=LLMConfig.for_app(self.name).timeout_s * self.max_steps)
        r.raise_for_status()
        data = r.json()
        trace.peer_traces.append(data.get("trace", {}))
        if not data.get("ok", False):
            raise RuntimeError(f"{agent} agent failed: {data.get('reply')}")
        return data.get("reply", "")

    # -- Hauptschleife ------------------------------------------------------------
    async def handle(self, message: str, context_id: str | None = None) -> dict[str, Any]:
        t_start = time.perf_counter()
        trace = AgentTrace(agent=self.name)
        context_id = context_id or uuid.uuid4().hex
        history = self._contexts.get(context_id, [])
        messages: list[dict] = [{"role": "system", "content": self.system_prompt}, *history,
                                {"role": "user", "content": message}]
        tools = await self.tools()
        reply, ok = "", True
        for _ in range(self.max_steps):
            resp = await self.model.complete(messages, tools)
            trace.llm_calls += 1
            trace.prompt_tokens += resp.prompt_tokens
            trace.completion_tokens += resp.completion_tokens
            trace.llm_ms += resp.duration_ms
            trace.recovered_tool_calls += int(resp.recovered)
            if not resp.tool_calls:
                reply = resp.content
                break
            messages.append({"role": "assistant", "content": resp.content or None, "tool_calls": [
                {"id": c.id, "type": "function", "function": {"name": c.name, "arguments": json.dumps(c.arguments)}}
                for c in resp.tool_calls]})
            for call in resp.tool_calls:
                if call.parse_error:
                    trace.invalid_tool_args += 1
                    result = json.dumps({"error": call.parse_error})
                else:
                    result = await self._run_tool(call.name, call.arguments, trace)
                messages.append({"role": "tool", "tool_call_id": call.id, "content": result})
        else:
            trace.steps_exhausted = True
            ok = False
            reply = "Abgebrochen: maximale Anzahl an Schritten erreicht."
        self._remember(context_id, messages[1:] + [{"role": "assistant", "content": reply}])
        trace.duration_ms = (time.perf_counter() - t_start) * 1000
        return {"ok": ok, "reply": reply, "context_id": context_id, "trace": trace.to_dict()}

    def _remember(self, context_id: str, messages: list[dict]) -> None:
        self._contexts[context_id] = messages[-20:]
        self._contexts.move_to_end(context_id)
        while len(self._contexts) > 100:
            self._contexts.popitem(last=False)


def agent_router(runtime: AgentRuntime) -> APIRouter:
    router = APIRouter(tags=["agent"])

    @router.get("/.well-known/agent.json")
    async def agent_card() -> dict[str, Any]:
        return await runtime.card()

    @router.post("/agent/message")
    async def agent_message(req: AgentRequest) -> dict[str, Any]:
        try:
            return await runtime.handle(req.message, req.context_id)
        except Exception as exc:  # LLM nicht erreichbar etc.
            raise HTTPException(status_code=502, detail=f"agent error: {type(exc).__name__}: {exc}")

    return router


def peers_from_env(self_name: str) -> dict[str, str]:
    from .config import app_url

    return {name: app_url(name) for name in ("sisit", "siproms", "simos") if name != self_name}
