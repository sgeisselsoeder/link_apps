"""Regelbasierter Offline-Ersatz für das LLM (LLM_MODE=mock) – nur für Tests/CI.

Versteht ausschließlich die Demo-Werkzeuge und Formulierungen der Konnektoren.
Messwerte im Mock-Modus zeigen den Protokoll-Overhead der Agentenkette,
nicht die Qualität eines Sprachmodells.
"""
from __future__ import annotations

import json
import re
import time
from typing import Any

from .llm import ChatModel, LLMResponse, ToolCall, _new_id

# ---------------------------------------------------------------------------
# Mock (offline, deterministisch)
# ---------------------------------------------------------------------------
SYNONYMS: dict[str, list[str]] = {
    "get": ["zeige", "lies", "gib", "abfragen", "frage", "wie", "aktuell", "show", "get", "read"],
    "state": ["zustand", "status", "state", "kpi", "kennzahlen", "durchsatz", "throughput"],
    "plant": ["anlage", "plant", "anlagendefinition"],
    "load": ["lade", "load", "ersetze"],
    "start": ["starte", "start", "starten", "anfahren", "einschalten"],
    "stop": ["stoppe", "stop", "anhalten", "halt", "ausschalten"],
    "sim": ["simulation", "sim"],
    "reset": ["zurücksetzen", "reset", "setze zurück"],
    "step": ["schritt", "schritte", "step", "steps", "vorspulen"],
    "set": ["setze", "set", "stelle", "ändere", "change"],
    "param": ["parameter", "param"],
    "command": ["starte", "stoppe", "befehl", "command"],
    "control": ["steuere", "control"],
    "simulation": ["simulation"],
    "inject": ["injiziere", "löse", "inject"],
    "fault": ["fehler", "störung", "fault"],
    "clear": ["quittiere", "behebe", "clear", "entferne die störung"],
    "add": ["füge", "hinzu", "add", "neue"],
    "component": ["komponente", "component"],
    "connect": ["verbinde", "connect", "verbindung"],
    "import": ["importiere", "binde", "import", "einbinden"],
    "asset": ["asset", "assets"],
    "list": ["liste", "list", "alle", "welche"],
    "types": ["typen", "types", "katalog"],
    "create": ["erzeuge", "lege", "create", "anlegen", "neues"],
    "simulate": ["simuliere", "simulate", "simulation", "prüfe", "analysiere"],
    "export": ["exportiere", "export"],
    "publish": ["veröffentliche", "publish", "übertrage", "sende"],
    "emergency": ["not-halt", "nothalt", "notaus", "emergency"],
    "catalog": ["katalog", "catalog", "bausteine"],
}

ID_RE = re.compile(r"\b[a-zA-Z][a-zA-Z0-9]*(?:[_\-][a-zA-Z0-9]+)*[_\-][a-zA-Z0-9]*\d[a-zA-Z0-9]*\b")
NUM_RE = re.compile(r"(?<![\w.])-?\d+(?:[.,]\d+)?(?![\w])")


class MockChatModel(ChatModel):
    """Regelbasierter Ersatz für ein LLM – versteht nur die Demo-Werkzeuge."""

    async def complete(self, messages: list[dict], tools: list[dict]) -> LLMResponse:
        t0 = time.perf_counter()
        last = messages[-1]
        prompt_tokens = sum(len(str(m.get("content") or "")) for m in messages) // 4
        if last["role"] == "tool":
            text = str(last.get("content", ""))
            chained = self._chain(messages, tools, text)
            if chained:
                return LLMResponse(content="", tool_calls=[chained], prompt_tokens=prompt_tokens, completion_tokens=20,
                                   duration_ms=(time.perf_counter() - t0) * 1000)
            return LLMResponse(content=f"Ergebnis: {text[:4000]}", prompt_tokens=prompt_tokens,
                               completion_tokens=len(text[:4000]) // 4, duration_ms=(time.perf_counter() - t0) * 1000)
        text = str(last.get("content", ""))
        call = self._plan(text, tools)
        resp = LLMResponse(content="" if call else "Ich habe kein passendes Werkzeug gefunden.",
                           tool_calls=[call] if call else [], prompt_tokens=prompt_tokens, completion_tokens=20)
        resp.duration_ms = (time.perf_counter() - t0) * 1000
        return resp

    # -- Planung --------------------------------------------------------------
    @staticmethod
    def _peers(tools: list[dict]) -> list[str]:
        for t in tools:
            if t["function"]["name"] == "ask_agent":
                return t["function"]["parameters"]["properties"]["agent"].get("enum", [])
        return []

    def _chain(self, messages: list[dict], tools: list[dict], result: str) -> ToolCall | None:
        """Nach einem lokalen Tool: Ergebnis an die im Auftrag genannte App weiterreichen."""
        user_idx = max(i for i, m in enumerate(messages) if m["role"] == "user")
        user_text = str(messages[user_idx]["content"])
        calls = [c["function"]["name"] for m in messages[user_idx:] for c in (m.get("tool_calls") or [])]
        if "ask_agent" in calls or '"error"' in result[:20]:
            return None
        instruction = user_text.split("\nDaten:")[0].lower()
        mentioned = [a for a in self._peers(tools) if _has_word(instruction, a.lower())]
        if not mentioned:
            return None
        return ToolCall(id=_new_id(), name="ask_agent",
                        arguments={"agent": mentioned[0], "message": f"{user_text}\nDaten: {result}"})

    def _plan(self, text: str, tools: list[dict]) -> ToolCall | None:
        low = text.lower().split("\ndaten:")[0]  # nur der Auftrag, nicht die Nutzdaten
        local = {t["function"]["name"]: t["function"] for t in tools if t["function"]["name"] != "ask_agent"}
        scored = sorted(((self._score(n, low), n) for n in local), reverse=True)
        best = scored[0][0] if scored else 0.0
        mentioned = [a for a in self._peers(tools) if _has_word(low, a.lower())]
        # Delegation, wenn eine andere App genannt wird und kein lokales Tool voll passt
        if mentioned and best < 1.0:
            return ToolCall(id=_new_id(), name="ask_agent", arguments={"agent": mentioned[0], "message": text})
        if best < 0.5:
            return None
        name = scored[0][1]
        return ToolCall(id=_new_id(), name=name, arguments=self._extract_args(text, local[name]["parameters"]))

    @staticmethod
    def _score(tool_name: str, low: str) -> float:
        """Anteil der Namensbestandteile, die (inkl. Synonymen) im Text vorkommen."""
        tokens = tool_name.split("_")
        matched = sum(1 for tok in tokens if any(_has_word(low, w) for w in SYNONYMS.get(tok, [tok])))
        return matched / len(tokens) + 0.01 * matched

    @staticmethod
    def _extract_args(text: str, schema: dict) -> dict[str, Any]:
        props: dict[str, dict] = schema.get("properties", {})
        ids = [m.group(0) for m in ID_RE.finditer(text)]
        id_spans = [m.span() for m in ID_RE.finditer(text)]
        nums = [m.group(0).replace(",", ".") for m in NUM_RE.finditer(text)
                if not any(s <= m.start() < e for s, e in id_spans)]
        quoted = re.findall(r"['\"„“]([^'\"„“]+)['\"„“]", text)
        args: dict[str, Any] = {}
        low = text.lower()
        # 1) explizite Angaben "name=wert" / "name: wert"
        for pname, pschema in props.items():
            m = re.search(rf"\b{re.escape(pname)}\s*[=:]\s*['\"]?([^\s,;)'\"]+)", text)
            if not m:
                continue
            raw = m.group(1).rstrip(".")
            ptype = pschema.get("type") or _first_type(pschema)
            try:
                args[pname] = float(raw) if ptype == "number" else int(float(raw)) if ptype == "integer" else raw
            except ValueError:
                continue
            ids = [i for i in ids if i != raw]
            nums = [n for n in nums if n != raw.replace(",", ".")]
        # 2) positionell, aber nur für Pflichtparameter
        required = set(schema.get("required", []))
        for pname, pschema in props.items():
            if pname in args or pname not in required:
                continue
            ptype = pschema.get("type") or _first_type(pschema)
            if "enum" in pschema:
                for value in pschema["enum"]:
                    words = SYNONYMS.get(str(value), [str(value)])
                    if any(_has_word(low, w) for w in words):
                        args[pname] = value
                        break
            elif ptype == "object":
                obj = _find_json(text)
                if obj is not None:
                    args[pname] = obj
            elif ptype in ("number", "integer"):
                if nums:
                    raw = nums.pop(0)
                    args[pname] = int(float(raw)) if ptype == "integer" else float(raw)
            elif ptype == "string":
                if pname in ("param", "parameter", "name") and pname not in args:
                    m = re.search(r"parameter\s+['\"]?([a-zA-Z_]+)", text, re.I)
                    if m:
                        args[pname] = m.group(1)
                        ids = [i for i in ids if i != m.group(1)]
                        continue
                if pname in ("type", "asset_type", "component_type"):
                    m = re.search(r"(?:typ|type)\s+['\"]?([a-z_]+)", text, re.I)
                    if m:
                        args[pname] = m.group(1)
                        continue
                if ids:
                    args[pname] = ids.pop(0)
                elif quoted:
                    args[pname] = quoted.pop(0)
            elif ptype == "boolean":
                args[pname] = not any(w in low for w in ("nicht", "false", "aus"))
        return args


def _has_word(text: str, word: str) -> bool:
    """Wortanfang-Treffer: 'simuliere' passt auf 'simulieren', 'gib' nicht auf 'übergib'."""
    return re.search(r"(?<![\w])" + re.escape(word), text) is not None


def _first_type(schema: dict) -> str | None:
    for alt in schema.get("anyOf", []):
        if alt.get("type") and alt["type"] != "null":
            return alt["type"]
    return None


def _find_json(text: str) -> Any:
    start = text.find("{")
    if start < 0:
        return None
    depth = 0
    for i in range(start, len(text)):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(text[start : i + 1])
                except json.JSONDecodeError:
                    return None
    return None
