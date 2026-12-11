"""SIMOS greift über einen von drei Kanälen in SISIT (und SIPROMS) ein."""
from __future__ import annotations


class ChannelError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


def get_connector(channel: str):
    from .agent import AgentConnector
    from .mcp import McpConnector
    from .rest import RestConnector

    classes = {"rest": RestConnector, "mcp": McpConnector, "agent": AgentConnector}
    if channel not in classes:
        raise ChannelError("invalid", f"unknown channel '{channel}' (rest|mcp|agent)")
    return classes[channel]()
