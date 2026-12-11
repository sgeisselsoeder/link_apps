"""Startet SISIT, SIPROMS und SIMOS als getrennte Prozesse.

    python scripts/run_all.py            # LLM_MODE aus .env / Umgebung
    python scripts/run_all.py --mock     # Agenten mit Offline-Mock statt LLM
"""
from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from common.config import app_url  # noqa: E402

APPS = ["sisit", "siproms", "simos"]


def start(mock: bool = False, quiet: bool = False) -> list[subprocess.Popen]:
    env = dict(os.environ)
    if mock:
        env["LLM_MODE"] = "mock"
    procs = []
    for app in APPS:
        port = urlparse(app_url(app)).port
        cmd = [sys.executable, "-m", "uvicorn", f"{app}.app:app", "--port", str(port), "--log-level", "warning"]
        out = subprocess.DEVNULL if quiet else None
        procs.append(subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=out, stderr=out))
    wait_healthy()
    return procs


def wait_healthy(timeout: float = 20.0) -> None:
    deadline = time.time() + timeout
    pending = set(APPS)
    while pending and time.time() < deadline:
        for app in list(pending):
            try:
                if httpx.get(app_url(app) + "/health", timeout=1).status_code == 200:
                    pending.discard(app)
            except httpx.HTTPError:
                pass
        time.sleep(0.2)
    if pending:
        raise RuntimeError(f"apps not healthy: {sorted(pending)}")


def stop(procs: list[subprocess.Popen]) -> None:
    for p in procs:
        p.send_signal(signal.SIGINT)
    for p in procs:
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            p.kill()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--mock", action="store_true", help="LLM_MODE=mock für alle Agenten")
    a = ap.parse_args()
    procs = start(mock=a.mock)
    for app in APPS:
        print(f"{app.upper():8s} {app_url(app)}/   (REST /api, MCP /mcp, Agent /agent/message)")
    print("Strg+C beendet alle drei Apps.")
    try:
        while all(p.poll() is None for p in procs):
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        stop(procs)
