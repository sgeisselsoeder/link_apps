# Methodik: Vergleich REST · MCP · Agenten

Ziel ist ein Vergleich der drei Interop-Varianten in vier Dimensionen: **Funktionalität, Performance,
Fehlerrate und Aufwand beim Hinzufügen neuer Features**. Alle Zahlen erzeugt `python -m eval.run`.

## Versuchsaufbau

- Drei getrennte Prozesse (SISIT, SIPROMS, SIMOS), Kommunikation ausschließlich über HTTP.
- **Gleiche Fachlogik, verschiedene Kanäle**: Jede App hat ihre Logik einmal in `core/`. REST-Endpunkte, MCP-Tools
  und Agent sind dünne Adapter. Gemessen wird damit der Kanal, nicht die Implementierung.
- Ein Eingriff läuft wie im Betrieb: Benchmark → SIMOS (`/api/ops/<aktion>`, Kanal als Parameter) → Kanal → SISIT
  bzw. SIPROMS. Die Asset-Übergabe läuft über SIPROMS (`/api/assets/<id>/publish`) → Kanal → SISIT.
- Bei C ist jeder Eingriff eine Agentenkette. Der SIMOS-Agent erhält den Auftrag in natürlicher Sprache und delegiert
  per `ask_agent` an den SISIT- oder SIPROMS-Agenten. Dieser ruft die MCP-Tools seiner eigenen App in-process auf.
  Bei der Asset-Übergabe sind es drei Agenten (SIPROMS → SISIT), weil die AssetDefinition als JSON durch das LLM läuft.

## Bewertung: unabhängiges Orakel

Ob ein Eingriff gewirkt hat, entscheidet **nicht** die Antwort des Kanals, sondern ein separater REST-Zugriff auf den
tatsächlichen Zustand von SISIT/SIPROMS (`eval/scenarios.py`, Klasse `Oracle`). Vor jedem Lauf wird die Demo-Anlage
neu geladen, so dass alle Läufe vom gleichen Zustand ausgehen.

| Ergebnisklasse | Bedeutung |
|---|---|
| Erfolg | Wirkung bestätigt bzw. Fehlerfall korrekt gemeldet **und** Zustand unverändert |
| Falsche Erfolgsmeldung | Kanal meldet „ok“, die Wirkung stimmt aber nicht (typisch für LLM-Fehler: falsche ID, falscher Wert) |
| Gemeldeter Fehlschlag | Kanal meldet selbst einen Fehler bei einem gültigen Auftrag |
| Fehler nicht erkannt | Ungültiger Auftrag wurde nicht als Fehler gemeldet oder hat den Zustand verändert |
| Transport/Timeout | Exception, HTTP-5xx, Zeitüberschreitung |

Bei C werden Leseergebnisse aus dem Freitext geprüft. Beispiele: Die korrekte Teilezahl muss in der Antwort stehen.
Bei der Grenzwertprüfung muss die Aussage zur tatsächlichen SIPROMS-Simulation passen. Bei Fehlerfällen muss die
Antwort einen Fehler benennen. Die Muster stehen in `eval/scenarios.py` (`ERR_RE`, `POS_LIMIT_RE`, `NEG_LIMIT_RE`).

## Szenarien

14 funktionale Szenarien (Lesen, Parameter, Start/Stopp, Störung, Simulation, NOT-HALT, Asset-Prüfung in SIPROMS,
Asset-Übergabe mit Datentreue-Prüfung) und 5 Fehlerfälle (unbekannte Komponente, Wert außerhalb des Bereichs,
unbekannter Parameter, Quittieren ohne Störung, unbekanntes Asset). Die Werte variieren je Wiederholung, damit ein
schon gesetzter Wert nicht als Erfolg durchgeht.

## Kennzahlen

- **Funktionalität**: Erfolgsquote je Szenario und Kanal.
- **Fehlerrate**: Verteilung auf die Ergebnisklassen oben.
- **Performance**: Ende-zu-Ende-Latenz p50/p95 je Szenario. Durchsatz mit wiederholtem `set_param`, seriell und mit
  Parallelität 8. Bei C zusätzlich LLM-Aufrufe, Tokens, beteiligte Agenten und Tool-Aufrufe je Eingriff (aus dem
  Trace aller Agenten der Kette summiert).
- **Aufwand**: Logische Codezeilen je Feature und Kanal, getrennt nach Server (bietet an) und Client (nutzt), dazu
  die Zahl berührter Dateien. Der einmalige Infrastruktur-Code je Kanal wird separat ausgewiesen. Messung über
  `# >>> feature:`-Marker (`eval/effort.py`). Für C wird der Wert zusätzlich *inklusive* des benötigten MCP-Tools
  angegeben, weil die Agenten auf den MCP-Tools aufsetzen.

## Bekannte Verzerrungen und Grenzen

- **Mock-Modus**: Mit `--mock` ersetzt ein regelbasierter Planer das LLM. Er versteht nur die Formulierungen der
  Konnektoren. Die C-Werte zeigen dann nur den Protokoll-Overhead (zwei bis drei HTTP-Hops, Serialisierung) und sagen
  nichts über Qualität oder Latenz eines Modells. Aussagekräftige C-Werte gibt es nur mit `LLM_MODE=openai`.
- **MCP-Sitzungen**: Standard ist eine dauerhafte Sitzung je Server (`MCP_SESSION_MODE=pooled`), wie bei echten
  MCP-Clients. Mit `MCP_SESSION_MODE=per_call` baut jeder Aufruf eine eigene Sitzung auf. Gemessen kostet das etwa
  15 ms statt etwa 2 ms je Aufruf. Beide Modi lassen sich vergleichen.
- **REST** nutzt einen gemeinsamen HTTP-Client mit Keep-Alive. Damit sind die Bedingungen für A und B gleich.
- **Monitoring** in der SIMOS-Oberfläche liest immer per REST (1 s Polling). Verglichen werden die *Eingriffe*.
- **Aufwand in LOC** ist ein Näherungsmaß. Nicht erfasst sind Spezifikationsqualität (z. B. wie gut eine
  Tool-Beschreibung für das LLM formuliert sein muss), Testaufwand und UI-Arbeit. Dafür empfiehlt sich ergänzend ein
  echtes Experiment: ein neues Feature je Kanal implementieren und die Zeit messen. Die Marker machen den Diff
  vergleichbar.
- **Asset-Prüfung** (~0,7 s) ist durch die RK4-Integration in SIPROMS dominiert und für alle Kanäle gleich. Der
  Kanalunterschied zeigt sich dort nur relativ.

## Empfohlener Ablauf für die Auswertung

```bash
# 1) Basislinie offline (schnell, deterministisch)
.venv/bin/python -m eval.run --spawn --mock --reps 10 --agent-reps 10
# 2) Echter Endpunkt, mehrere Modelle nacheinander (LLM_MODEL in .env bzw. Umgebung wechseln)
LLM_MODEL=modell-a .venv/bin/python -m eval.run --spawn --reps 5 --agent-reps 5
LLM_MODEL=modell-b .venv/bin/python -m eval.run --spawn --reps 5 --agent-reps 5
# 3) MCP-Sitzungsmodus vergleichen
MCP_SESSION_MODE=per_call .venv/bin/python -m eval.run --spawn --mock --channels rest,mcp
```

Jeder Lauf landet in einem eigenen Ordner unter `eval/results/` und ist damit vergleichbar.
