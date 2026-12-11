"""SIPROMS – einfache physikalische Asset-Modelle (gewöhnliche DGLs, RK4).

* MotorDrive  – Gleichstrommotor mit Lastmoment, Wicklungserwärmung (2 Zustände)
* Pump        – Motor + Kreiselpumpe (Affinitätsgesetze), Förderstrom
* Tank        – Füllstand nach Torricelli mit Zu- und Ablauf

Jedes Modell leitet aus seinem Nennarbeitspunkt ein *reduziertes*
``PlantInterface`` ab, das SISIT ohne die Physik nachrechnen kann.
"""
from __future__ import annotations

import math
from typing import Callable

from common.schemas import ParamSpec, PlantInterface, ThermalModel

Vector = list[float]


def _p(name, default, unit="", lo=None, hi=None, desc=""):
    return ParamSpec(name=name, default=default, unit=unit, min=lo, max=hi, description=desc)


class AssetModel:
    asset_type = ""
    label = ""
    description = ""
    PARAMS: list[ParamSpec] = []
    INPUTS: dict[str, str] = {}  # Eingang -> Beschreibung (Standard 1.0)
    STATES: list[str] = []
    default_dt = 0.01

    def __init__(self, params: dict[str, float] | None = None):
        self.p = {s.name: float(s.default) for s in self.PARAMS}
        if params:
            self.update(params)

    def update(self, params: dict[str, float]) -> None:
        specs = {s.name: s for s in self.PARAMS}
        for k, v in params.items():
            if k not in specs:
                raise ValueError(f"unknown parameter '{k}' for {self.asset_type} (known: {sorted(specs)})")
            v = float(v)
            s = specs[k]
            if s.min is not None and v < s.min or s.max is not None and v > s.max:
                raise ValueError(f"parameter '{k}'={v} outside [{s.min}, {s.max}]")
            self.p[k] = v

    # zu implementieren
    def initial_state(self) -> Vector: ...
    def derivatives(self, x: Vector, u: dict[str, float]) -> Vector: ...
    def outputs(self, x: Vector, u: dict[str, float]) -> dict[str, float]: ...
    def operating_point(self) -> dict[str, float]: ...
    def plant_interface(self) -> PlantInterface: ...
    def limits(self) -> dict[str, float]:
        """Signal -> Obergrenze, für die Grenzwertprüfung."""
        return {}

    def clamp(self, x: Vector) -> Vector:
        return x

    # -- Integration -----------------------------------------------------------
    def simulate(self, duration_s: float, inputs: dict[str, float | list] | None = None,
                 dt: float | None = None, samples: int = 200) -> dict:
        dt = dt or self.default_dt
        steps = int(math.ceil(duration_s / dt))
        if steps > 400_000:
            raise ValueError(f"too many steps ({steps}); increase dt or shorten duration")
        profile = {k: _profile(v) for k, v in (inputs or {}).items()}
        unknown = set(profile) - set(self.INPUTS)
        if unknown:
            raise ValueError(f"unknown inputs {sorted(unknown)} (known: {sorted(self.INPUTS)})")
        every = max(1, steps // samples)
        x = self.initial_state()
        series: dict[str, list[float]] = {}
        times: list[float] = []
        peak: dict[str, float] = {}
        limits = self.limits()
        first_violation: dict[str, float] = {}
        t = 0.0
        for i in range(steps + 1):
            u = {k: f(t) for k, f in profile.items()}
            for k in self.INPUTS:
                u.setdefault(k, 1.0)
            if i % every == 0 or i == steps:
                y = self.outputs(x, u)
                times.append(round(t, 4))
                for k, v in {**y, **{f"in_{k}": v for k, v in u.items()}}.items():
                    series.setdefault(k, []).append(round(v, 5))
            y = self.outputs(x, u)
            for k, v in y.items():
                peak[k] = max(peak.get(k, -math.inf), v)
                if k in limits and v > limits[k] and k not in first_violation:
                    first_violation[k] = round(t, 3)
            if i == steps:
                break
            x = self.clamp(_rk4(lambda s: self.derivatives(s, u), x, dt))
            t += dt
        final = self.outputs(x, {k: (profile[k](t) if k in profile else 1.0) for k in self.INPUTS})
        return {
            "t": times, "signals": series,
            "summary": {
                "duration_s": round(t, 3), "dt": dt,
                "final": {k: round(v, 4) for k, v in final.items()},
                "max": {k: round(v, 4) for k, v in peak.items()},
                "limits": limits,
                "limit_exceeded": bool(first_violation),
                "first_violation_s": first_violation,
            },
        }


def _rk4(f: Callable[[Vector], Vector], x: Vector, dt: float) -> Vector:
    k1 = f(x)
    k2 = f([a + dt / 2 * b for a, b in zip(x, k1)])
    k3 = f([a + dt / 2 * b for a, b in zip(x, k2)])
    k4 = f([a + dt * b for a, b in zip(x, k3)])
    return [a + dt / 6 * (b + 2 * c + 2 * d + e) for a, b, c, d, e in zip(x, k1, k2, k3, k4)]


def _profile(spec: float | list) -> Callable[[float], float]:
    """Konstante oder stückweise konstantes Profil [[t0, v0], [t1, v1], ...]."""
    if isinstance(spec, (int, float)):
        return lambda t, v=float(spec): v
    points = sorted((float(t), float(v)) for t, v in spec)
    if not points:
        raise ValueError("empty input profile")

    def f(t: float) -> float:
        value = points[0][1]
        for t0, v in points:
            if t >= t0:
                value = v
        return value

    return f


# ---------------------------------------------------------------------------
class MotorDrive(AssetModel):
    asset_type = "motor_drive"
    label = "Motorantrieb"
    description = "Gleichstrommotor mit Lastmoment und thermischem Wicklungsmodell (antreibende Maschine)."
    PARAMS = [
        _p("voltage_v", 400, "V", 1, 1000, "Nennspannung"),
        _p("resistance_ohm", 0.8, "Ω", 0.01, 50, "Ankerwiderstand"),
        _p("k_motor", 1.2, "Nm/A", 0.01, 20, "Motorkonstante (= V·s/rad)"),
        _p("inertia_kgm2", 0.08, "kg·m²", 0.001, 100),
        _p("friction_nms", 0.005, "N·m·s", 0, 10),
        _p("load_torque_nm", 40, "Nm", 0, 5000, "Lastmoment bei Last 1.0"),
        _p("thermal_capacity_j_k", 8000, "J/K", 10, 1e7),
        _p("thermal_resistance_k_w", 0.05, "K/W", 1e-4, 10),
        _p("ambient_c", 25, "°C", -40, 80),
        _p("max_temp_c", 120, "°C", 40, 250, "Abschaltgrenze der Wicklung"),
        _p("cycle_time_nominal_s", 8, "s", 0.1, 3600, "Taktzeit der angetriebenen Station bei Nennlast"),
    ]
    INPUTS = {"voltage": "Spannungsfaktor (1.0 = Nennspannung)", "load": "Lastmomentfaktor (1.0 = Nennlast)"}
    STATES = ["omega_rad_s", "temp_c"]

    def initial_state(self):
        return [0.0, self.p["ambient_c"]]

    def _current(self, omega, u):
        p = self.p
        return (u["voltage"] * p["voltage_v"] - p["k_motor"] * omega) / p["resistance_ohm"]

    def _load_torque(self, omega, u):
        return u["load"] * self.p["load_torque_nm"]

    def derivatives(self, x, u):
        p = self.p
        omega, temp = x
        i = self._current(omega, u)
        torque = p["k_motor"] * i - p["friction_nms"] * omega - self._load_torque(omega, u)
        heat = i * i * p["resistance_ohm"] - (temp - p["ambient_c"]) / p["thermal_resistance_k_w"]
        return [torque / p["inertia_kgm2"], heat / p["thermal_capacity_j_k"]]

    def clamp(self, x):
        return [max(x[0], 0.0), x[1]]

    def outputs(self, x, u):
        omega, temp = x
        i = self._current(omega, u)
        return {"speed_rpm": omega * 60 / (2 * math.pi), "current_a": i, "temp_c": temp,
                "power_kw": u["voltage"] * self.p["voltage_v"] * i / 1000}

    def limits(self):
        return {"temp_c": self.p["max_temp_c"]}

    def _steady_omega(self, load=1.0):
        p = self.p
        a = p["k_motor"] ** 2 / p["resistance_ohm"] + p["friction_nms"]
        return max((p["k_motor"] * p["voltage_v"] / p["resistance_ohm"] - load * p["load_torque_nm"]) / a, 0.0)

    def operating_point(self):
        p = self.p
        omega = self._steady_omega()
        u = {"voltage": 1.0, "load": 1.0}
        i = self._current(omega, u)
        rise = i * i * p["resistance_ohm"] * p["thermal_resistance_k_w"]
        return {"speed_rpm": round(omega * 60 / (2 * math.pi), 2), "current_a": round(i, 3),
                "power_kw": round(p["voltage_v"] * i / 1000, 3), "temp_c": round(p["ambient_c"] + rise, 2),
                "temp_rise_k": round(rise, 2)}

    def plant_interface(self):
        op, p = self.operating_point(), self.p
        return PlantInterface(role="machine", cycle_time_s=p.get("cycle_time_nominal_s", 1.0), power_kw=op["power_kw"],
                              thermal=ThermalModel(tau_s=p["thermal_capacity_j_k"] * p["thermal_resistance_k_w"],
                                                   temp_rise_k_at_nominal=op["temp_rise_k"],
                                                   max_temp_c=p["max_temp_c"], ambient_c=p["ambient_c"]))


class Pump(MotorDrive):
    asset_type = "pump"
    label = "Kreiselpumpe"
    description = "Motor + Kreiselpumpe: Moment ~ ω², Förderstrom ~ ω. Füllt Chargen fester Größe."
    PARAMS = [s for s in MotorDrive.PARAMS if s.name not in ("load_torque_nm", "cycle_time_nominal_s")] + [
        _p("pump_torque_coeff", 3.3e-4, "Nm/(rad/s)²", 1e-7, 1, "Lastmoment = k·ω²"),
        _p("flow_per_rad_l", 0.02, "l/rad", 1e-5, 10, "Förderstrom je rad/s"),
        _p("batch_volume_l", 50, "l", 0.1, 1e5, "Volumen je Charge (= ein Teil in SISIT)"),
    ]
    INPUTS = {"voltage": "Spannungsfaktor / Drehzahlvorgabe", "load": "Gegendruck-/Viskositätsfaktor"}

    def _load_torque(self, omega, u):
        return u["load"] * self.p["pump_torque_coeff"] * omega * omega

    def outputs(self, x, u):
        out = super().outputs(x, u)
        out["flow_l_s"] = x[0] * self.p["flow_per_rad_l"]
        return out

    def _steady_omega(self, load=1.0):
        p = self.p
        a = load * p["pump_torque_coeff"]
        b = p["k_motor"] ** 2 / p["resistance_ohm"] + p["friction_nms"]
        c = -p["k_motor"] * p["voltage_v"] / p["resistance_ohm"]
        return (-b + math.sqrt(b * b - 4 * a * c)) / (2 * a)

    def operating_point(self):
        op = super().operating_point()
        op["flow_l_s"] = round(self._steady_omega() * self.p["flow_per_rad_l"], 4)
        return op

    def plant_interface(self):
        iface = super().plant_interface()
        iface.cycle_time_s = round(self.p["batch_volume_l"] / self.operating_point()["flow_l_s"], 4)
        return iface


class Tank(AssetModel):
    asset_type = "tank"
    label = "Tank"
    description = "Behälter mit Zulauf und freiem Ablauf (Torricelli). Wird in SISIT ein Puffer."
    PARAMS = [
        _p("area_m2", 2.0, "m²", 0.01, 1000),
        _p("height_m", 2.0, "m", 0.1, 100, "Maximale Füllhöhe"),
        _p("outflow_coeff", 0.01, "m^2.5/s", 1e-6, 10, "Ablauf = c·√h"),
        _p("inflow_l_s", 8.0, "l/s", 0, 1e4, "Zulauf bei Eingang 1.0"),
        _p("initial_level_m", 0.5, "m", 0, 100),
        _p("unit_volume_l", 50, "l", 0.1, 1e5, "Volumen je Teil in SISIT"),
    ]
    INPUTS = {"inflow": "Zulauffaktor (1.0 = inflow_l_s)", "outflow": "Ventilstellung Ablauf (1.0 = offen)"}
    STATES = ["level_m"]
    default_dt = 0.5

    def initial_state(self):
        return [min(self.p["initial_level_m"], self.p["height_m"])]

    def derivatives(self, x, u):
        p = self.p
        h = max(x[0], 0.0)
        q_in = u["inflow"] * p["inflow_l_s"] / 1000
        q_out = u["outflow"] * p["outflow_coeff"] * math.sqrt(h)
        return [(q_in - q_out) / p["area_m2"]]

    def clamp(self, x):
        return [min(max(x[0], 0.0), self.p["height_m"])]

    def outputs(self, x, u):
        p, h = self.p, x[0]
        return {"level_m": h, "volume_l": h * p["area_m2"] * 1000,
                "outflow_l_s": u["outflow"] * p["outflow_coeff"] * math.sqrt(max(h, 0)) * 1000,
                "fill_pct": 100 * h / p["height_m"]}

    def limits(self):
        return {"fill_pct": 99.0}

    def operating_point(self):
        p = self.p
        h = min((p["inflow_l_s"] / 1000 / p["outflow_coeff"]) ** 2, p["height_m"])
        return {"level_m": round(h, 4), "fill_pct": round(100 * h / p["height_m"], 2),
                "overflow": float(h >= p["height_m"])}

    def plant_interface(self):
        p = self.p
        cap = max(int(p["area_m2"] * p["height_m"] * 1000 // p["unit_volume_l"]), 1)
        return PlantInterface(role="buffer", capacity=cap, power_kw=0.0)


MODELS: dict[str, type[AssetModel]] = {m.asset_type: m for m in (MotorDrive, Pump, Tank)}
