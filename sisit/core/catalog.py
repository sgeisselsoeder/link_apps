"""SISIT-Baukasten: parametrierbare, vorgefertigte Anlagenteile."""
from __future__ import annotations

from common.schemas import ComponentTypeSpec, ParamSpec

CATALOG: dict[str, ComponentTypeSpec] = {
    "source": ComponentTypeSpec(
        type="source", label="Quelle", has_input=False,
        description="Erzeugt Werkstücke mit fester Rate.",
        params=[ParamSpec(name="rate_per_min", default=6.0, unit="1/min", min=0, max=600,
                          description="Erzeugte Teile pro Minute")]),
    "conveyor": ComponentTypeSpec(
        type="conveyor", label="Förderband",
        description="Transportiert Teile mit Laufzeit Länge/Geschwindigkeit.",
        params=[ParamSpec(name="length_m", default=5.0, unit="m", min=0.1, max=200),
                ParamSpec(name="speed_m_s", default=0.5, unit="m/s", min=0, max=5),
                ParamSpec(name="capacity", type="int", default=10, min=1, max=1000)]),
    "machine": ComponentTypeSpec(
        type="machine", label="Maschine",
        description="Bearbeitet je ein Teil pro Takt; kann zufällig ausfallen.",
        params=[ParamSpec(name="cycle_time_s", default=8.0, unit="s", min=0.1, max=3600),
                ParamSpec(name="mtbf_h", default=0.0, unit="h", min=0, max=10000,
                          description="Mittlere Zeit zwischen Ausfällen, 0 = nie"),
                ParamSpec(name="power_kw", default=5.0, unit="kW", min=0, max=1000)]),
    "buffer": ComponentTypeSpec(
        type="buffer", label="Puffer",
        description="Speichert Teile bis zur Kapazität.",
        params=[ParamSpec(name="capacity", type="int", default=20, min=1, max=100000)]),
    "sink": ComponentTypeSpec(
        type="sink", label="Senke", has_output=False,
        description="Nimmt fertige Teile auf und zählt sie.", params=[]),
    "asset": ComponentTypeSpec(
        type="asset", label="Asset (SIPROMS)",
        description=("Detailliert modelliertes Asset aus SIPROMS. Verhalten aus dem plant_interface "
                     "des Assets; 'load' skaliert Takt und Erwärmung."),
        params=[ParamSpec(name="load", default=1.0, min=0.1, max=2.0,
                          description="Lastfaktor relativ zum Nennpunkt")]),
}


def default_params(ctype: str) -> dict:
    return {p.name: p.default for p in CATALOG[ctype].params}
