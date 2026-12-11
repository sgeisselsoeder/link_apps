"""Ein gemeinsamer HTTP-Client je Prozess (Keep-Alive), damit REST- und Agenten-Aufrufe
nicht bei jedem Aufruf eine neue TCP-Verbindung aufbauen – fair gegenüber gepoolten MCP-Sitzungen."""
from __future__ import annotations

import asyncio

import httpx

_clients: dict[int, httpx.AsyncClient] = {}


def shared_client() -> httpx.AsyncClient:
    loop_id = id(asyncio.get_running_loop())
    client = _clients.get(loop_id)
    if client is None or client.is_closed:
        client = _clients[loop_id] = httpx.AsyncClient(timeout=None, limits=httpx.Limits(max_connections=64))
    return client
