"""Parameter sweeps (REQ-PERF-074): one parameter between two values, every chosen case run at every value, and how
the key results change. The project is never changed: each value is applied to a copy."""
from __future__ import annotations

import copy

import numpy as np

from .batch import run_cases

MAX_VALUES = 15

#: results of a case followed against the parameter: key → (label, unit)
METRICS = {"time_running_s": ("Running time", "s"), "E_line_net_kWh": ("Net line energy", "kWh"),
           "I_line_max_A": ("Maximum line current", "A"), "v_max_kmh": ("Maximum speed reached", "km/h"),
           "winding_max_C": ("Maximum winding temperature", "°C"), "rotor_avg_max_C": ("Maximum rotor temperature", "°C"),
           "cell_max_C": ("Maximum cell temperature", "°C"), "coolant_max_C": ("Maximum coolant temperature", "°C")}
#: the results that come from the thermal model of the motor (check box «Motor temperatures»)
THERMAL = ("winding_max_C", "rotor_avg_max_C")
#: the results that come from the thermal model of the traction battery (check box «Battery temperatures», REQ-PERF-098)
BATTERY = ("cell_max_C", "coolant_max_C")

#: fields of the cases that can be swept: key → label
CASE_PARAMS = {"adhesion_traction": "Traction adhesion", "adhesion_brake": "Braking adhesion", "vehicles": "Vehicles in multiple traction",
               "towed_static_t": "Towed mass (t)", "aux_P_kW": "Auxiliary power per vehicle (kW)", "U_traction_V": "Line voltage in traction (V)",
               "U_regen_V": "Line voltage limit of regeneration (V)", "regen_fraction": "Share of regeneration accepted",
               "a_max_mps2": "Maximum acceleration (m/s²)", "decel_mps2": "Service deceleration (m/s²)",
               "I_catenary_max_A": "Line current limit (A)", "time_supplement_pct": "Running-time supplement (%)",
               "coast_to_kmh": "Coast down to (km/h) before braking"}


#: parameters of components that change the results of a run
COMPONENT_KEYS = ("P_kW", "P_max_kW", "T_max_Nm", "T_brake_max_Nm", "P_brake_max_kW", "P_boost_kW", "T_boost_Nm", "ratio",
                  "efficiency", "D_wheel_mm", "F_max_kN", "I_max_A", "R_ohm", "n_packs", "soc0_pct",
                  # traction battery: what changes its temperatures (REQ-PERF-098)
                  "share_pct", "T0_C", "T_amb_C", "R_cable_mohm", "P_cool_kW", "T_set_C", "G_amb_W_per_K_cell")


def parameters(project: dict) -> list[dict]:
    """Parameters that can be swept in this project: [{id, label, unit, base}]."""
    from ..core.library import ARCHITECTURE
    out = [{"id": "mass_pct", "label": "Masses of the vehicle (% of the current ones)", "unit": "%", "base": 100.0},
           {"id": "davis_pct", "label": "Running resistance (% of the current one)", "unit": "%", "base": 100.0}]
    cases = (project.get("performance") or {}).get("cases") or []
    for k, lab in CASE_PARAMS.items():
        vals = [c.get(k) for c in cases if isinstance(c.get(k), (int, float)) and not isinstance(c.get(k), bool)]
        out.append({"id": f"case:{k}", "label": f"Cases: {lab}", "unit": "", "base": float(vals[0]) if vals else None})
    out += _mode_params(project)
    nodes = (project.get("architecture") or {}).get("nodes") or []
    for t in ARCHITECTURE:
        mine = [n for n in nodes if n.get("type") == t["type"]]
        if not mine:
            continue
        for p in t.get("params") or []:
            if p.get("kind") not in (None, "number") or p["key"] not in COMPONENT_KEYS:
                continue
            v = (mine[0].get("params") or {}).get(p["key"], p.get("default"))
            if not isinstance(v, (int, float)) or isinstance(v, bool):
                continue
            out.append({"id": f"component:{t['type']}:{p['key']}", "unit": p.get("unit") or "", "base": float(v),
                        "label": f"{t.get('label') or t['type']} ({len(mine)}): {p['label']}"})
    return out


def _motor_speed_limit(project: dict) -> float | None:
    """The speed limit of the traction motors (km/h), the lowest of them; None when it cannot be worked out."""
    try:
        from ..vehicle.model import drives
        from ..vehicle.powertrain import Graph
        ds = drives(Graph.from_architecture(project.get("architecture")))
        return round(min(d.v_max for d in ds) * 3.6, 1) if ds else None
    except (ValueError, KeyError, TypeError, AttributeError, ImportError):
        return None


def _mode_params(project: dict) -> list[dict]:
    """The maximum speed of each mode (REQ-PERF-083): the limit of that mode; without one, from the motors' limit."""
    from ..vehicle.model import default_mode
    modes = (project.get("vehicle") or {}).get("modes") or [default_mode()]
    v_mot = None
    out = []
    for m in modes:
        v = m.get("v_max_kmh")
        if not isinstance(v, (int, float)) or isinstance(v, bool) or v <= 0:
            v_mot = v_mot if v_mot is not None else _motor_speed_limit(project)
            v = v_mot
        out.append({"id": f"mode:{m.get('id')}:v_max_kmh", "unit": "km/h", "base": float(v) if v else None,
                    "label": f"Modes: maximum speed of {m.get('name') or m.get('id')} (km/h)"})
    return out


def apply(project: dict, param: str, value: float) -> dict:
    """A copy of the project with the parameter set to ``value``."""
    p = copy.deepcopy(project)
    veh = p.setdefault("vehicle", {})
    if param == "mass_pct":
        k = float(value) / 100.0
        for ax in (veh.get("axles") or {}).values():
            ax["mass_t"] = {lc: (float(m) * k if isinstance(m, (int, float)) else m) for lc, m in (ax.get("mass_t") or {}).items()}
            if isinstance(ax.get("rotating_mass_t"), (int, float)):
                ax["rotating_mass_t"] = float(ax["rotating_mass_t"]) * k
    elif param == "davis_pct":
        from ..vehicle.resistance import scale                      # REQ-VEH-098: the formula in use
        scale(veh, float(value) / 100.0)
    elif param.startswith("case:"):
        key = param[5:]
        if key not in CASE_PARAMS:
            raise ValueError(f"Unknown case field «{key}»")
        val = int(round(value)) if key == "vehicles" else float(value)
        for c in (p.get("performance") or {}).get("cases") or []:
            c[key] = val
    elif param.startswith("mode:"):                              # REQ-PERF-083
        _, mid, key = param.split(":", 2)
        if key != "v_max_kmh":
            raise ValueError(f"Unknown mode field «{key}»")
        from ..vehicle.model import default_mode
        if not veh.get("modes"):
            veh["modes"] = [default_mode()]
        mode = next((m for m in veh["modes"] if m.get("id") == mid), None)
        if mode is None:
            raise ValueError(f"The vehicle has no mode «{mid}»")
        if not float(value) > 0:
            raise ValueError("The maximum speed must be above 0 km/h")
        mode["v_max_kmh"] = float(value)
    elif param.startswith("component:"):
        _, typ, key = param.split(":", 2)
        nodes = [n for n in (p.get("architecture") or {}).get("nodes") or [] if n.get("type") == typ]
        if not nodes:
            raise ValueError(f"The architecture has no component of type «{typ}»")
        for n in nodes:
            n.setdefault("params", {})[key] = float(value)
    else:
        raise ValueError(f"Unknown parameter «{param}»")
    return p


def values(start: float, stop: float, n: int) -> list[float]:
    n = int(n)
    if not 2 <= n <= MAX_VALUES:
        raise ValueError(f"Choose between 2 and {MAX_VALUES} values")
    if start == stop:
        raise ValueError("The first and the last value are the same")
    return [float(round(x, 9)) for x in np.linspace(float(start), float(stop), n)]


def _thermal_possible(project: dict) -> bool:
    try:
        from ..thermal.run import motors
        return any(m.get("has_data") for m in motors(project))
    except (ValueError, KeyError, TypeError):
        return False


def _battery_possible(project: dict) -> bool:
    from ..battery.run import nodes
    try:
        return any((n.get("params") or {}).get("model") for n in nodes(project))
    except (ValueError, KeyError, TypeError):
        return False


def run(project: dict, param: str, start: float, stop: float, n: int, ids: list | None = None,
        thermal: bool | None = None, battery: bool | None = None) -> dict:
    """Every chosen case at every value: {values, cases: [{id, name, metrics: {key: [..]}, errors: [..]}], thermal}."""
    from ..core import progress
    vals = values(start, stop, n)
    from .batch import active_cases
    cases = [c for c in active_cases(project) if not ids or c.get("id") in ids]       # REQ-PERF-082
    if not cases:
        raise ValueError("There are no simulation cases to sweep")
    if thermal is None:
        thermal = _thermal_possible(project)
    battery = _battery_possible(project) if battery is None else bool(battery) and _battery_possible(project)
    out = {c.get("id"): {"id": c.get("id"), "name": c.get("name") or "", "metrics": {k: [] for k in METRICS},
                         "errors": [None] * len(vals)} for c in cases}
    sel = [c.get("id") for c in cases]
    for i, v in enumerate(vals):
        if progress.cancelled():
            break
        progress.step(i, len(vals), f"Value {i + 1} of {len(vals)}: {v:g}")
        q = apply(project, param, v)
        res = run_cases(q, sel)
        temps = {}
        if thermal:
            try:
                from ..thermal.run import run_results, summary
                okr = [r for r in res if "error" not in r]
                runs, _ = run_results(q, okr)
                for r, t in zip(okr, runs):
                    sm = summary(t)
                    temps[r["case"]["id"]] = {k: sm.get(k) for k in THERMAL}
            except (ValueError, KeyError, TypeError):
                temps = {}
        if battery:                                                 # REQ-PERF-098: the hottest battery of each case
            try:
                from ..thermal.battery import run_results as bat_results
                bruns, _ = bat_results(q, [r for r in res if "error" not in r])
                for b in bruns:
                    t = temps.setdefault(b["id"], {})
                    for k, x in (("cell_max_C", b["max"]["cell"]), ("coolant_max_C", b["max"]["coolant"])):
                        if x is not None and (t.get(k) is None or x > t[k]):
                            t[k] = x
            except (ValueError, KeyError, TypeError):
                pass
        for r in res:
            row = out[r["case"]["id"]]
            if "error" in r:
                row["errors"][i] = r["error"]
                for k in METRICS:
                    row["metrics"][k].append(None)
                continue
            s = r["summary"]
            for k in METRICS:
                x = (temps.get(r["case"]["id"]) or {}).get(k) if k in THERMAL + BATTERY else s.get(k)
                row["metrics"][k].append(round(float(x), 4) if isinstance(x, (int, float)) and x == x else None)
    done = min(len(next(iter(out.values()))["metrics"]["time_running_s"]), len(vals))
    shown = {k for k in BATTERY if any(any(v is not None for v in c["metrics"][k]) for c in out.values())}
    return {"values": vals[:done], "cases": list(out.values()), "thermal": bool(thermal), "battery": bool(battery),
            "metrics": {k: {"label": a, "unit": u} for k, (a, u) in METRICS.items()
                        if (k not in THERMAL or thermal) and (k not in BATTERY or k in shown)}, "cancelled": done < len(vals)}


def figure(sweep: dict, label: str, base: float | None = None):
    """Results against the parameter: one panel per result, one line per case."""
    import matplotlib.pyplot as plt
    from . import plots
    keys = [k for k in METRICS if k in sweep["metrics"] and any(any(v is not None for v in c["metrics"][k]) for c in sweep["cases"])]
    cols = 2
    rows = max(1, (len(keys) + 1) // 2)
    fig, axs = plt.subplots(rows, cols, figsize=(10, 3.1 * rows), squeeze=False)
    x = sweep["values"]
    for j, k in enumerate(keys):
        ax = axs[j // cols][j % cols]
        for i, c in enumerate(sweep["cases"]):
            y = [np.nan if v is None else (v / 60 if k == "time_running_s" else v) for v in c["metrics"][k][:len(x)]]
            ax.plot(x, y, marker="o", ms=3.5, lw=1.5, color=plots.C[i % len(plots.C)], label=c["id"])
        if base is not None:
            ax.axvline(base, color="#8A929E", lw=0.9, ls="--", label="Current value")
        ax.ticklabel_format(axis="y", useOffset=False, style="plain")
        lo, hi = ax.get_ylim()
        span = max(abs(lo), abs(hi)) * 0.02 or 1.0
        if hi - lo < span:  # a result that hardly changes is drawn flat, not as noise
            mid = (hi + lo) / 2
            ax.set_ylim(mid - span / 2, mid + span / 2)
        lab, unit = METRICS[k]
        ax.set_ylabel(f"{lab} ({'min' if k == 'time_running_s' else unit})")
        ax.set_xlabel(label)
    for j in range(len(keys), rows * cols):
        axs[j // cols][j % cols].axis("off")
    if keys:
        axs[0][0].legend(fontsize=8, ncol=1)
    fig.tight_layout()
    return fig
