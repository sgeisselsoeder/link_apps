"""LLM-Zugriff für die Agenten (Variante C).

Produktiv: ein OpenAI-kompatibler Endpunkt (LiteLLM-Proxy vor vLLM),
konfiguriert über LLM_BASE_URL / LLM_MODEL / LLM_API_KEY.

Hinweis für vLLM: Tool-Calls brauchen beim Serverstart
``--enable-auto-tool-choice --tool-call-parser <parser>`` (z. B. hermes,
llama3_json, mistral). Fehlt das, liefert das Modell Tool-Calls oft als
JSON im Text – `_recover_tool_calls` fängt die gängigsten Fälle ab und
zählt sie in den Metriken als "recovered".

Für Tests/CI gibt es LLM_MODE=mock: ein regelbasierter Planer, der nur
die Demo-Werkzeuge versteht. Messwerte im Mock-Modus sagen etwas über den
Protokoll-Overhead, nicht über LLM-Qualität.
"""
from __future__ import annotations

import json
import re
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from .config import LLMConfig


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]
    raw_arguments: str = ""
    parse_error: str | None = None


@dataclass
class LLMResponse:
    content: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    duration_ms: float = 0.0
    recovered: bool = False  # Tool-Call aus Freitext rekonstruiert


class ChatModel:
    async def complete(self, messages: list[dict], tools: list[dict]) -> LLMResponse:  # pragma: no cover
        raise NotImplementedError


def make_chat_model(app: str | None = None) -> ChatModel:
    cfg = LLMConfig.for_app(app)
    if cfg.mode == "mock":
        from .llm_mock import MockChatModel

        return MockChatModel()
    return OpenAICompatibleChatModel(cfg)


# ---------------------------------------------------------------------------
# OpenAI-kompatibel (vLLM / LiteLLM)
# ---------------------------------------------------------------------------
class OpenAICompatibleChatModel(ChatModel):
    def __init__(self, cfg: LLMConfig):
        from openai import AsyncOpenAI

        self.cfg = cfg
        self.client = AsyncOpenAI(base_url=cfg.base_url, api_key=cfg.api_key, timeout=cfg.timeout_s, max_retries=1)

    async def complete(self, messages: list[dict], tools: list[dict]) -> LLMResponse:
        t0 = time.perf_counter()
        kwargs: dict[str, Any] = dict(model=self.cfg.model, messages=messages, temperature=self.cfg.temperature)
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        resp = await self.client.chat.completions.create(**kwargs)
        msg = resp.choices[0].message
        calls: list[ToolCall] = []
        for tc in msg.tool_calls or []:
            raw = tc.function.arguments or "{}"
            try:
                args = json.loads(raw) if raw.strip() else {}
                err = None
            except json.JSONDecodeError as exc:
                args, err = {}, f"invalid JSON arguments: {exc}"
            calls.append(ToolCall(id=tc.id or _new_id(), name=tc.function.name, arguments=args, raw_arguments=raw, parse_error=err))
        content = msg.content or ""
        recovered = False
        if not calls and tools:
            calls = _recover_tool_calls(content, {t["function"]["name"] for t in tools})
            recovered = bool(calls)
        usage = resp.usage
        return LLMResponse(
            content=content,
            tool_calls=calls,
            prompt_tokens=getattr(usage, "prompt_tokens", 0) or 0,
            completion_tokens=getattr(usage, "completion_tokens", 0) or 0,
            duration_ms=(time.perf_counter() - t0) * 1000,
            recovered=recovered,
        )


def _new_id() -> str:
    return "call_" + uuid.uuid4().hex[:12]


_JSON_BLOCK = re.compile(r"\{.*\}", re.S)


def _recover_tool_calls(text: str, tool_names: set[str]) -> list[ToolCall]:
    """Tool-Call aus Freitext wie '<tool_call>{"name":..,"arguments":..}</tool_call>'."""
    match = _JSON_BLOCK.search(text or "")
    if not match:
        return []
    try:
        obj = json.loads(match.group(0))
    except json.JSONDecodeError:
        return []
    items = obj if isinstance(obj, list) else [obj]
    calls = []
    for item in items:
        if not isinstance(item, dict):
            continue
        name = item.get("name") or item.get("function", {}).get("name")
        args = item.get("arguments") or item.get("parameters") or {}
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                continue
        if name in tool_names:
            calls.append(ToolCall(id=_new_id(), name=name, arguments=args))
    return calls
