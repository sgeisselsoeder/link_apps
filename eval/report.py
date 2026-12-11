"""Markdown-Bericht aus summary.json (python -m eval.report eval/results/latest/summary.json)."""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict

from eval import effort as effort_mod

NAMES = {"rest": "A · REST", "mcp": "B · MCP", "agent": "C · Agent"}
OUTCOMES = {"success": "Erfolg", "wrong_effect": "Falsche Erfolgsmeldung", "reported_failure": "Gemeldeter Fehlschlag",
            "missed_error": "Fehler nicht erkannt / Zustand verändert", "exception": "Transport/Timeout"}


def pct(values: list[float], q: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    k = (len(s) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def f(v, digits=1, unit=""):
    return "–" if v is None else f"{v:,.{digits}f}{unit}".replace(",", " ")


def render_report(summary: dict) -> str:
    meta, recs = summary["meta"], summary["records"]
    channels = meta["channels"]
    by_ch = defaultdict(list)
    for r in recs:
        by_ch[r["channel"]].append(r)
    L: list[str] = []
    L.append("# Interoperabilität SISIT · SIPROMS · SIMOS – Messbericht\n")
    L.append(f"Lauf: {meta['timestamp']} · Wiederholungen REST/MCP: {meta['reps']}, Agent: {meta['agent_reps']} · "
             f"MCP-Sitzungen: {meta.get('mcp_session_mode', 'pooled')} · LLM: **{meta['llm_mode']}**" + (f" (`{meta['llm_model']}` @ {meta['llm_base_url']})" if meta.get('llm_model') else "") + "\n")
    if meta["llm_mode"] == "mock":
        L.append("> **Achtung:** Die Agenten liefen mit dem regelbasierten Offline-Mock. Die Werte für C zeigen nur den "
                 "Protokoll-Overhead der Agentenkette (Hops, Serialisierung), **nicht** Qualität, Latenz oder Fehlerrate "
                 "eines echten LLM. Für aussagekräftige C-Werte mit `LLM_MODE=openai` wiederholen.\n")

    # -- Übersicht ---------------------------------------------------------------
    inc = summary.get("effort_increment", {})
    infra = summary["effort"]["infrastructure"]
    L.append("## Übersicht\n")
    L.append("| Kanal | Funktional erfolgreich | Fehlerfälle korrekt behandelt | Fehlerrate gesamt | Latenz p50 | Latenz p95 "
             "| LLM-Aufrufe Ø | Tokens Ø | Zusatz-LOC je Feature Ø | Infrastruktur-LOC |")
    L.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for ch in channels:
        rs = by_ch[ch]
        fun = [r for r in rs if r["kind"] == "functional"]
        err = [r for r in rs if r["kind"] == "error"]
        lat = [r["latency_ms"] for r in rs if r["outcome"] != "exception"]
        rate = lambda xs: f"{sum(r['passed'] for r in xs)}/{len(xs)} ({100 * sum(r['passed'] for r in xs) / len(xs):.0f} %)" if xs else "–"
        fail = 100 * sum(not r["passed"] for r in rs) / len(rs) if rs else None
        L.append(f"| {NAMES[ch]} | {rate(fun)} | {rate(err)} | {f(fail, 1, ' %')} | {f(pct(lat, .5), 1, ' ms')} | "
                 f"{f(pct(lat, .95), 1, ' ms')} | {f(sum(r['llm_calls'] for r in rs) / len(rs) if rs else None)} | "
                 f"{f(sum(r['tokens'] for r in rs) / len(rs) if rs else None, 0)} | "
                 f"{f(inc.get(ch, {}).get('mean_loc'))}"
                 + (f" (inkl. MCP-Tool {f(inc[ch]['mean_loc_incl_mcp_tool'])})" if ch == "agent" and ch in inc else "")
                 + f" | {infra.get(ch, {}).get('loc', '–')} |")
    L.append("")

    # -- Funktionalität -----------------------------------------------------------
    L.append("## Funktionalität je Szenario\n")
    L.append("Erfolg = Wirkung durch unabhängiges Orakel (direkter REST-Zugriff) bestätigt; bei Fehlerfällen: Fehler "
             "gemeldet **und** Anlagenzustand unverändert.\n")
    L.append("| Szenario | Art | " + " | ".join(NAMES[c] for c in channels) + " |")
    L.append("|---|---|" + "---:|" * len(channels))
    for s in meta["scenarios"]:
        cells = []
        for ch in channels:
            rs = [r for r in by_ch[ch] if r["scenario"] == s["id"]]
            if not rs:
                cells.append("–")
                continue
            n_ok = sum(r["passed"] for r in rs)
            cells.append(f"{n_ok}/{len(rs)}" + ("" if n_ok == len(rs) else " ⚠"))
        L.append(f"| {s['title']} (`{s['id']}`) | {'Fehlerfall' if s['kind'] == 'error' else 'Funktion'} | " + " | ".join(cells) + " |")
    L.append("")

    # -- Fehlerrate -----------------------------------------------------------------
    L.append("## Fehlerrate nach Fehlerart\n")
    L.append("| Kanal | " + " | ".join(OUTCOMES.values()) + " |")
    L.append("|---|" + "---:|" * len(OUTCOMES))
    for ch in channels:
        cnt = Counter(r["outcome"] for r in by_ch[ch])
        L.append(f"| {NAMES[ch]} | " + " | ".join(str(cnt.get(k, 0)) for k in OUTCOMES) + " |")
    fails = [r for r in recs if not r["passed"]]
    if fails:
        L.append("\n<details><summary>Fehlgeschlagene Läufe (max. 25)</summary>\n")
        for r in fails[:25]:
            L.append(f"- `{r['channel']}` `{r['scenario']}` #{r['rep'] + 1}: {r['outcome']} – {r['note']}"
                     + (f" – Antwort: _{r['reply'][:160]}_" if r.get("reply") else ""))
        L.append("\n</details>")
    L.append("")

    # -- Performance --------------------------------------------------------------------
    L.append("## Performance\n")
    L.append("Ende-zu-Ende-Latenz (Benchmark → SIMOS/SIPROMS → Kanal → Ziel-App), Median je Szenario:\n")
    L.append("| Szenario | " + " | ".join(NAMES[c] for c in channels) + " |")
    L.append("|---|" + "---:|" * len(channels))
    for s in meta["scenarios"]:
        cells = [f(pct([r["latency_ms"] for r in by_ch[ch] if r["scenario"] == s["id"]], .5), 1, " ms") for ch in channels]
        L.append(f"| `{s['id']}` | " + " | ".join(cells) + " |")
    if summary.get("throughput"):
        L.append("\nDurchsatz (wiederholtes `set_param` über SIMOS):\n")
        L.append("| Kanal | Aufrufe | Parallelität | Ops/s | p50 | Fehler |")
        L.append("|---|---:|---:|---:|---:|---:|")
        for t in summary["throughput"]:
            L.append(f"| {NAMES[t['channel']]} | {t['n']} | {t['concurrency']} | {t['ops_per_s']} | {t['p50_ms']} ms | {t['errors']} |")
    if "agent" in channels and by_ch["agent"]:
        ag = by_ch["agent"]
        L.append(f"\nAgentenkette: Ø {sum(r['agents_involved'] for r in ag) / len(ag):.1f} beteiligte Agenten, "
                 f"Ø {sum(r['llm_calls'] for r in ag) / len(ag):.1f} LLM-Aufrufe, "
                 f"Ø {sum(r['tool_calls'] for r in ag) / len(ag):.1f} Tool-Aufrufe, "
                 f"Ø {sum(r['tokens'] for r in ag) / len(ag):.0f} Tokens je Eingriff.")
    L.append("")

    # -- Aufwand ----------------------------------------------------------------------------
    L.append("## Aufwand beim Hinzufügen von Features\n")
    L.append("Logische Codezeilen je Feature (ohne Leer-/Kommentarzeilen), gemessen über `# >>> feature:`-Marker "
             "(`python -m eval.effort`). *Server* = die App bietet das Feature an, *Client* = eine andere App nutzt es.\n")
    L.append(effort_mod.table(summary["effort"]))
    L.append("")
    L.append("| Kanal | Ø Zusatz-LOC je Feature (Server + Client) | inkl. benötigtem MCP-Tool | Ø berührte Dateien | Features |")
    L.append("|---|---:|---:|---:|---:|")
    for ch, v in inc.items():
        L.append(f"| {NAMES[ch]} | {v['mean_loc']} | {v.get('mean_loc_incl_mcp_tool', '–')} | {v['mean_files']} | {v['features']} |")
    L.append("""
Lesehilfe:
- **C · Agent Server = 0** heißt nicht „gratis“: Die Agenten nutzen die MCP-Tools ihrer App als Werkzeuge.
  Ein neues Feature braucht für C also das MCP-Tool aus B (inklusive einer guten Beschreibung, denn die liest das LLM)
  und auf Client-Seite nur einen Satz in natürlicher Sprache.
- **REST** braucht je Feature ein Endpunkt- und Body-Modell auf dem Server *und* eine typisierte Client-Methode.
  Dafür ist der Vertrag am schärfsten: Fehlercodes und Typen sind eindeutig.
- **MCP**-Clients können Tools zur Laufzeit entdecken (`list_tools`). Die Client-LOC entstehen hier nur, weil SIMOS
  typisierte Methoden anbietet.
- Der einmalige Infrastruktur-Aufwand ist bei C am höchsten (Agenten-Loop, Peer-Protokoll, LLM-Anbindung).
""")
    return "\n".join(L)


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else "eval/results/latest/summary.json"
    print(render_report(json.load(open(path))))
