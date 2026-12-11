"""Konfiguration über Umgebungsvariablen (optional aus .env)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv() -> None:
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip())


_load_dotenv()


def app_url(app: str) -> str:
    defaults = {"sisit": 8101, "siproms": 8102, "simos": 8103}
    return os.environ.get(f"{app.upper()}_URL", f"http://127.0.0.1:{defaults[app]}").rstrip("/")


def _get(app: str | None, key: str, default: str) -> str:
    if app:
        value = os.environ.get(f"{app.upper()}_{key}")
        if value:
            return value
    return os.environ.get(key, default)


@dataclass(frozen=True)
class LLMConfig:
    mode: str
    base_url: str
    api_key: str
    model: str
    temperature: float
    timeout_s: float
    max_steps: int

    @classmethod
    def for_app(cls, app: str | None = None) -> "LLMConfig":
        return cls(
            mode=_get(app, "LLM_MODE", "openai"),
            base_url=_get(app, "LLM_BASE_URL", "http://localhost:4000/v1"),
            api_key=_get(app, "LLM_API_KEY", "sk-local"),
            model=_get(app, "LLM_MODEL", "local-model"),
            temperature=float(_get(app, "LLM_TEMPERATURE", "0")),
            timeout_s=float(_get(app, "LLM_TIMEOUT_S", "120")),
            max_steps=int(_get(app, "LLM_MAX_STEPS", "8")),
        )
