"""Gemeinsame Austauschformate aller drei Apps.

Dieses Modul ist der *einzige* Vertrag zwischen SISIT, SIPROMS und SIMOS.
Jede App ist allein lauffähig, aber Assets (SIPROMS -> SISIT) und
Anlagen (SISIT <-> SIMOS) werden ausschließlich in diesen Formaten
ausgetauscht – egal ob über REST, MCP oder Agenten.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field

SCHEMA_VERSION = "1.0"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# Parameter-Beschreibung (Katalog)
# ---------------------------------------------------------------------------
class ParamSpec(BaseModel):
    name: str
    type: Literal["float", "int", "bool", "str"] = "float"
    default: Any = None
    unit: str = ""
    min: float | None = None
    max: float | None = None
    description: str = ""


class ComponentTypeSpec(BaseModel):
    type: str
    label: str
    description: str
    params: list[ParamSpec]
    has_input: bool = True
    has_output: bool = True


# ---------------------------------------------------------------------------
# Asset-Format (erzeugt von SIPROMS, eingebunden von SISIT)
# ---------------------------------------------------------------------------
class ThermalModel(BaseModel):
    """Reduziertes thermisches Modell 1. Ordnung, das SISIT nachrechnen kann."""

    tau_s: float = Field(..., gt=0, description="Thermische Zeitkonstante")
    temp_rise_k_at_nominal: float = Field(..., ge=0, description="Übertemperatur bei Nennlast, Dauerbetrieb")
    max_temp_c: float = Field(..., description="Abschaltgrenze")
    ambient_c: float = 25.0


class PlantInterface(BaseModel):
    """Wie sich das Asset in einer einfachen Anlagensimulation verhält.

    SIPROMS leitet diese Kennwerte aus dem detaillierten physikalischen
    Modell ab (Arbeitspunkt), SISIT nutzt nur diese Kennwerte.
    """

    role: Literal["machine", "buffer"]
    cycle_time_s: float | None = Field(None, gt=0, description="Taktzeit bei Last 1.0 (role=machine)")
    capacity: int | None = Field(None, ge=1, description="Kapazität in Teilen (role=buffer)")
    power_kw: float = Field(0.0, ge=0, description="Leistungsaufnahme bei Nennlast")
    thermal: ThermalModel | None = None


class AssetDefinition(BaseModel):
    schema_version: str = SCHEMA_VERSION
    kind: Literal["asset"] = "asset"
    asset_id: str
    name: str
    asset_type: str
    source_app: str = "SIPROMS"
    parameters: dict[str, float]
    operating_point: dict[str, float] = Field(default_factory=dict)
    plant_interface: PlantInterface
    created_at: str = Field(default_factory=now_iso)


# ---------------------------------------------------------------------------
# Anlagen-Format (SISIT)
# ---------------------------------------------------------------------------
class Position(BaseModel):
    x: float = 0.0
    y: float = 0.0


class ComponentInstance(BaseModel):
    id: str = Field(..., pattern=r"^[a-zA-Z][a-zA-Z0-9_\-]*$")
    type: str
    name: str = ""
    params: dict[str, Any] = Field(default_factory=dict)
    position: Position = Field(default_factory=Position)
    asset: AssetDefinition | None = None


class Connection(BaseModel):
    source: str
    target: str


class PlantDefinition(BaseModel):
    schema_version: str = SCHEMA_VERSION
    kind: Literal["plant"] = "plant"
    name: str = "Neue Anlage"
    components: list[ComponentInstance] = Field(default_factory=list)
    connections: list[Connection] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Laufzeitzustand (SISIT -> SIMOS)
# ---------------------------------------------------------------------------
class ComponentState(BaseModel):
    id: str
    type: str
    state: Literal["running", "stopped", "fault", "idle", "blocked", "starved"]
    fault: str | None = None
    queue: int = 0
    processed: int = 0
    utilization: float = 0.0
    energy_kwh: float = 0.0
    temperature_c: float | None = None
    params: dict[str, Any] = Field(default_factory=dict)


class SimState(BaseModel):
    plant_name: str
    running: bool
    sim_time_s: float
    speed: float
    produced: int
    throughput_per_h: float
    wip: int
    energy_kwh: float
    components: list[ComponentState]
    events: list[dict[str, Any]] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Einheitliches Fehlerformat
# ---------------------------------------------------------------------------
class ServiceError(Exception):
    """Fachlicher Fehler, den alle drei Kanäle einheitlich abbilden."""

    status = {"not_found": 404, "invalid": 422, "conflict": 409}

    def __init__(self, code: Literal["not_found", "invalid", "conflict"], message: str):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message

    @property
    def http_status(self) -> int:
        return self.status.get(self.code, 400)

    def to_dict(self) -> dict[str, str]:
        return {"error": self.code, "message": self.message}
