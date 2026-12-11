"""Aufwandsmessung: Code je Feature und Interop-Kanal.

Jede fachliche Funktion ist im Code mit Markern umschlossen:

    # >>> feature: set_param            (Kanal ergibt sich aus dem Dateipfad)
    # >>> feature: publish_asset [mcp]  (Kanal explizit)
    ...
    # <<< feature: set_param

Gezählt werden logische Zeilen (ohne Leer- und reine Kommentarzeilen) und
die Anzahl der Dateien, die ein Feature je Kanal berührt. Zusätzlich wird
der einmalige Infrastruktur-Aufwand je Kanal (Code außerhalb der Marker)
ausgewiesen.

    python -m eval.effort            # Tabelle als Markdown
    python -m eval.effort --json
"""
from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APPS = ("sisit", "siproms", "simos", "common")
START = re.compile(r"^\s*(?:#|//)\s*>>>\s*feature:\s*([\w\-]+)(?:\s*\[(\w+)\])?")
END = re.compile(r"^\s*(?:#|//)\s*<<<\s*feature:")
CHANNELS = ("core", "rest", "mcp", "agent")

# Dateipfad -> (Kanal, Seite). Seite: server = bietet an, client = nutzt eine andere App.
PATH_RULES: list[tuple[str, str, str]] = [
    (r"/core/", "core", "server"),
    (r"simos/connectors/rest\.py$", "rest", "client"),
    (r"simos/connectors/mcp\.py$", "mcp", "client"),
    (r"simos/connectors/agent\.py$", "agent", "client"),
    (r"siproms/connectors\.py$", "?", "client"),
    (r"api_rest\.py$", "rest", "server"),
    (r"api_mcp\.py$", "mcp", "server"),
    (r"/agent\.py$", "agent", "server"),
]
# Gemeinsame Infrastruktur, einmalig je Kanal
INFRA = {
    "rest": ["*/api_rest.py", "simos/connectors/rest.py"],
    "mcp": ["common/mcp_util.py", "*/api_mcp.py", "simos/connectors/mcp.py"],
    "agent": ["common/agent.py", "common/agent_client.py", "common/llm.py", "*/agent.py", "simos/connectors/agent.py"],
}


def logical(line: str) -> bool:
    s = line.strip()
    return bool(s) and not s.startswith("#") and not s.startswith("//") and not s.startswith('"""')


def classify(path: str) -> tuple[str, str]:
    for pattern, channel, side in PATH_RULES:
        if re.search(pattern, path):
            return channel, side
    return "other", "server"


def scan() -> dict:
    per_feature: dict[str, dict] = defaultdict(lambda: defaultdict(lambda: {"loc": 0, "files": set()}))
    marked_lines: dict[str, set[int]] = defaultdict(set)
    for app in APPS:
        for f in sorted((ROOT / app).rglob("*.py")):
            rel = f.relative_to(ROOT).as_posix()
            lines = f.read_text().splitlines()
            current: tuple[str, str] | None = None
            for i, line in enumerate(lines):
                m = START.match(line)
                if m:
                    channel, side = classify(rel)
                    channel = m.group(2) or channel
                    current = (m.group(1), f"{channel}:{side}")
                    continue
                if END.match(line):
                    current = None
                    continue
                if current and logical(line):
                    feat, key = current
                    per_feature[feat][key]["loc"] += 1
                    per_feature[feat][key]["files"].add(rel)
                    marked_lines[rel].add(i)
    infra = {}
    for channel, globs in INFRA.items():
        loc, files = 0, []
        paths = sorted({f for g in globs for f in ROOT.glob(g)})
        for f in paths:
            rel = f.relative_to(ROOT).as_posix()
            loc += sum(1 for i, line in enumerate(f.read_text().splitlines())
                       if logical(line) and i not in marked_lines[rel])
            files.append(rel)
        infra[channel] = {"loc": loc, "files": files}
    features = {feat: {k: {"loc": v["loc"], "files": sorted(v["files"])} for k, v in d.items()}
                for feat, d in sorted(per_feature.items())}
    return {"features": features, "infrastructure": infra}


def table(data: dict) -> str:
    cols = ["core:server", "rest:server", "rest:client", "mcp:server", "mcp:client", "agent:server", "agent:client"]
    out = ["| Feature | Kern | A REST Server | A REST Client | B MCP Server | B MCP Client | C Agent Server | C Agent Client |",
           "|---|---:|---:|---:|---:|---:|---:|---:|"]
    totals = defaultdict(int)
    for feat, d in data["features"].items():
        row = []
        for c in cols:
            v = d.get(c, {}).get("loc", 0)
            totals[c] += v
            row.append(str(v) if v else "–")
        out.append(f"| {feat} | " + " | ".join(row) + " |")
    out.append("| **Summe** | " + " | ".join(f"**{totals[c]}**" for c in cols) + " |")
    out.append("")
    out.append("| Kanal | Infrastruktur (einmalig, LOC) | Dateien |")
    out.append("|---|---:|---|")
    for ch, v in data["infrastructure"].items():
        out.append(f"| {ch} | {v['loc']} | {', '.join(v['files'])} |")
    return "\n".join(out)


def per_channel_increment(data: dict) -> dict[str, dict[str, float]]:
    """Mittlerer Zusatzaufwand je Feature und Kanal (Server + Client, ohne Kern).

    Basis sind alle Features, die über mindestens einen Kanal angeboten werden – für alle
    Kanäle dieselbe Menge. Für C wird zusätzlich der Wert *inklusive* des benötigten
    MCP-Tools ausgewiesen, weil die Agenten die MCP-Tools ihrer App als Werkzeuge nutzen.
    """
    feats = {f: d for f, d in data["features"].items()
             if any(k.split(":")[0] in ("rest", "mcp", "agent") for k in d)}
    out: dict[str, dict[str, float]] = {}

    def mean(xs: list[int]) -> float:
        return round(sum(xs) / len(xs), 1) if xs else 0.0

    for ch in ("rest", "mcp", "agent"):
        locs, files = [], []
        for d in feats.values():
            keys = [k for k in d if k.startswith(ch + ":")]
            locs.append(sum(d[k]["loc"] for k in keys))
            files.append(len({f for k in keys for f in d[k]["files"]}))
        out[ch] = {"mean_loc": mean(locs), "mean_files": round(sum(files) / len(files), 2) if files else 0.0,
                   "features": len(feats)}
    dep = [sum(d[k]["loc"] for k in d if k.startswith("agent:") or k == "mcp:server") for d in feats.values()]
    out["agent"]["mean_loc_incl_mcp_tool"] = mean(dep)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    d = scan()
    print(json.dumps(d, indent=2) if a.json else table(d))
