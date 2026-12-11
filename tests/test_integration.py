"""Ende-zu-Ende: alle drei Apps als Prozesse, jedes Benchmark-Szenario einmal je Kanal (Agenten = Mock)."""
import asyncio
import os

import httpx
import pytest

TEST_PORTS = {"SISIT_URL": "http://127.0.0.1:8111", "SIPROMS_URL": "http://127.0.0.1:8112",
              "SIMOS_URL": "http://127.0.0.1:8113"}


@pytest.fixture(scope="module")
def apps():
    old = {k: os.environ.get(k) for k in TEST_PORTS}
    os.environ.update(TEST_PORTS)
    from scripts.run_all import start, stop
    procs = start(mock=True, quiet=True)
    yield
    stop(procs)
    for k, v in old.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


@pytest.mark.parametrize("channel", ["rest", "mcp", "agent"])
def test_all_scenarios(apps, channel):
    from eval.run import run_one
    from eval.scenarios import SCENARIOS, Oracle

    async def go():
        async with httpx.AsyncClient(timeout=120) as client:
            oracle = Oracle(client)
            return [await run_one(client, oracle, sc, channel, 0) for sc in SCENARIOS]

    failed = [(r["scenario"], r["outcome"], r["note"]) for r in asyncio.run(go()) if not r["passed"]]
    assert not failed, failed


def test_agent_cards(apps):
    for url in TEST_PORTS.values():
        card = httpx.get(url + "/.well-known/agent.json").json()
        assert card["protocol"] == "a2a-lite/0.1" and card["peers"]
