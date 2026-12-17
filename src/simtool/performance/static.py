"""Static validation of performance requirements (no route needed)."""
from __future__ import annotations

import math

import numpy as np

from ..vehicle.model import KMH, capability, towed_masses
from ..vehicle.motor import WHEEL_CHOICES, wheel_state

#: Requirement types: fields they use, unit of the result and pass direction.
COMMON = ["load", "mode", "power_source", "wheels", "gradient_permil", "traction_fraction", "vehicles", "towed_static_t",
          "towed_dynamic_t", "line_voltage_V"]
#: Power source condition of a static requirement (REQ-PERF-066); empty = Electric, the behaviour before
SOURCES = [["electric", "Electric (line only)"], ["ess", "ESS (batteries only)"], ["diesel", "Diesel (gensets only)"],
           ["hybrid", "Hybrid (all sources)"]]
REQUIREMENT_TYPES = {
    "acc_initial": {"label": "Initial acceleration", "unit": "m/s²", "op": ">=", "fields": COMMON},
    "acc_at_speed": {"label": "Residual acceleration at a speed", "unit": "m/s²", "op": ">=", "fields": COMMON + ["v_kmh"]},
    "acc_mean": {"label": "Mean acceleration between two speeds", "unit": "m/s²", "op": ">=",
                 "fields": COMMON + ["v1_kmh", "v2_kmh"]},
    "time_to_speed": {"label": "Time to reach a speed", "unit": "s", "op": "<=", "fields": COMMON + ["v1_kmh", "v2_kmh"]},
    "distance_to_speed": {"label": "Distance to reach a speed", "unit": "m", "op": "<=",
                          "fields": COMMON + ["v1_kmh", "v2_kmh"]},
    "time_to_distance": {"label": "Time to reach a distance", "unit": "s", "op": "<=",
                         "fields": COMMON + ["v1_kmh", "distance_m"]},
    "balancing_speed": {"label": "Balancing speed on a gradient", "unit": "km/h", "op": ">=", "fields": COMMON},
    "brake_decel": {"label": "Electric brake deceleration", "unit": "m/s²", "op": ">=", "fields": COMMON + ["v_kmh"]},
    # REQ-PERF-076: stopping distance with the response of the brake as in EN 14531-1
    "stopping_distance": {"label": "Stopping distance", "unit": "m", "op": "<=",
                          "fields": COMMON + ["v_kmh", "brake", "t_a_s", "t_b_s", "decel_mps2"]},
}
#: brake of a stopping distance (REQ-PERF-076)
BRAKES = [["emergency", "Emergency (friction brake only)"], ["service", "Service (electric + friction, blended)"]]

FIELD_LABELS = {"load": "Load case", "mode": "Mode", "power_source": "Power source condition", "wheels": "Wheels", "gradient_permil": "Gradient (‰)",
                "traction_fraction": "Traction available (p.u.)", "vehicles": "Vehicles in multiple traction",
                "towed_static_t": "Towed static mass (t)", "towed_dynamic_t": "Towed dynamic mass (t, empty = static)", "v_kmh": "Speed (km/h)",
                "distance_m": "Distance (m)", "v1_kmh": "From (km/h)", "v2_kmh": "To (km/h)", "brake": "Brake",
                "t_a_s": "Delay time t_a (s)", "t_b_s": "Build-up time t_b (s)",
                "decel_mps2": "Service deceleration (m/s², service brake only)",
                "line_voltage_V": "Line voltage (V, empty = nominal)"}


def default_requirements() -> list[dict]:
    """Example requirements (generic)."""
    R = lambda i, t, name, limit, **kw: {"id": i, "type": t, "name": name, "limit": limit,
                                          "load": kw.pop("load", "AW2"), "mode": kw.pop("mode", "normal"),
                                          "gradient_permil": kw.pop("g", 0), "traction_fraction": kw.pop("k", 1.0), **kw}
    return [
        R("P-01", "acc_initial", "Starting acceleration on level track", 1.2),
        R("P-02", "acc_mean", "Mean acceleration 0–40 km/h", 1.0, v1_kmh=0, v2_kmh=40),
        R("P-03", "time_to_speed", "Time 0–70 km/h at full load", 35, load="AW3", v1_kmh=0, v2_kmh=70),
        R("P-08", "time_to_distance", "Time to cover 500 m from standstill", 45, load="AW3", distance_m=500),
        R("P-04", "acc_at_speed", "Residual acceleration at 60 km/h", 0.4, v_kmh=60),
        R("P-05", "acc_initial", "Start on a 60 ‰ gradient with one motor converter out", 0.3, load="AW3", g=60,
          mode="mc1_out"),
        R("P-06", "balancing_speed", "Speed on a 40 ‰ gradient", 40, g=40),
        R("P-07", "brake_decel", "Electric brake deceleration at 50 km/h", 1.0, v_kmh=50),
    ]


def evaluate(project: dict, req: dict) -> dict:
    t = req.get("type")
    meta = REQUIREMENT_TYPES.get(t)
    if meta is None:
        return {**_base(req), "error": f"Unknown requirement type: {t}"}
    g = float(req.get("gradient_permil") or 0)
    extra: dict = {}
    try:
        k = traction_fraction(req)
        n = vehicles(req)
        ts, td = towed_masses(req.get("towed_static_t"), req.get("towed_dynamic_t"))
        # n vehicles coupled (REQ-PERF-056): effort, mass, rotating mass and the whole running resistance are n times
        # those of one vehicle, so accelerations, times, distances and speeds are those of one vehicle. The towed
        # load (REQ-PERF-064) is hauled by all of them: each vehicle is given 1/n of it.
        src = source_of(req)
        cap = capability(project, str(req.get("load", "AW0")), req.get("mode") or None,
                         vehicles=n, towed_static_t=ts, towed_dynamic_t=td, source=src,
                         wheels=wheel_state(req.get("wheels")))                    # REQ-PERF-096
        U = line_voltage(req)
        if U is not None and cap.line_ok:                                # REQ-PERF-105: at that line voltage
            cap.U_eval = U
        if src in ("ess", "diesel") and cap.P_sources <= 0:          # REQ-PERF-066: say why instead of a result
            why = "; ".join(cap.source_notes) or ("no traction battery can give power" if src == "ess" else "no genset gives power")
            return {**_base(req), "error": f"Condition {dict(SOURCES)[src]}: {why}"}
        if t == "acc_initial":
            val = float(cap.acceleration(0.01, g, k))
        elif t == "acc_at_speed":
            val = float(cap.acceleration(float(req["v_kmh"]) / KMH, g, k))
        elif t in ("acc_mean", "time_to_speed", "distance_to_speed"):
            v1, v2 = float(req.get("v1_kmh") or 0) / KMH, float(req["v2_kmh"]) / KMH
            tt, xx = cap.time_between(v1, v2, g, k)
            val = {"acc_mean": (v2 - v1) / tt if math.isfinite(tt) and tt > 0 else 0.0,
                   "time_to_speed": tt, "distance_to_speed": xx}[t]
        elif t == "time_to_distance":
            val = cap.time_to_distance(float(req["distance_m"]), float(req.get("v1_kmh") or 0) / KMH, g, k)
        elif t == "balancing_speed":
            val = cap.balancing_speed(g, k) * KMH
        elif t == "stopping_distance":
            st = stopping(cap, float(req["v_kmh"]) / KMH, g, str(req.get("brake") or "emergency"),
                          float(req.get("t_a_s") or 0), float(req.get("t_b_s") or 0), req.get("decel_mps2"))
            val = st["distance_m"]
            extra = st
        else:  # brake_decel
            v = float(req["v_kmh"]) / KMH
            val = float((cap.electric_brake(v) + cap.resistance(v) + cap.grade_force(g)) / cap.m_eq)
    except (KeyError, TypeError, ValueError) as exc:
        msg = str(exc)
        return {**_base(req), "error": msg if msg.startswith("Condition ") else f"Missing or invalid data: {msg}"}
    limit = float(req.get("limit"))
    ok = val >= limit if meta["op"] == ">=" else val <= limit
    margin = ((val - limit) / abs(limit) * 100 * (1 if meta["op"] == ">=" else -1)) if math.isfinite(val) and limit else None
    out = {**_base(req), "value": val if math.isfinite(val) else None, "unit": meta["unit"], "op": meta["op"],
           "pass": bool(ok and math.isfinite(val)), "margin_pct": margin}
    if extra:
        out["detail"] = {k: v for k, v in extra.items() if k != "distance_m"}
    if src != "electric" or req.get("power_source"):
        out["P_sources_kW"] = None if not math.isfinite(cap.P_sources) else cap.P_sources / 1e3
        out["source_notes"] = list(cap.source_notes)
    return out


def line_voltage(req: dict) -> float | None:
    """Line voltage of a static check (V, REQ-PERF-105); None = nominal (no reduction)."""
    u = req.get("line_voltage_V")
    if u in (None, ""):
        return None
    try:
        u = float(u)
    except (TypeError, ValueError):
        raise ValueError("line voltage: give a number in V") from None
    if not (math.isfinite(u) and u > 0):
        raise ValueError("line voltage: it must be above 0 V")
    return u


def matrix_voltages(project: dict) -> list[float]:
    """Voltages of the matrix «At every voltage» (REQ-PERF-105): the thresholds of the vehicle (repeated ones once)
    and the extra voltages typed in ``performance.static_voltages``, sorted."""
    from ..vehicle.linevoltage import thresholds
    veh = project.get("vehicle") or {}
    out = set(thresholds(veh).values())
    extra = str((project.get("performance") or {}).get("static_voltages") or "")
    for part in extra.replace(";", ",").split(","):
        part = part.strip()
        if not part:
            continue
        try:
            u = float(part)
        except ValueError:
            raise ValueError(f"Extra voltages: «{part}» is not a number") from None
        if u > 0:
            out.add(u)
    return sorted(out)


def evaluate_matrix(project: dict, reqs: list[dict], voltages: list[float]) -> list[dict]:
    """Every requirement at each voltage (REQ-PERF-105): [{id, cells: [{U, value, pass, error}]}]."""
    from ..core import progress
    out = []
    n = max(len(reqs) * len(voltages), 1)
    for i, r in enumerate(reqs):
        cells = []
        for j, U in enumerate(voltages):
            if progress.cancelled():
                return out
            progress.step(i * len(voltages) + j, n, f"{r.get('id')} at {U:g} V")
            e = evaluate(project, {**r, "line_voltage_V": U})
            cells.append({"U": U, "value": e.get("value"), "pass": e.get("pass"), "error": e.get("error"),
                          "margin_pct": e.get("margin_pct")})
        out.append({"id": r.get("id"), "name": r.get("name"), "type": r.get("type"), "limit": r.get("limit"), "cells": cells})
    return out


def source_of(req: dict) -> str:
    """Power source condition of a static requirement (REQ-PERF-066): empty = «electric»."""
    v = str(req.get("power_source") or "electric").strip().lower()
    if v not in dict(SOURCES):
        raise ValueError(f"power source condition «{req.get('power_source')}» is not known (Electric, ESS, Diesel or Hybrid)")
    return v


def traction_fraction(req: dict) -> float:
    """Share of the motors that pull, 0–1 (REQ-PERF-056: values above 1 are not a number of vehicles)."""
    v = req.get("traction_fraction")
    k = 1.0 if v in (None, "") else float(v)
    if not 0.0 <= k <= 1.0:
        raise ValueError(f"traction available must be between 0 and 1 p.u. (got {k:g}); for several vehicles coupled "
                         "use the column «Vehicles»")
    return k


def vehicles(item: dict) -> int:
    """Number of vehicles in multiple traction (REQ-PERF-056), integer ≥ 1, default 1."""
    v = item.get("vehicles")
    if v in (None, ""):
        return 1
    n = float(v)
    if n < 1 or n != int(n):
        raise ValueError(f"the number of vehicles must be a whole number of 1 or more (got {v})")
    return int(n)


def _base(req):
    src = str(req.get("power_source") or "electric").strip().lower()
    return {"id": req.get("id"), "name": req.get("name"), "type": req.get("type"), "limit": req.get("limit"),
            "power_source": src, "power_source_label": dict(SOURCES).get(src, src)}


# ------------------------------------------------------------------ stopping distance (REQ-PERF-076/077, EN 14531-1)
def stopping(cap, v0: float, permil: float, brake: str = "emergency", t_a: float = 0.0, t_b: float = 0.0,
             decel=None, n: int = 2000) -> dict:
    """Stopping distance from ``v0`` (m/s): free running during the equivalent response time t_e = t_a + t_b/2
    (running resistance and gradient act), then the full brake effort of the mode down to standstill.
    *Emergency*: the friction brake only. *Service*: the electric brake blended with the friction brake (the friction
    brake uses the adhesion the electric brake leaves on each bogie), the deceleration limited to ``decel`` (m/s²).
    Positive gradient = uphill. Raises ``ValueError`` when the vehicle cannot stop (brake weaker than the gradient)."""
    if brake not in dict(BRAKES):
        raise ValueError(f"brake «{brake}» is not known (emergency or service)")
    if v0 <= 0:
        raise ValueError("the initial speed must be above 0 km/h")
    if t_a < 0 or t_b < 0:
        raise ValueError("the delay and build-up times cannot be negative")
    dmax = None
    if brake == "service":
        if decel in (None, ""):
            raise ValueError("the service brake needs its service deceleration (m/s²)")
        dmax = float(decel)
        if dmax <= 0:
            raise ValueError("the service deceleration must be above 0 m/s²")
    te = t_a + t_b / 2
    Fg = float(cap.grade_force(permil))
    # 1) free running during t_e (small time steps)
    v, x, t, h = float(v0), 0.0, 0.0, 0.01
    while t < te - 1e-12:
        dt = min(h, te - t)
        a = -(float(cap.resistance(v)) + Fg) / cap.m_eq
        vn = max(v + a * dt, 0.0)
        x += (v + vn) / 2 * dt
        t += dt
        v = vn
        if v <= 0:
            break
    x_resp, v_brake = x, v
    # 2) full brake effort, integrated in speed: dx = v·dv / b(v), dt = dv / b(v)
    vs = np.linspace(v_brake, 0.0, n)
    if brake == "service":
        E = cap.electric_brake(vs)
        B = E + cap.friction_capacity(E)
    else:
        B = cap.friction_capacity(np.zeros_like(vs))
    b = (B + cap.resistance(vs) + Fg) / cap.m_eq
    if dmax is not None:
        b = np.minimum(b, dmax)
    if v_brake > 0 and np.any(b <= 1e-4):
        raise ValueError("the brake cannot stop the vehicle on this gradient in this mode")
    trap = np.trapezoid if hasattr(np, "trapezoid") else np.trapz
    x_b = float(trap(vs / b, -vs)) if v_brake > 0 else 0.0
    t_b_ = float(trap(1 / b, -vs)) if v_brake > 0 else 0.0
    dist = x_resp + x_b
    T = t + t_b_
    return {"distance_m": dist, "time_s": T, "response_m": x_resp, "t_e_s": te,
            "mean_decel_mps2": v0 / T if T > 0 else None, "brake": brake}


def stopping_table(project: dict, load: str, permil: float, brake: str, t_a: float, t_b: float, decel,
                   speeds: list, limits: list | None = None, power_source: str = "electric") -> dict:
    """Stopping distance of every mode of the vehicle at each speed (REQ-PERF-077)."""
    from ..vehicle.model import default_mode
    modes = ((project.get("vehicle") or {}).get("modes")) or [default_mode()]
    speeds = [float(v) for v in speeds if v not in (None, "")]
    if not speeds:
        raise ValueError("enter at least one initial speed")
    lim = [None if x in (None, "") else float(x) for x in (limits or [])] + [None] * len(speeds)
    rows = []
    for m in modes:
        row = {"mode": m.get("id"), "name": m.get("name") or m.get("id"), "cells": []}
        try:
            cap = capability(project, load, m.get("id"), source=power_source)
        except (ValueError, KeyError) as exc:
            row["error"] = str(exc)
            rows.append(row)
            continue
        for v, L in zip(speeds, lim):
            if v > cap.v_max * KMH + 0.5:
                row["cells"].append({"v_kmh": v, "error": f"above the maximum speed of the mode ({cap.v_max * KMH:.0f} km/h)",
                                     "na": True})
                continue
            try:
                st = stopping(cap, v / KMH, permil, brake, t_a, t_b, decel)
                row["cells"].append({"v_kmh": v, "distance_m": st["distance_m"], "time_s": st["time_s"],
                                     "mean_decel_mps2": st["mean_decel_mps2"], "over": L is not None and st["distance_m"] > L})
            except ValueError as exc:
                row["cells"].append({"v_kmh": v, "error": str(exc)})
        rows.append(row)
    return {"speeds": speeds, "limits": lim[:len(speeds)], "rows": rows, "load": load, "gradient_permil": permil,
            "brake": brake, "brake_label": dict(BRAKES)[brake], "t_a_s": t_a, "t_b_s": t_b, "decel_mps2": decel}
