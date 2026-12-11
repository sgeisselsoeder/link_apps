"""Produktiver LLM-Pfad (LiteLLM/vLLM, OpenAI-kompatibel) gegen einen nachgebauten Endpunkt.

Prüft: Request-Format (Modell, Tools), Tool-Call-Parsing, Rückgabe der Tool-Ergebnisse,
Wiederherstellung von Tool-Calls aus Freitext und Token-Zählung.
"""
import asyncio
import json
import threading
import time

import pytest
import uvicorn
from fastapi import FastAPI, Request

from common.agent import AgentRuntime
from common.config import LLMConfig
from common.llm import OpenAICompatibleChatModel
from sisit.api_mcp import build_mcp
from sisit.core.service import PlantService

PORT = 8199
seen: list[dict] = []


def _fake_llm(mode: str) -> FastAPI:
    app = FastAPI()

    @app.post("/v1/chat/completions")
    async def chat(req: Request):
        body = await req.json()
        seen.append(body)
        last = body["messages"][-1]
        usage = {"prompt_tokens": 100, "completion_tokens": 10, "total_tokens": 110}
        if last["role"] == "tool":
            msg = {"role": "assistant", "content": f"Fertig: {json.loads(last['content'])['state']}"}
        elif mode == "tool_calls":
            msg = {"role": "assistant", "content": None, "tool_calls": [{
                "id": "call_1", "type": "function",
                "function": {"name": "command_component",
                             "arguments": json.dumps({"component_id": "machine_1", "command": "stop"})}}]}
        else:  # Modell ohne Tool-Parser: Tool-Call als JSON im Text
            msg = {"role": "assistant", "content": '<tool_call>{"name": "command_component", "arguments": '
                                                   '{"component_id": "machine_1", "command": "stop"}}</tool_call>'}
        return {"id": "x", "object": "chat.completion", "created": 0, "model": body["model"],
                "choices": [{"index": 0, "message": msg, "finish_reason": "stop"}], "usage": usage}

    return app


@pytest.fixture(params=["tool_calls", "text_json"])
def fake_endpoint(request):
    server = uvicorn.Server(uvicorn.Config(_fake_llm(request.param), port=PORT, log_level="warning"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    while not server.started:
        time.sleep(0.05)
    seen.clear()
    yield request.param
    server.should_exit = True
    t.join()


def test_agent_loop_against_openai_compatible_endpoint(fake_endpoint):
    cfg = LLMConfig(mode="openai", base_url=f"http://127.0.0.1:{PORT}/v1", api_key="sk-test", model="qwen-test",
                    temperature=0, timeout_s=10, max_steps=4)
    svc = PlantService()
    agent = AgentRuntime(name="sisit", description="t", system_prompt="sys", mcp_server=build_mcp(svc),
                         model=OpenAICompatibleChatModel(cfg), max_steps=4)
    res = asyncio.run(agent.handle("Stoppe machine_1"))

    assert res["ok"] and res["reply"] == "Fertig: stopped"
    assert next(c for c in svc.state().components if c.id == "machine_1").state == "stopped"
    first = seen[0]
    assert first["model"] == "qwen-test" and first["tool_choice"] == "auto"
    assert any(t["function"]["name"] == "set_parameter" for t in first["tools"])
    # zweite Anfrage enthält den Tool-Call und das Tool-Ergebnis
    roles = [m["role"] for m in seen[1]["messages"]]
    assert roles[-2:] == ["assistant", "tool"]
    tr = res["trace"]
    assert tr["llm_calls"] == 2 and tr["prompt_tokens"] == 200
    assert tr["recovered_tool_calls"] == (1 if fake_endpoint == "text_json" else 0)
