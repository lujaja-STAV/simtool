"""Effort curves of the vehicle for Performance → Static requirements (REQ-PERF-061), limited by the catenary
current for several line voltages (REQ-PERF-062), for a train of n vehicles in multiple traction (REQ-PERF-056).

Detailed analysis at several line voltages (REQ-PERF-103): at each voltage U the traction effort is the envelope of
the motors reduced by the table «Traction against line voltage» of the vehicle (REQ-VEH-100), limited by the line
current (P_wheel/η + P_aux ≤ I·U) and, when asked, by the maximum acceleration on level track
(F ≤ m_eq·a_max + R(v)); the line current of the train is I = n·(F·v/η + P_aux)/U."""
from __future__ import annotations

import numpy as np

from ..vehicle.model import KMH, Capability, towed_masses
from .run import DEFAULT_CASE
from .static import traction_fraction

#: settings of the curves, kept in ``project["performance"]["curves"]`` (absent keys take these values)
DEFAULTS = {"I_catenary_max_A": 0, "aux_P_kW": DEFAULT_CASE["aux_P_kW"], "vehicles": 1, "voltages": "",
            "towed_static_t": 0.0, "towed_dynamic_t": "", "a_limit": False, "a_max_mps2": DEFAULT_CASE["a_max_mps2"]}
LABELS = {"I_catenary_max_A": "Catenary current limit of the train in traction (A)",
          "aux_P_kW": "Auxiliary power per vehicle (kW)", "vehicles": "Vehicles in multiple traction",
          "voltages": "Line voltages to check (V)",
          "towed_static_t": "Towed static mass (t)", "towed_dynamic_t": "Towed dynamic mass (t, empty = static)",
          "a_limit": "Limit by the maximum acceleration", "a_max_mps2": "Maximum acceleration (m/s²)"}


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
    al = s["a_limit"]
    al = (al.strip().lower() not in ("false", "no", "0", "off", "")) if isinstance(al, str) else bool(al)
    try:
        am = float(s["a_max_mps2"])
    except (TypeError, ValueError):
        raise ValueError("The maximum acceleration must be a number") from None
    if al and not am > 0:
        raise ValueError("The maximum acceleration must be above 0 m/s²")
    return {**s, "I_catenary_max_A": I, "aux_P_kW": P, "vehicles": int(n), "towed_static_t": ts, "towed_dynamic_t": td,
            "a_limit": al, "a_max_mps2": am}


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


def limited_traction(cap: Capability, v, U: float, I_lim: float, P0: float, k: float = 1.0,
                     a_max: float | None = None):
    """Traction effort of one vehicle at the line voltage U: the envelope reduced by the table of the vehicle
    (REQ-VEH-100), limited by the line current as in the simulation (REQ-PERF-023: P_wheel/η + P_aux ≤ I_lim·U) and,
    with ``a_max``, by the maximum acceleration on level track (REQ-PERF-103)."""
    v = np.asarray(v, float)
    F = k * cap.traction(v, U)
    if I_lim > 0:
        P_w = max(I_lim * U - P0, 0.0) * cap.eta_traction
        F = np.minimum(F, P_w / np.maximum(v, 1e-3))
    if a_max is not None:
        F = np.minimum(F, np.maximum(cap.m_eq * a_max + cap.resistance(v), 0.0))
    return F


def line_current(cap: Capability, v, F, U: float, P0: float):
    """Line current of one vehicle (A) when it pulls with F (N) at v (m/s): (F·v/η + P_aux)/U (REQ-PERF-103)."""
    v = np.asarray(v, float)
    return (np.asarray(F, float) * v / cap.eta_traction + P0) / U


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
    a_max = s["a_max_mps2"] if s["a_limit"] else None
    per_U = bool(I_lim > 0 or cap.line_voltage or a_max is not None)
    lim = {U: limited_traction(cap, v, U, I_lim, P0, a_max=a_max) for U in Us} if per_U else {}
    cur = {U: line_current(cap, v, lim.get(U, F), U, P0) * n for U in Us}
    groups = requirement_points(project, load, mode)
    groups.setdefault((0.0, 1.0), [])
    acc = []
    for (g, k), pts in sorted(groups.items()):
        a = cap.acceleration(v, g, k)
        a_lim = [(U, (limited_traction(cap, v, U, I_lim, P0, k, a_max) - cap.resistance(v) - cap.grade_force(g)) / cap.m_eq)
                 for U in lim]
        acc.append({"gradient": g, "k": k, "points": pts, "a": a, "limited": a_lim})
    rows = []
    speeds = [x for x in (0, 20, 40, 60, 80, 100, 120, 140, 160, 200, 250) if x <= cap.v_max * KMH + 1e-6]
    for U in Us:
        Fl = lim.get(U, F)
        Fv = limited_traction(cap, v, U, I_lim, P0) if per_U else F     # without the acceleration limit
        cut = np.nonzero(Fv < F - 1e-6)[0]                              # where the voltage or the current cuts it
        Fs = [float(limited_traction(cap, x / KMH, U, I_lim, P0, a_max=a_max)) if per_U else float(cap.traction(x / KMH))
              for x in speeds]
        kp, ke = cap.line_factors(U)
        rows.append({"U_V": U, "limit_from_kmh": float(v[cut[0]] * KMH) if len(cut) else None,
                     "P_wheel_max_kW": float(np.max(Fl * v) * n / 1e3),
                     "effort_kN": [float(f) * n / 1e3 for f in Fs],
                     "acc": [float((f - cap.resistance(x / KMH)) / cap.m_eq) for f, x in zip(Fs, speeds)],
                     "I_line_A": [float(line_current(cap, x / KMH, f, U, P0)) * n for f, x in zip(Fs, speeds)],
                     "I_line_max_A": float(np.max(cur[U])), "k_power": kp, "k_effort": ke})
    return {"settings": s, "voltages": Us, "I_lim_vehicle_A": I_lim, "n": n, "v_kmh": v * KMH, "current": cur,
            "I_lim_train_A": I_lim * n, "a_max": a_max,
            "train": {"traction": F * n, "brake": E * n, "friction": cap.friction_capacity(E) * n,
                      "resistance": cap.resistance(v) * n},
            "limited": {U: f * n for U, f in lim.items()}, "acc": acc, "speeds": speeds, "rows": rows}
