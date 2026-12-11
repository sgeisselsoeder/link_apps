"""Benchmark: Funktionalität, Performance und Fehlerrate je Interop-Kanal.

    python -m eval.run --spawn --mock                  # alles offline (Agenten = Mock)
    python -m eval.run --spawn --reps 10 --agent-reps 3  # echter LLM-Endpunkt aus .env
    python -m eval.run --channels rest,mcp --throughput 500

Ergebnisse: eval/results/<zeitstempel>/{raw.jsonl, summary.json, report.md}
und eine Kopie unter eval/results/latest/.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from common.config import LLMConfig, app_url  # noqa: E402
from eval import effort  # noqa: E402
from eval.report import render_report  # noqa: E402
from eval.scenarios import SCENARIOS, Ctx, Oracle, Scenario  # noqa: E402

CHANNELS = ["rest", "mcp", "agent"]


async def execute(client: httpx.AsyncClient, sc: Scenario, ctx: Ctx) -> dict:
    """Szenario über SIMOS bzw. SIPROMS mit dem gewählten Kanal auslösen."""
    if sc.via == "simos":
        r = await client.post(f"{app_url('simos')}/api/ops/{sc.action}",
                              json={"channel": ctx.channel, "args": sc.args(ctx), "operator": "benchmark"})
        r.raise_for_status()
        return r.json()
    r = await client.post(f"{app_url('siproms')}/api/assets/{sc.action}/publish",
                          json={"channel": ctx.channel, **sc.args(ctx)})
    r.raise_for_status()
    data = r.json()
    # an das SIMOS-Format angleichen
    return {"ok": data.get("ok", False), "duration_ms": data.get("duration_ms"),
            "result": {"reply": data.get("reply", ""), "trace": data.get("trace", {})} if ctx.channel == "agent"
            else data.get("result"), "error": data.get("error")}


def classify(sc: Scenario, res: dict | None, passed: bool, channel: str) -> str:
    if res is None:
        return "exception"
    if passed:
        return "success"
    if sc.kind == "error":
        return "missed_error"
    if not res.get("ok", False):
        return "reported_failure"
    return "wrong_effect"  # Kanal meldet Erfolg, Wirkung stimmt aber nicht


async def run_one(client, oracle, sc: Scenario, channel: str, rep: int) -> dict:
    ctx = Ctx(channel=channel, rep=rep)
    if sc.setup:
        await sc.setup(oracle, ctx)
    res, err = None, None
    t0 = time.perf_counter()
    try:
        res = await execute(client, sc, ctx)
    except Exception as exc:  # Transport, Timeout, 5xx
        err = f"{type(exc).__name__}: {exc}"
    latency = (time.perf_counter() - t0) * 1000
    passed, note = False, err or ""
    if res is not None:
        try:
            passed, note = await sc.check(oracle, res, ctx)
        except Exception as exc:
            passed, note = False, f"check failed: {type(exc).__name__}: {exc}"
    if sc.teardown:
        try:
            await sc.teardown(oracle, ctx)
        except Exception:
            pass
    trace = ((res or {}).get("result") or {}).get("trace", {}) if channel == "agent" and isinstance(
        (res or {}).get("result"), dict) else {}
    totals = trace.get("totals", {}) if isinstance(trace, dict) else {}
    return {"scenario": sc.id, "kind": sc.kind, "channel": channel, "rep": rep,
            "outcome": classify(sc, res, passed, channel), "passed": passed, "note": note,
            "latency_ms": round(latency, 2), "channel_ms": (res or {}).get("duration_ms"),
            "llm_calls": totals.get("llm_calls", 0), "tokens": totals.get("prompt_tokens", 0) + totals.get("completion_tokens", 0),
            "agents_involved": totals.get("agents_involved", 0), "tool_calls": totals.get("tool_calls", 0),
            "reply": ((res or {}).get("result") or {}).get("reply", "")[:300] if channel == "agent" else ""}


async def throughput(client, oracle, channel: str, n: int, concurrency: int) -> dict:
    await oracle.reset_plant()
    lat: list[float] = []
    errors = 0

    async def one(i: int) -> None:
        nonlocal errors
        t0 = time.perf_counter()
        try:
            r = await client.post(f"{app_url('simos')}/api/ops/set_param", json={
                "channel": channel, "args": {"component_id": "conveyor_1", "param": "speed_m_s",
                                             "value": round(0.5 + (i % 50) * 0.01, 2)}})
            if r.status_code >= 400 or not r.json().get("ok"):
                errors += 1
        except Exception:
            errors += 1
        lat.append((time.perf_counter() - t0) * 1000)

    sem = asyncio.Semaphore(concurrency)

    async def guarded(i):
        async with sem:
            await one(i)

    t0 = time.perf_counter()
    await asyncio.gather(*(guarded(i) for i in range(n)))
    wall = time.perf_counter() - t0
    return {"channel": channel, "n": n, "concurrency": concurrency, "ops_per_s": round(n / wall, 2),
            "p50_ms": round(statistics.median(lat), 2), "errors": errors}


async def main(a) -> Path:
    channels = [c for c in a.channels.split(",") if c]
    out = ROOT / "eval" / "results" / datetime.now().strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    records: list[dict] = []
    scenarios = [s for s in SCENARIOS if not a.only or s.id in a.only.split(",")]
    async with httpx.AsyncClient(timeout=a.timeout) as client:
        oracle = Oracle(client)
        max_reps = max(a.reps, a.agent_reps if "agent" in channels else 0)
        with (out / "raw.jsonl").open("w") as raw:
            for rep in range(max_reps):
                for sc in scenarios:
                    for ch in channels:
                        if rep >= (a.agent_reps if ch == "agent" else a.reps):
                            continue
                        rec = await run_one(client, oracle, sc, ch, rep)
                        records.append(rec)
                        raw.write(json.dumps(rec, ensure_ascii=False) + "\n")
                        raw.flush()
                        mark = "✓" if rec["passed"] else "✗"
                        print(f"[{rep + 1}] {mark} {ch:5s} {sc.id:24s} {rec['latency_ms']:9.1f} ms  {rec['outcome']}"
                              + ("" if rec["passed"] else f"  ({rec['note'][:90]})"), flush=True)
        tp = []
        for ch in channels:
            n = a.throughput if ch != "agent" else min(a.throughput, a.agent_throughput)
            if n <= 0:
                continue
            for conc in ((1, a.concurrency) if ch != "agent" else (1,)):
                tp.append(await throughput(client, oracle, ch, n, conc))
                print("throughput", tp[-1], flush=True)
        await oracle.reset_plant()

    cfg = LLMConfig.for_app()
    meta = {"timestamp": datetime.now().isoformat(timespec="seconds"), "channels": channels, "reps": a.reps,
            "agent_reps": a.agent_reps, "llm_mode": "mock" if a.mock else cfg.mode,
            "llm_model": None if a.mock else cfg.model, "mcp_session_mode": os.environ.get("MCP_SESSION_MODE", "pooled"), "llm_base_url": None if a.mock else cfg.base_url,
            "scenarios": [{"id": s.id, "kind": s.kind, "title": s.title} for s in scenarios]}
    eff = effort.scan()
    summary = {"meta": meta, "records": records, "throughput": tp, "effort": eff,
               "effort_increment": effort.per_channel_increment(eff)}
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False, default=str))
    (out / "report.md").write_text(render_report(summary))
    latest = ROOT / "eval" / "results" / "latest"
    if latest.exists():
        shutil.rmtree(latest)
    shutil.copytree(out, latest)
    print(f"\nBericht: {out / 'report.md'}")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--spawn", action="store_true", help="Apps selbst starten und am Ende beenden")
    ap.add_argument("--mock", action="store_true", help="Agenten mit Offline-Mock (nur mit --spawn wirksam)")
    ap.add_argument("--channels", default="rest,mcp,agent")
    ap.add_argument("--reps", type=int, default=5, help="Wiederholungen je Szenario (REST/MCP)")
    ap.add_argument("--agent-reps", type=int, default=3, help="Wiederholungen je Szenario (Agent)")
    ap.add_argument("--only", default="", help="nur diese Szenario-IDs (kommagetrennt)")
    ap.add_argument("--throughput", type=int, default=200, help="Aufrufe im Durchsatztest (REST/MCP)")
    ap.add_argument("--agent-throughput", type=int, default=5, help="Aufrufe im Durchsatztest (Agent)")
    ap.add_argument("--concurrency", type=int, default=8)
    ap.add_argument("--timeout", type=float, default=900)
    args = ap.parse_args()
    procs = None
    if args.spawn:
        from scripts.run_all import start, stop

        procs = start(mock=args.mock, quiet=True)
    elif args.mock:
        os.environ["LLM_MODE"] = "mock"
    try:
        asyncio.run(main(args))
    finally:
        if procs:
            stop(procs)
