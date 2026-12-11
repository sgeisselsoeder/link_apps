# link_apps – drei Demo-Apps, drei Arten der Interoperabilität

| App | Rolle | Port | Oberfläche |
|---|---|---|---|
| **SISIT** (plant_sim) | Anlage grafisch aus parametrierbaren Bausteinen zusammensetzen und den Materialfluss auf einfachste Weise simulieren | 8101 | Editor: Bausteine ziehen, Ausgänge verbinden, Parameter, Live-Zustand |
| **SIPROMS** (device_sim) | Einzelne Assets physikalisch genauer simulieren (Gleichstrommotor mit Wicklungserwärmung, Kreiselpumpe, Tank) und als Asset exportieren | 8102 | Parameter, Zeitverlaufs-Diagramm, Grenzwertprüfung, Übergabe an SISIT |
| **SIMOS** | In eine laufende SISIT-Anlage eingreifen (Parameter, Start/Stopp, Störungen, NOT-HALT) und Assets in SIPROMS prüfen lassen | 8103 | Kanalwahl A/B/C, Komponententabelle, Journal, Latenzvergleich, Agenten-Chat |

Jede App läuft für sich allein. Die Kopplung erfolgt nur über die gemeinsamen Formate in
[common/schemas.py](common/schemas.py): `AssetDefinition` (SIPROMS → SISIT), `PlantDefinition` und `SimState`.
Jede App bietet **dieselbe Fachlogik über drei Kanäle** an:

| Variante | Server-Seite (jede App) | Client-Seite |
|---|---|---|
| **A · REST** | `/api/...` (FastAPI, OpenAPI unter `/docs`) | typisierte Methoden ([simos/connectors/rest.py](simos/connectors/rest.py)) |
| **B · MCP** | Streamable-HTTP-MCP-Server unter `/mcp` | MCP-Client mit dauerhafter Sitzung ([common/mcp_util.py](common/mcp_util.py)) |
| **C · Agent** | Agent unter `/agent/message`, Agent Card unter `/.well-known/agent.json` | Auftrag in natürlicher Sprache an den *eigenen* Agenten, der an die Agenten der anderen Apps delegiert |

```
          A: REST  /  B: MCP                          C: Agenten (a2a-lite)
SIMOS ──────────────────────────▶ SISIT       SIMOS-Agent ──ask_agent──▶ SISIT-Agent ──▶ MCP-Tools (in-process)
  │                                   ▲            │
  └──────────────▶ SIPROMS ───────────┘            └──ask_agent──▶ SIPROMS-Agent ──ask_agent──▶ SISIT-Agent
     (asset_check)   (publish_asset)
```

## Schnellstart

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env            # LLM-Endpunkt eintragen (siehe unten)
.venv/bin/python scripts/run_all.py          # startet alle drei Apps
.venv/bin/python scripts/run_all.py --mock   # ohne LLM: Agenten mit Offline-Mock
```

Danach: SISIT <http://127.0.0.1:8101>, SIPROMS <http://127.0.0.1:8102>, SIMOS <http://127.0.0.1:8103>.
Einzeln: `.venv/bin/uvicorn sisit.app:app --port 8101` (entsprechend `siproms`, `simos`).

### LLM-Endpunkt (Variante C)

Alle Agenten sprechen einen **OpenAI-kompatiblen Endpunkt** an, z. B. einen LiteLLM-Proxy vor vLLM.
Konfiguration in `.env` (vollständige Liste in [.env.example](.env.example)):

```ini
LLM_BASE_URL=http://localhost:4000/v1   # LiteLLM-Proxy
LLM_API_KEY=sk-local
LLM_MODEL=<Modellname laut LiteLLM-Konfiguration>
LLM_MODE=openai                          # mock = Offline-Ersatz nur für Tests
# optional je App: SISIT_LLM_MODEL=..., SIPROMS_LLM_BASE_URL=...
```

Für vLLM müssen Tool-Calls serverseitig aktiviert sein:
`vllm serve <modell> --enable-auto-tool-choice --tool-call-parser <hermes|llama3_json|mistral|...>`.
Liefert das Modell Tool-Calls trotzdem als JSON im Text, rekonstruiert die Runtime sie. Das wird im Bericht als
„recovered_tool_calls“ gezählt.

## Vergleich A/B/C messen

```bash
.venv/bin/python -m eval.run --spawn                 # echter LLM-Endpunkt aus .env
.venv/bin/python -m eval.run --spawn --mock          # komplett offline
.venv/bin/python -m eval.run --spawn --reps 10 --agent-reps 3 --throughput 500
.venv/bin/python -m eval.effort                      # nur Aufwandsanalyse
```

Ergebnis: `eval/results/latest/report.md` (plus `raw.jsonl`, `summary.json`). Methodik, Kennzahlen und Grenzen der
Messung stehen in [docs/EVALUATION.md](docs/EVALUATION.md).

## Tests

```bash
.venv/bin/python -m pytest -q
```

Die Suite deckt Folgendes ab: Materialfluss und Validierung in SISIT, Physik in SIPROMS (Arbeitspunkt = Endwert der
Dynamik), Formatkompatibilität (jedes SIPROMS-Asset lässt sich in SISIT einbinden), den produktiven LLM-Pfad gegen
einen nachgebauten OpenAI-kompatiblen Server und Ende-zu-Ende jedes Benchmark-Szenario auf allen drei Kanälen
(Agenten im Mock-Modus).

## Aufbau

```
common/        gemeinsame Formate, Konfiguration, MCP-Hilfen, Agenten-Runtime, LLM-Anbindung (+ Offline-Mock)
sisit/         core/ (Katalog, Simulation, Service) · api_rest.py · api_mcp.py · agent.py · static/ (Editor)
siproms/       core/ (Modelle, Service) · api_rest.py · api_mcp.py · agent.py · connectors.py (→ SISIT) · static/
simos/         core/ (Operator-Service, Journal) · connectors/{rest,mcp,agent}.py · api_*.py · agent.py · static/
eval/          scenarios.py · run.py (Benchmark) · effort.py (Aufwand) · report.py
examples/      plant_basic.json (Demo-Linie)
```

Die Fachlogik liegt pro App genau einmal in `core/`. Die Kanäle sind dünne Adapter darüber. Nur so lassen sich
Performance, Fehlerverhalten und Aufwand der *Kanäle* vergleichen und nicht die von drei verschiedenen
Implementierungen.

## Ein neues Feature hinzufügen

Am Beispiel NOT-HALT (`emergency_stop`, mit `# >>> feature: emergency_stop` markiert):

1. **Kern**: `PlantService.emergency_stop()` in [sisit/core/service.py](sisit/core/service.py)
2. **A**: Endpunkt + Body-Modell in [sisit/api_rest.py](sisit/api_rest.py) und Client-Methode in [simos/connectors/rest.py](simos/connectors/rest.py)
3. **B**: Tool mit Beschreibung in [sisit/api_mcp.py](sisit/api_mcp.py) und Aufruf in [simos/connectors/mcp.py](simos/connectors/mcp.py)
4. **C**: serverseitig nichts, denn der SISIT-Agent sieht das neue MCP-Tool automatisch. Clientseitig ein Satz in [simos/connectors/agent.py](simos/connectors/agent.py)
5. SIMOS-Aktion registrieren ([simos/core/service.py](simos/core/service.py) `ACTIONS`) und Szenario in [eval/scenarios.py](eval/scenarios.py)

Neue Feature-Blöcke bitte immer mit `# >>> feature: <name>` / `# <<< feature: <name>` umschließen, sonst fehlen sie
in der Aufwandsmessung.
