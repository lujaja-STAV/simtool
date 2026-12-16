"""Thermal validation of the traction battery (REQ-THERM-037…043).

The model is exactly the cell thermal node and the cooling of Appendix A of ``docs/requirements/vehicle.md``
(``battery/model.py``); everything that defines the battery (model file, ageing state, size, cables, ESC, cooling) is
read from its component in the power architecture and never chosen here (REQ-THERM-035, REQ-THERM-038).

Load profile (REQ-THERM-039): the battery result of each Performance case (REQ-VEH-044, the same calculation), or an
external Excel time – battery power at its terminals. Repetition (REQ-THERM-040): one time · N cycles · up to a
duration · up to steady state; the state (SOC, cell and coolant temperature, RC voltages) carries over from cycle to
cycle. From the second cycle the battery repeats the power of the first one (an energy strategy is not evaluated
again).

Per-case options in ``project.thermal.cases[<case id>]``: ``ambient_C`` (shared with the motor) and ``bat_T0_C``
(initial cell temperature of the batteries).
"""
from __future__ import annotations

import copy
import io
import math

import numpy as np

from ..battery import run as brun
from ..battery.model import build, describe_cooling
from .run import case_settings, repeat_label, settings

PROFILE_COLUMNS = ("time_s", "power_kW", "ambient_C")
SOC_DRIFT = 0.01                       # 1 % of the capacity per cycle (REQ-THERM-040)
MAX_STEPS = 2_000_000


# ------------------------------------------------------------------ components and limits
def components(project: dict) -> list[dict]:
    """The traction batteries of the architecture, read-only (REQ-THERM-038)."""
    out = []
    for n in brun.nodes(project):
        p = n.get("params") or {}
        model = p.get("model")
        row = {"id": n.get("id"), "name": n.get("name") or n.get("id"), "model": model["name"] if model else None,
               "problems": [], "limits": limits(n)}
        if not model:
            row["problems"].append("No battery model loaded: use «Load .simbat model» in its form")
        else:
            esc, problem = brun.esc_of(project, n)
            if problem:
                row["problems"].append(problem)
            try:
                bat, s = build(model, p, esc)
                row.update({"cooling": describe_cooling(s), "state": s["state"], "soc0_pct": s["soc0"] * 100,
                            "T0_C": s["T0"], "T_amb_C": s["T_amb"], "esc": brun.describe_esc(esc),
                            "size": bat.summary(), "T_validated_C": list(bat.T_val),
                            "thermal": _thermal_data(bat, s)})
            except ValueError as exc:
                row["problems"].append(str(exc).removeprefix("Traction battery: "))
        out.append(row)
    return out


def _thermal_data(bat, s: dict) -> dict:
    """The thermal data of the model shown in Component data (REQ-THERM-044): cell node and cooling."""
    out = {"C_J_per_K": bat.cell.Cth, "G_W_per_K": bat.cell.G, "cells": bat.n_cells}
    c = s.get("cooling_data")
    if s.get("cooling") == "ambient":
        out["G_cool_W_per_K_cell"] = s["G_amb"]
    elif c:
        out["G_cool_W_per_K_cell"] = c["G_W_per_K"]
        out["C_coolant_J_per_K"] = c["C_J_per_K"]
    return out


def limits(node: dict) -> dict:
    """Temperature limits of the battery (REQ-THERM-041): ``cell`` and ``coolant`` (°C) and where the cell limit comes
    from: the form of the component, else the upper bound of the validated range of the model."""
    p = (node or {}).get("params") or {}
    out: dict = {}
    for key, name in (("cell", "T_cell_max_C"), ("coolant", "T_coolant_max_C")):
        v = p.get(name)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
            out[key] = float(v)
    out["cell_origin"] = "battery form" if "cell" in out else None
    if "cell" not in out:
        try:
            out["cell"] = float(p["model"]["cell"]["limits"]["T_validated_C"][1])
            out["cell_origin"] = "model (validated range)"
        except (KeyError, TypeError, IndexError, ValueError):
            out.pop("cell_origin")
    if out.get("cell_origin") is None:
        out.pop("cell_origin", None)
    return out


def over(run: dict, lim: dict) -> list[str]:
    """The quantities of a run above their limit."""
    bad = []
    if "cell" in lim and run["max"]["cell"] > lim["cell"]:
        bad.append("cell")
    if "coolant" in lim and run["max"].get("coolant") is not None and run["max"]["coolant"] > lim["coolant"]:
        bad.append("coolant")
    return bad


def check_text(runs: list[dict]) -> str:
    """«n of N within the limits» (REQ-THERM-041)."""
    ok = [r for r in runs if "error" not in r]
    if not ok or not any(r.get("limits") for r in ok):
        return ""
    bad = [str(r["id"]) for r in ok if r.get("over")]
    return f"{len(ok) - len(bad)} of {len(ok)} battery simulations within the limits" + (f"; above: {', '.join(bad)}" if bad else "")


# ------------------------------------------------------------------ repetition of the load cycle
def _steps(r: dict) -> tuple[np.ndarray, float]:
    t = np.asarray(r["t"], float)
    h = float(t[1] - t[0]) if len(t) > 1 else 2 * float(t[0])
    return t, h


def _step_profile(P: np.ndarray, h: float, k0: int = 0) -> tuple[np.ndarray, np.ndarray]:
    """A step-wise profile whose interpolation at the midpoints of the steps of ``h`` gives exactly ``P``."""
    k = np.arange(len(P)) + k0
    t = np.ravel(np.column_stack([k * h, (k + 1) * h]))
    return t, np.repeat(P, 2)


def _chain(bat, first: dict, P_cycle: np.ndarray, h: float, eff: dict, T_amb, max_cycles: int, tol: float) -> dict:
    """The first cycle (already simulated) followed by the next ones, the state carried over (REQ-THERM-040)."""
    n1 = len(P_cycle)
    period = n1 * h
    rep = eff["repeat"]
    if rep == "duration":
        total = float(eff.get("duration_h") or 1) * 3600.0
        cycles = max(1, math.ceil(total / period - 1e-9))
    elif rep == "steady":
        cycles, total = max(2, max_cycles), None
    else:
        cycles, total = max(1, int(float(eff.get("cycles") or 1))), None
    if cycles * n1 > MAX_STEPS:
        raise ValueError("The load cycle repeated that many times has too many steps: use a shorter duration")
    parts, ends, notes = [first], [first["state_end"]], list(first["notes"])
    starts = [{"soc": float(first["summary"]["soc_start"])}]
    steady = None
    for c in range(2, cycles + 1):
        if rep == "steady":
            a, b = ends[-1], ends[-2] if len(ends) > 1 else None
            if b is not None and abs(a["T"] - b["T"]) < tol and abs(a["Tc"] - b["Tc"]) < tol:
                break
        P = P_cycle
        if total is not None and c * period > total:                     # last cycle cut at the duration
            keep = max(1, int(round((total - (c - 1) * period) / h)))
            P = P_cycle[:keep]
        e = ends[-1]
        t, PP = _step_profile(P, h)
        amb = np.repeat(T_amb.steps[:len(P)], 2) if isinstance(T_amb, _AmbientSteps) else T_amb
        r = bat.simulate(t, PP, soc0=min(max(e["soc"], 0.0), 1.0), T0=e["T"], T_amb=amb, dt=h, T_coolant0=e["Tc"],
                         rc0=(e["v1"], e["v2"]))
        r["t"] = r["t"] + (c - 1) * period + float(first["t"][0]) - h / 2
        starts.append({"soc": e["soc"]})
        parts.append(r)
        ends.append(r["state_end"])
        notes += [x for x in r["notes"] if x not in notes]
    if rep == "steady":
        d = max(abs(ends[-1]["T"] - ends[-2]["T"]), abs(ends[-1]["Tc"] - ends[-2]["Tc"])) if len(ends) > 1 else math.nan
        steady = {"converged": bool(d < tol), "cycles": len(parts), "tol_K": tol, "max_diff_K": d}
    cat = {k: np.concatenate([np.asarray(p[k], float) for p in parts])
           for k in ("t", "T", "T_coolant", "soc", "P_loss", "P", "P_demand", "U", "I")}
    drift = [(ends[i]["soc"] - starts[i]["soc"]) for i in range(len(parts)) if len(parts[i]["t"]) == n1]
    return {"series": cat, "cycles": len(parts), "period_s": period, "ends": ends, "starts": starts, "notes": notes,
            "steady": steady, "drift": drift, "h": h}


def _result(name: str, comp: dict, chained: dict, eff: dict, ambient: float, T0: float, lim: dict, cooling: str,
            liquid: bool) -> dict:
    s = chained["series"]
    h = chained["h"]
    j = int(np.argmax(s["T"]))
    cool_max = float(np.max(s["T_coolant"])) if liquid else None
    notes = list(chained["notes"])
    drift = chained["drift"]
    worst = max(drift, key=abs) if drift else 0.0
    if drift and abs(worst) > SOC_DRIFT:                                 # REQ-THERM-040: never silent
        notes.append(f"SOC not charge-sustaining: {worst * 100:+.1f} %/cycle")
    lab = repeat_label(eff, chained["cycles"])
    st = chained["steady"]
    if st is not None and not st["converged"]:
        lab += f" — NOT converged (Δ {st['max_diff_K']:.2f} K)"
    run = {"id": name, "name": name, "battery": comp["name"], "node": comp["id"], "model": comp.get("model"),
           "ambient_C": float(ambient), "T0_C": float(T0), "cooling": cooling, "repeat_label": lab,
           "initial_label": f"cell at {T0:g} °C, SOC {chained['starts'][0]['soc'] * 100:.0f} %",
           "cycles": chained["cycles"], "period_s": chained["period_s"], "steady": st,
           "time": s["t"] - (s["t"][0] - h / 2), "T": s["T"], "T_coolant": s["T_coolant"] if liquid else None,
           "soc": s["soc"], "P_loss": s["P_loss"], "P": s["P"],
           "max": {"cell": float(s["T"][j]), "cell_t_s": float(s["t"][j] - s["t"][0] + h / 2), "coolant": cool_max,
                   "cell_end": float(chained["ends"][-1]["T"])},
           "P_mean_kW": float(np.mean(s["P_loss"]) / 1e3), "E_loss_kWh": float(np.sum(s["P_loss"]) * h / 3.6e6),
           "soc_min_pct": float(np.min(s["soc"]) * 100), "soc_end_pct": float(chained["ends"][-1]["soc"] * 100),
           "soc_drift_pct": float(worst * 100), "notes": notes, "limits": {k: v for k, v in lim.items() if k in ("cell", "coolant")},
           "cycle_ends": [{"cycle": i + 1, "cell_C": e["T"], "coolant_C": e["Tc"] if liquid else None, "soc_pct": e["soc"] * 100}
                          for i, e in enumerate(chained["ends"])] if chained["cycles"] <= 200 else []}
    run["over"] = over(run, lim)
    return run


# ------------------------------------------------------------------ from the Performance cases
def _project_with(project: dict, node_id: str, T_amb: float | None, T0: float | None) -> dict:
    p = copy.deepcopy(project)
    for n in brun.nodes(p):
        if n.get("id") == node_id:
            n.setdefault("params", {})
            if T_amb is not None:
                n["params"]["T_amb_C"] = T_amb
            if T0 is not None:
                n["params"]["T0_C"] = T0
    return p


def _num(v):
    try:
        return None if v in (None, "") else float(v)
    except (TypeError, ValueError):
        return None


def run_case(project: dict, res: dict, node: dict, st: dict | None = None) -> dict:
    """Thermal run of one traction battery for one Performance result (REQ-THERM-039/040). The first cycle is the
    battery result of the case (REQ-VEH-044) with the ambient and the initial cell temperature of the thermal case."""
    st = st or settings(project)
    cid = res["case"]["id"]
    opts = st["cases"].get(cid) or {}
    eff = case_settings(st, opts)
    p = node.get("params") or {}
    model = p.get("model")
    if not model:
        raise ValueError("No battery model loaded: use «Load .simbat model» in its form")
    esc, problem = brun.esc_of(project, node)
    if problem:
        raise ValueError(problem)
    bat, s = build(model, p, esc)
    amb, T0 = _num(opts.get("ambient_C")), _num(opts.get("bat_T0_C"))
    first = next((b for b in res.get("batteries") or [] if b.get("node") == node.get("id")), None)
    if (amb is not None and amb != s["T_amb"]) or (T0 is not None and T0 != s["T0"]) or first is None:
        case = next((c for c in (project.get("performance") or {}).get("cases") or [] if c.get("id") == cid), {})
        case = {**case, "power_source": res["case"].get("power_source"), "vehicles": res["case"].get("vehicles")}
        bs, _ = brun.of_case(_project_with(project, node.get("id"), amb, T0), res, case)
        first = next((b for b in bs if b.get("node") == node.get("id")), None)
        bat, s = build(model, {**p, **({"T_amb_C": amb} if amb is not None else {}),
                               **({"T0_C": T0} if T0 is not None else {})}, esc)
    if first is None:
        raise ValueError("The battery is not used in this case (power source condition Electric or Diesel)")
    if "error" in first:
        raise ValueError(first["error"])
    t, h = _steps(first)
    P_cycle = np.asarray(first["P_demand"], float)
    if esc and esc.get("type") == "chopper":
        P_cycle = np.clip(P_cycle, -esc["P_W"], esc["P_W"])
    if first.get("strategy") is not None and eff["repeat"] != "cycles" or (first.get("strategy") is not None and
                                                                         int(float(eff.get("cycles") or 1)) > 1):
        first = {**first, "notes": first["notes"] + ["From the second cycle the battery repeats the power of the first "
                                                     "one (the energy strategy is not evaluated again)"]}
    chained = _chain(bat, first, P_cycle, h, eff, s["T_amb"], int(float(st.get("steady_max_cycles") or 60)),
                     float(st.get("steady_tol_K") or 0.1))
    run = _result(cid, {"id": node.get("id"), "name": node.get("name") or node.get("id"), "model": model["name"]},
                  chained, eff, s["T_amb"], s["T0"], limits(node), describe_cooling(s), s["cooling"] == "liquid")
    run.update({"case_name": res["case"].get("name"), "mode": res["case"].get("mode")})
    return run


def run_results(project: dict, results: list[dict]) -> tuple[list[dict], list[str]]:
    """Every traction battery with a model under every Performance result; errors per case and battery."""
    st = settings(project)
    runs, errors = [], []
    for node in brun.nodes(project):
        if not (node.get("params") or {}).get("model"):
            continue
        for r in results:
            if "error" in r:
                continue
            try:
                runs.append(run_case(project, r, node, st))
            except ValueError as exc:
                errors.append(f"{r['case']['id']} · {node.get('name') or node.get('id')}: {exc}")
    return runs, errors


# ------------------------------------------------------------------ external profile
def profile_template(project: dict, theme: dict | None = None) -> bytes:
    """Excel template of an external battery power profile (REQ-THERM-039)."""
    from ..core import xlsx
    book = xlsx.Book("Battery thermal load profile", project, theme, translate=False)  # read back by simtool (REQ-GEN-089)
    rows = [[0, 0, ""], [10, 250, ""], [40, 400, ""], [60, 0, ""], [75, -300, ""], [90, 0, ""], [150, 0, ""]]
    book.table("Profile", list(PROFILE_COLUMNS), rows,
               description="One row per time point: time (s), power of the whole battery at its terminals (kW; + "
                           "discharge, − charge). Optional: ambient temperature (°C); empty cells take the ambient of "
                           "the run. Values are interpolated linearly between rows. Replace the example rows.")
    return book.to_bytes()


def read_profile(raw: bytes, name: str = "profile.xlsx") -> dict:
    from openpyxl import load_workbook
    try:
        wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"«{name}» is not an Excel workbook that can be read ({exc})") from None
    for ws in wb.worksheets:
        rows = list(ws.iter_rows(values_only=True))
        for hd, r in enumerate(rows[:30]):
            head = [str(x or "").strip().lower() for x in r]
            if {"time_s", "power_kw"} <= set(head):
                col = {k: head.index(k.lower()) for k in PROFILE_COLUMNS if k.lower() in head}
                data = []
                for k, row in enumerate(rows[hd + 1:], start=hd + 2):
                    if row is None or all(x in (None, "") for x in row):
                        continue
                    try:
                        vals = [float(row[col[c]]) if c in col and col[c] < len(row) and row[col[c]] not in (None, "")
                                else math.nan for c in PROFILE_COLUMNS]
                    except (TypeError, ValueError):
                        raise ValueError(f"«{name}», sheet {ws.title}, row {k}: not a number") from None
                    if math.isnan(vals[0]) or math.isnan(vals[1]):
                        raise ValueError(f"«{name}», sheet {ws.title}, row {k}: time and power are needed")
                    data.append(vals)
                wb.close()
                if len(data) < 2:
                    raise ValueError(f"«{name}»: the profile needs at least two rows")
                a = np.array(data)
                if np.any(np.diff(a[:, 0]) < 0) or a[-1, 0] <= a[0, 0]:
                    raise ValueError(f"«{name}»: the time must increase")
                return {"t": a[:, 0] - a[0, 0], "P_W": a[:, 1] * 1e3, "T_amb": a[:, 2], "name": name}
    wb.close()
    raise ValueError(f"«{name}»: no sheet with the columns time_s and power_kW")


def run_profile(project: dict, node: dict, prof: dict, opts: dict | None = None) -> dict:
    """Standalone run of one battery from an external profile (REQ-THERM-039): the power is that of the battery at its
    terminals (no ESC, no DC/DC efficiency); the ambient of the file, else ``opts.ambient_C``, else the component's."""
    opts = opts or {}
    st = settings(project)
    eff = case_settings(st, {k: v for k, v in opts.items() if k in ("repeat", "cycles", "duration_h")})
    p = node.get("params") or {}
    model = p.get("model")
    if not model:
        raise ValueError("No battery model loaded: use «Load .simbat model» in its form")
    amb, T0 = _num(opts.get("ambient_C")), _num(opts.get("bat_T0_C"))
    bat, s = build(model, {**p, **({"T_amb_C": amb} if amb is not None else {}), **({"T0_C": T0} if T0 is not None else {})})
    bat.eta = 1.0
    t, P = np.asarray(prof["t"], float), np.asarray(prof["P_W"], float)
    Ta = np.asarray(prof.get("T_amb") if prof.get("T_amb") is not None else np.full(len(t), np.nan), float)
    ok = np.isfinite(Ta)
    T_amb = np.interp(t, t[ok], Ta[ok]) if ok.any() else s["T_amb"]
    h = 0.5
    n = max(int(math.ceil((t[-1] - t[0]) / h - 1e-9)), 1)
    h = (t[-1] - t[0]) / n
    first = bat.simulate(t, P, soc0=s["soc0"], T0=s["T0"], T_amb=T_amb, dt=h)
    P_cycle = np.asarray(first["P_demand"], float)
    amb_cycle = T_amb if np.ndim(T_amb) == 0 else float(np.mean(T_amb))
    if np.ndim(T_amb) > 0:
        tm = np.asarray(first["t"], float)
        amb_steps = np.interp(tm, t, T_amb)
    chained = _chain(bat, first, P_cycle, h, eff, amb_cycle if np.ndim(T_amb) == 0 else _AmbientSteps(amb_steps, h),
                     int(float(st.get("steady_max_cycles") or 60)), float(st.get("steady_tol_K") or 0.1))
    comp = {"id": node.get("id"), "name": node.get("name") or node.get("id"), "model": model["name"]}
    run = _result(prof.get("name") or "profile", comp, chained, eff, amb_cycle, s["T0"], limits(node),
                  describe_cooling(s), s["cooling"] == "liquid")
    run["points"] = int(len(t))
    return run


class _AmbientSteps:
    """Ambient of an external profile repeated with each cycle: given to ``simulate`` as a series over its step times."""

    def __init__(self, steps: np.ndarray, h: float):
        self.steps, self.h = np.asarray(steps, float), h


# ------------------------------------------------------------------ plots and table rows
def series(r: dict, max_points: int = 3000) -> dict:
    """Series for the interactive plots of the application."""
    step = max(1, math.ceil(len(r["time"]) / max_points))
    sl = slice(None, None, step)
    return {"t_min": (np.asarray(r["time"])[sl] / 60).round(3).tolist(),
            "T": np.round(r["T"][sl], 2).tolist(),
            "T_coolant": None if r["T_coolant"] is None else np.round(r["T_coolant"][sl], 2).tolist(),
            "soc": np.round(r["soc"][sl] * 100, 2).tolist(), "P_loss_kW": np.round(r["P_loss"][sl] / 1e3, 3).tolist(),
            "P_kW": np.round(r["P"][sl] / 1e3, 2).tolist()}


def summary(r: dict) -> dict:
    return {k: r.get(k) for k in ("id", "name", "battery", "model", "case_name", "mode", "ambient_C", "T0_C", "cooling",
                                  "repeat_label", "initial_label", "cycles", "P_mean_kW", "E_loss_kWh", "soc_min_pct",
                                  "soc_end_pct", "soc_drift_pct", "notes", "over", "limits")} | {
        "cell_max_C": r["max"]["cell"], "coolant_max_C": r["max"]["coolant"], "cell_end_C": r["max"]["cell_end"],
        "duration_s": float(r["time"][-1]) if len(r["time"]) else 0.0}


def detail(r: dict) -> dict:
    return {"summary": summary(r), "series": series(r), "cycle_ends": r["cycle_ends"][:200]}


TABLE_HEAD = ["Simulation", "Battery", "Repetition", "Ambient (°C)", "Cell max (°C)", "Coolant max (°C)",
              "Cell at the end (°C)", "Mean losses (kW)", "SOC min (%)"]


def table_rows(runs: list[dict]) -> tuple[list[list], set]:
    """Rows of the maximum table and its cells above the limit (REQ-THERM-041/042)."""
    rows, red = [], set()
    for i, r in enumerate(runs):
        rows.append([str(r["id"]), r["battery"], r["repeat_label"], round(r["ambient_C"], 1), round(r["max"]["cell"], 1),
                     "—" if r["max"]["coolant"] is None else round(r["max"]["coolant"], 1),
                     round(r["max"]["cell_end"], 1), round(r["P_mean_kW"], 2), round(r["soc_min_pct"], 1)])
        if "cell" in r["over"]:
            red.add((i, 4))
        if "coolant" in r["over"]:
            red.add((i, 5))
    return rows, red


def fig_run(r: dict):
    """Cell and coolant temperature with the limits, and the SOC (REQ-THERM-042)."""
    from ..core import figstyle
    from .report import _plt
    plt = _plt()
    fig, (ax, ax2) = plt.subplots(2, 1, figsize=(8.6, 5.0), sharex=True, gridspec_kw={"height_ratios": [3, 2]})
    ser = figstyle.series()
    t = np.asarray(r["time"]) / 60
    ax.plot(t, r["T"], color=ser[0], lw=1.4, label="Cell")
    if r["T_coolant"] is not None:
        ax.plot(t, r["T_coolant"], color=ser[1], lw=1.2, label="Coolant")
    lim = r.get("limits") or {}
    if "cell" in lim:
        ax.axhline(lim["cell"], color=ser[0], ls="--", lw=1.0, label="Cell limit")
    if "coolant" in lim and r["T_coolant"] is not None:
        ax.axhline(lim["coolant"], color=ser[1], ls="--", lw=1.0, label="Coolant limit")
    ax.set_ylabel("Temperature (°C)")
    ax.grid(alpha=0.3)
    ax.legend(fontsize=7.5)
    ax2.plot(t, np.asarray(r["soc"]) * 100, color=ser[2 % len(ser)], lw=1.2, label="SOC (%)")
    ax2.set_ylabel("SOC (%)")
    axl = ax2.twinx()
    axl.plot(t, np.asarray(r["P_loss"]) / 1e3, color=ser[3 % len(ser)], lw=0.9, alpha=0.8, label="Losses (kW)")
    axl.set_ylabel("Losses (kW)")
    ax2.set_xlabel("Time (min)")
    ax2.grid(alpha=0.3)
    h1, l1 = ax2.get_legend_handles_labels()
    h2, l2 = axl.get_legend_handles_labels()
    ax2.legend(h1 + h2, l1 + l2, fontsize=7.5)
    fig.tight_layout()
    return fig


def pdf_section(rep, runs: list[dict], errors: list[str] | None = None) -> None:
    """Section «Thermal validation of the traction battery» of the Performance report (REQ-THERM-042)."""
    rep.section("Thermal validation of the traction battery")
    if not runs:
        rep.text("No thermal simulation of the traction battery" + (": " + "; ".join(errors) if errors else "."))
        return
    rep.text(["Cell thermal node and cooling of the battery model (Appendix A of the vehicle requirements), with the "
              "battery power of each simulation (the same calculation as the battery results of the cases). The load "
              "cycle is repeated as set per case; SOC, cell and coolant temperature carry over from cycle to cycle.",
              "Cooling: " + "; ".join(sorted({f"{r['battery']}: {r['cooling']}" for r in runs})) + "."])
    rows, red = table_rows(runs)
    lims = {r["battery"]: r["limits"] for r in runs if r.get("limits")}
    if lims:
        for b, lim in lims.items():
            rows.insert(0, [f"Limit {b}", "", "", "", lim.get("cell", "—"), lim.get("coolant", "—"), "", "", ""])
        red = {(i + len(lims), j) for i, j in red}
    rep.table(TABLE_HEAD, rows, "Maximum temperatures of the traction battery per simulation"
              + (" (values above the limit in red)" if red else ""), red_cells=red)
    txt = check_text(runs)
    if txt:
        rep.text(txt + ".")
    if errors:
        rep.text(["Battery thermal simulations not run: " + "; ".join(errors)])
    for r in runs:
        rep.subsection(f"Battery temperatures {r['id']}", new_page=True)   # REQ-THERM-053
        rep.text([f"{r['battery']} ({r.get('model') or '—'}). Ambient {r['ambient_C']:.1f} °C; repetition: "
                  f"{r['repeat_label']}; initial state: {r['initial_label']}; mean losses {r['P_mean_kW']:.2f} kW; "
                  f"SOC min {r['soc_min_pct']:.1f} %." + (" Notes: " + "; ".join(r["notes"]) + "." if r["notes"] else "")])
        rep.figure(fig_run(r), f"{r['id']}: cell and coolant temperature, SOC and losses of {r['battery']}")


def excel_sheets(book, runs: list[dict]) -> None:
    """Sheets of the battery in the thermal Excel (REQ-THERM-042)."""
    rows, _ = table_rows(runs)
    book.table("Battery maxima", TABLE_HEAD + ["Notes"], [row + ["; ".join(r["notes"])] for row, r in zip(rows, runs)],
               kind="summary", description="Maximum temperatures of the traction battery in every simulation.")
    for r in runs:
        step = max(1, len(r["time"]) // 20000)
        out = []
        for i in range(0, len(r["time"]), step):
            out.append([round(float(r["time"][i]), 2), round(float(r["T"][i]), 2),
                        "" if r["T_coolant"] is None else round(float(r["T_coolant"][i]), 2),
                        round(float(r["soc"][i]) * 100, 2), round(float(r["P"][i]) / 1e3, 2),
                        round(float(r["P_loss"][i]) / 1e3, 3)])
        book.table(f"Bat {r['id']}"[:28], ["Time (s)", "Cell (°C)", "Coolant (°C)", "SOC (%)", "Power (kW)", "Losses (kW)"],
                   out, description=f"{r['battery']} along {r['id']}.")
