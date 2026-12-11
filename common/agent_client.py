"""Client-Seite der Variante C: eine Nachricht an einen (eigenen oder fremden) Agenten senden."""
from __future__ import annotations

from typing import Any

import httpx

from .config import LLMConfig
from .http import shared_client


async def ask_agent(base_url: str, message: str, context_id: str | None = None,
                    timeout: float | None = None) -> dict[str, Any]:
    timeout = timeout or LLMConfig.for_app().timeout_s * 4
    try:
        r = await shared_client().post(base_url.rstrip("/") + "/agent/message",
                                       json={"message": message, "context_id": context_id}, timeout=timeout)
    except httpx.HTTPError as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}", "reply": ""}
    if r.status_code >= 400:
        return {"ok": False, "error": r.text[:500], "reply": ""}
    data = r.json()
    return {"ok": bool(data.get("ok")), "reply": data.get("reply", ""), "trace": data.get("trace", {}),
            "context_id": data.get("context_id")}
