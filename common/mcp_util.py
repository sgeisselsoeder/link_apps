"""MCP-Hilfen (Variante B): Server in FastAPI einhängen, Tools als Client aufrufen."""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
from typing import Any

import anyio
import httpx
from fastapi import FastAPI
from mcp.client.client import Client
from mcp.shared.exceptions import MCPError
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from .schemas import ServiceError


def mount_mcp(app: FastAPI, server: MCPServer, path: str = "/mcp") -> None:
    """Streamable-HTTP-MCP-Endpunkt unter ``path`` (zustandslos, JSON-Antworten)."""
    sub = server.streamable_http_app(streamable_http_path="/", stateless_http=True, json_response=True)
    app.mount(path, sub)
    previous = app.router.lifespan_context

    @contextlib.asynccontextmanager
    async def lifespan(a: FastAPI):
        async with server.session_manager.run():
            async with previous(a) as state:
                yield state

    app.router.lifespan_context = lifespan


def tool_errors(fn):
    """ServiceError -> ToolError, damit der Client eine lesbare Meldung bekommt."""
    import functools

    @functools.wraps(fn)
    async def wrapper(*args, **kwargs):
        try:
            return await fn(*args, **kwargs)
        except ServiceError as exc:
            raise ToolError(f"{exc.code}: {exc.message}") from exc

    return wrapper


class MCPCallError(Exception):
    """Fehlerergebnis eines Tools; Meldungen der Form '<code>: <text>' werden zerlegt."""

    def __init__(self, message: str):
        code, sep, rest = message.partition(":")
        if sep and code.strip() in ServiceError.status:
            self.code, self.message = code.strip(), rest.strip()
        else:
            self.code, self.message = "invalid", message
        super().__init__(f"{self.code}: {self.message}")


class _SessionPool:
    """Eine dauerhafte MCP-Sitzung je Server-URL.

    Der Client wird in einem eigenen Besitzer-Task betreten und verlassen
    (anyio verlangt das), Aufrufe dürfen aus beliebigen Tasks kommen.
    Bei Verbindungsfehlern wird die Sitzung verworfen und einmal neu aufgebaut.
    """

    def __init__(self) -> None:
        self._clients: dict[str, tuple[Client, asyncio.Event]] = {}
        self._lock = asyncio.Lock()

    async def get(self, url: str, timeout: float) -> Client:
        if url in self._clients:
            return self._clients[url][0]
        async with self._lock:
            if url in self._clients:
                return self._clients[url][0]
            ready: asyncio.Future[Client] = asyncio.get_running_loop().create_future()
            stop = asyncio.Event()

            async def owner() -> None:
                try:
                    async with Client(url, read_timeout_seconds=timeout) as client:
                        ready.set_result(client)
                        await stop.wait()
                except BaseException as exc:  # noqa: BLE001 - an den Wartenden weiterreichen
                    if not ready.done():
                        ready.set_exception(exc)
                finally:
                    self._clients.pop(url, None)

            asyncio.get_running_loop().create_task(owner())
            client = await ready
            self._clients[url] = (client, stop)
            return client

    def drop(self, url: str) -> None:
        entry = self._clients.pop(url, None)
        if entry:
            entry[1].set()


_pool = _SessionPool()


def session_mode() -> str:
    """'pooled' (Standard, dauerhafte Sitzung) oder 'per_call' (neue Sitzung je Aufruf)."""
    return os.environ.get("MCP_SESSION_MODE", "pooled")


async def mcp_call(url: str, tool: str, arguments: dict[str, Any] | None = None, timeout: float = 30.0) -> Any:
    """Ein MCP-Tool aufrufen und das JSON-Ergebnis zurückgeben."""
    endpoint = url.rstrip("/") + "/mcp/"
    if session_mode() == "per_call":
        async with Client(endpoint, read_timeout_seconds=timeout) as client:
            res = await client.call_tool(tool, arguments or {})
    else:
        try:
            res = await (await _pool.get(endpoint, timeout)).call_tool(tool, arguments or {})
        except (MCPError, OSError, httpx.HTTPError, anyio.ClosedResourceError, anyio.BrokenResourceError):
            _pool.drop(endpoint)  # z. B. Server neu gestartet: einmal neu verbinden
            res = await (await _pool.get(endpoint, timeout)).call_tool(tool, arguments or {})
    text = "\n".join(getattr(c, "text", "") for c in res.content)
    if res.is_error:
        # Format des SDK: "Error executing tool <name>: <code>: <message>"
        msg = text.split(f"{tool}: ", 1)[-1] if text.startswith("Error executing tool") else text
        raise MCPCallError(msg)
    if res.structured_content is not None:
        sc = res.structured_content
        return sc.get("result", sc) if isinstance(sc, dict) and set(sc) == {"result"} else sc
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text
