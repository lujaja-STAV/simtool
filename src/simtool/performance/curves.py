"""Effort curves of the vehicle for Performance → Static requirements (REQ-PERF-061), limited by the catenary
current for several line voltages (REQ-PERF-062), for a train of n vehicles in multiple traction (REQ-PERF-056)."""
from __future__ import annotations

import numpy as np

from ..vehicle.model import KMH, Capability, towed_masses
from .run import DEFAULT_CASE
from .static import traction_fraction

#: settings of the curves, kept in ``project["performance"]["curves"]`` (absent keys take these values)
DEFAULTS = {"I_catenary_max_A": 0, "aux_P_kW": DEFAULT_CASE["aux_P_kW"], "vehicles": 1, "voltages": "",
            "towed_static_t": 0.0, "towed_dynamic_t": ""}
LABELS = {"I_catenary_max_A": "Catenary current limit of the train in traction (A)",
          "aux_P_kW": "Auxiliary power per vehicle (kW)", "vehicles": "Vehicles in multiple traction",
          "voltages": "Line voltages to check (V)",
          "towed_static_t": "Towed static mass (t)", "towed_dynamic_t": "Towed dynamic mass (t, empty = static)"}


def settings(project: dict) -> dict:
    s = {**DEFAULTS, **{k: v for k, v in ((project.get("performance") or {}).get("curves") or {}).items()
                        if v not in (None, "")}}
    try:
        I, P = float(s["I_catenary_max_A"]), float(s["aux_P_kW"])
        n = float(s["vehicles"])
    except (TypeError, ValueError):
        raise ValueError("The settings of the curves must be numbers") from None
    if I < 0 or P < 0:
        raise ValueError("The current limit and the auxiliary power cannot be negative")
    if n < 1 or n != int(n):
        raise ValueError("The number of vehicles must be a whole number of 1 or more")
    ts, td = towed_masses(s["towed_static_t"], s["towed_dynamic_t"])          # REQ-PERF-064
    return {**s, "I_catenary_max_A": I, "aux_P_kW": P, "vehicles": int(n), "towed_static_t": ts, "towed_dynamic_t": td}


def voltages(s: dict, cap: Capability) -> list[float]:
    txt = s.get("voltages")
    vals = txt if isinstance(txt, list) else str(txt or "").replace(";", ",").split(",")
    out = []
    for x in vals:
        if str(x).strip() == "":
            continue
        try:
            u = float(x)
        except ValueError:
            raise ValueError(f"Line voltage «{str(x).strip()}» is not a number") from None
        if u <= 0:
            raise ValueError("Line voltages must be positive")
        out.append(u)
    return sorted(set(out)) or [cap.U_line]


def current_limit(cap: Capability, s: dict) -> float:
    """Line current limit of one vehicle (A, 0 = none): its pantographs, and its share of the train limit."""
    lims = []
    if cap.I_pant > 0 and cap.n_pant > 0:
        lims.append(cap.I_pant * cap.n_pant)
    if s["I_catenary_max_A"] > 0:
        lims.append(s["I_catenary_max_A"] / s["vehicles"])
    return min(lims) if lims else 0.0


def limited_traction(cap: Capability, v, U: float, I_lim: float, P0: float, k: float = 1.0):
    """Traction effort of one vehicle limited by the line current as in the simulation (REQ-PERF-023): the line
    power P_wheel/η + P_aux cannot exceed I_lim·U."""
    v = np.asarray(v, float)
    F = k * cap.traction(v)
    if I_lim > 0:
        P_w = max(I_lim * U - P0, 0.0) * cap.eta_traction
        F = np.minimum(F, P_w / np.maximum(v, 1e-3))
    return F


def requirement_points(project: dict, load: str, mode: str | None) -> dict:
    """Acceleration requirements of a load case and mode, grouped by gradient and traction available:
    {(gradient, k): [(v_kmh, limit, id), ...]} (REQ-PERF-061, as REQ-PERF-035)."""
    groups: dict = {}
    for q in (project.get("performance") or {}).get("requirements") or []:
        if q.get("type") not in ("acc_initial", "acc_at_speed") or str(q.get("load")) != str(load):
            continue
        if (q.get("mode") or None) != (mode or None):
            continue
        try:
            key = (float(q.get("gradient_permil") or 0), traction_fraction(q))
            pt = (float(q.get("v_kmh") or 0.0) if q["type"] == "acc_at_speed" else 0.0, float(q["limit"]), q.get("id"))
        except (TypeError, ValueError, KeyError):
            continue
        groups.setdefault(key, []).append(pt)
    return groups


def compute(project: dict, cap: Capability, load: str, mode: str | None, n_points: int = 300) -> dict:
    """Curves of the train for the page: unlimited and limited per voltage, acceleration groups and a table."""
    s = settings(project)
    n = s["vehicles"]
    Us = voltages(s, cap)
    I_lim = current_limit(cap, s)
    P0 = s["aux_P_kW"] * 1e3
    v = np.linspace(0, cap.v_max, n_points)
    E = cap.electric_brake(v)
    F = cap.traction(v)
    lim = {U: limited_traction(cap, v, U, I_lim, P0) for U in Us} if I_lim > 0 else {}
    groups = requirement_points(project, load, mode)
    groups.setdefault((0.0, 1.0), [])
    acc = []
    for (g, k), pts in sorted(groups.items()):
        a = cap.acceleration(v, g, k)
        a_lim = [(U, (limited_traction(cap, v, U, I_lim, P0, k) - cap.resistance(v) - cap.grade_force(g)) / cap.m_eq)
                 for U in lim]
        acc.append({"gradient": g, "k": k, "points": pts, "a": a, "limited": a_lim})
    rows = []
    speeds = [x for x in (0, 20, 40, 60, 80, 100, 120, 140, 160, 200, 250) if x <= cap.v_max * KMH + 1e-6]
    for U in Us:
        Fl = limited_traction(cap, v, U, I_lim, P0) if I_lim > 0 else F
        cut = np.nonzero(Fl < F - 1e-6)[0]
        Fs = [limited_traction(cap, x / KMH, U, I_lim, P0) if I_lim > 0 else cap.traction(x / KMH) for x in speeds]
        rows.append({"U_V": U, "limit_from_kmh": float(v[cut[0]] * KMH) if len(cut) else None,
                     "P_wheel_max_kW": float(np.max(Fl * v) * n / 1e3),
                     "effort_kN": [float(f) * n / 1e3 for f in Fs],
                     "acc": [float((f - cap.resistance(x / KMH)) / cap.m_eq) for f, x in zip(Fs, speeds)]})
    return {"settings": s, "voltages": Us, "I_lim_vehicle_A": I_lim, "n": n, "v_kmh": v * KMH,
            "train": {"traction": F * n, "brake": E * n, "friction": cap.friction_capacity(E) * n,
                      "resistance": cap.resistance(v) * n},
            "limited": {U: f * n for U, f in lim.items()}, "acc": acc, "speeds": speeds, "rows": rows}
