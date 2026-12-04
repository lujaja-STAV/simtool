"""Static validation of performance requirements (no route needed)."""
from __future__ import annotations

import math

from ..vehicle.model import KMH, capability, towed_masses

#: Requirement types: fields they use, unit of the result and pass direction.
COMMON = ["load", "mode", "power_source", "gradient_permil", "traction_fraction", "vehicles", "towed_static_t",
          "towed_dynamic_t"]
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
}

FIELD_LABELS = {"load": "Load case", "mode": "Mode", "power_source": "Power source condition", "gradient_permil": "Gradient (‰)",
                "traction_fraction": "Traction available (p.u.)", "vehicles": "Vehicles in multiple traction",
                "towed_static_t": "Towed static mass (t)", "towed_dynamic_t": "Towed dynamic mass (t, empty = static)", "v_kmh": "Speed (km/h)",
                "distance_m": "Distance (m)", "v1_kmh": "From (km/h)", "v2_kmh": "To (km/h)"}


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
    try:
        k = traction_fraction(req)
        n = vehicles(req)
        ts, td = towed_masses(req.get("towed_static_t"), req.get("towed_dynamic_t"))
        # n vehicles coupled (REQ-PERF-056): effort, mass, rotating mass and the whole running resistance are n times
        # those of one vehicle, so accelerations, times, distances and speeds are those of one vehicle. The towed
        # load (REQ-PERF-064) is hauled by all of them: each vehicle is given 1/n of it.
        src = source_of(req)
        cap = capability(project, str(req.get("load", "AW0")), req.get("mode") or None,
                         vehicles=n, towed_static_t=ts, towed_dynamic_t=td, source=src)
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
    if src != "electric" or req.get("power_source"):
        out["P_sources_kW"] = None if not math.isfinite(cap.P_sources) else cap.P_sources / 1e3
        out["source_notes"] = list(cap.source_notes)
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
