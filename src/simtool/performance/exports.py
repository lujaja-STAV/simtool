"""Excel exports of the simulation results: the motor cycles (REQ-PERF-047) and every numerical result versus time
(REQ-PERF-049), both on the common Excel template, one sheet per case, traced to a report revision (REQ-PERF-048)."""
from __future__ import annotations

import numpy as np

from ..vehicle.model import KMH


def _sheet_name(cid: str, used: set) -> str:
    base = "".join(ch for ch in str(cid or "case") if ch not in '[]:*?/\\')[:28] or "case"
    name, k = base, 2
    while name.lower() in used or name.lower() == "cover":
        name, k = f"{base[:25]}_{k}", k + 1
    used.add(name.lower())
    return name


def _case_list(ok: list[dict]) -> list[list]:
    return [[r["case"]["id"], r["case"].get("name") or "", r["case"].get("track_name") or "", r["case"].get("load") or "",
             r["case"].get("mode") or ""] for r in ok]


CASE_HEAD = ["Case", "Name", "Route (stations)", "Load", "Mode"]


# ------------------------------------------------------------------ motor cycles (REQ-PERF-047)
def motor_cycles(project: dict, results: list[dict], revision: str | None = None, theme: dict | None = None) -> bytes:
    """One sheet per case with Time [s] · Speed [rpm] · Torque [Nm] of one motor (+ traction, − braking): the load
    cycle of the thermal module (REQ-THERM-010), standstill at the stops included."""
    from ..core import xlsx
    from ..thermal.run import profile_from_run
    ok = [r for r in results if "error" not in r]
    if not ok:
        raise ValueError("No simulation result: run the cases first")
    book = xlsx.Book("Motor cycles", project, theme, revision=revision, translate=False)  # read back by simtool (REQ-GEN-089)
    rows = []
    for r in ok:
        d = r.get("drive") or {}
        rows.append(_case_list([r])[0] + [d.get("motor_id") or "—"])
    book.table("Cases", CASE_HEAD + ["Motor of the cycle"], rows, kind="summary",
               description="Cases of this file: one sheet per case (sheet name = case Id) with the time, speed and "
                           "torque of one motor every 2 s (values interpolated); torque per motor, positive in "
                           "traction and negative in braking."
                           + (f" Revision {revision}." if revision else ""))
    used: set = set()
    for r in ok:
        prof = profile_from_run(r)
        t0 = np.asarray(prof["t"], float) - float(prof["t"][0])
        t = grid(t0[-1], STEP_CYCLES_S)                                  # REQ-PERF-052: every 2 s
        n_, T_ = np.interp(t, t0, np.asarray(prof["n"], float)), np.interp(t, t0, np.asarray(prof["T"], float))
        body = [[round(float(a), 3), round(float(b), 2), round(float(c), 2)] for a, b, c in zip(t, n_, T_)]
        book.table(_sheet_name(r["case"]["id"], used), ["Time [s]", "Speed [rpm]", "Torque [Nm]"], body,
                   description=f"{r['case']['id']} · {r['case'].get('name') or ''} · {r['case'].get('track_name') or ''}"
                               + (f" · Rev. {revision}" if revision else ""))
    return book.to_bytes()


# ------------------------------------------------------------------ every result versus time (REQ-PERF-049)
COLUMNS = [
    ("Time [s]", "Time from the start of the case."),
    ("Distance [m]", "Distance along the route from the start of the case."),
    ("Speed [km/h]", "Speed of the vehicle."),
    ("Speed limit [km/h]", "Speed limit seen by the vehicle at its position."),
    ("Acceleration [m/s²]", "Acceleration of the vehicle."),
    ("Gradient [‰]", "Gradient at the position (+ uphill)."),
    ("Phase", "traction · cruising · coasting · braking · standstill."),
    ("Next stop", "Stop the vehicle is running to."),
    ("Total effort [kN]", "Effort at the wheel needed (+ traction, − braking)."),
    ("Traction effort [kN]", "Traction effort of the motors."),
    ("Electric brake effort [kN]", "Electric brake effort (regenerative + rheostatic)."),
    ("Regenerative effort [kN]", "Part of the electric brake returned to the line."),
    ("Rheostatic effort [kN]", "Part of the electric brake burnt in the brake resistors."),
    ("Friction brake effort [kN]", "Effort of the friction brakes."),
    ("Running resistance [kN]", "Running resistance (formula chosen in the vehicle)."),
    ("Gradient force [kN]", "Force of the gradient and curves (+ against the motion)."),
    ("Motor speed [rpm]", "Speed of the motors."),
    ("Torque per motor [Nm]", "Torque of one motor (+ traction, − braking), the load cycle of the thermal module."),
    ("Number of motors active", "Motors that pull in this mode."),
    ("Power at wheel [kW]", "Power at the wheel (+ traction, − electric braking)."),
    ("Auxiliary power [kW]", "Power of the auxiliaries."),
    ("Line power [kW]", "Power taken from the line (− returned)."),
    ("Line voltage [V]", "Line voltage used in the calculation."),
    ("DC-link voltage [V]", "DC-link voltage: equal to the line voltage in this model (no drop in the input circuit)."),
    ("Line current [A]", "Current from the line (− returned)."),
    ("Rheostatic power [kW]", "Power burnt in the brake resistors."),
    ("Energy from the line [kWh]", "Cumulative energy taken from the line."),
    ("Energy returned [kWh]", "Cumulative energy returned to the line."),
    ("Energy in the resistors [kWh]", "Cumulative energy burnt in the brake resistors."),
    ("Friction brake energy [kWh]", "Cumulative energy of the friction brakes."),
    ("Power from the sources [kW]", "Power asked from the sources of the power source condition at the DC link: line, "
     "batteries and diesel (− returned to them). Equal to the line power when the line is the only source."),
]


def _cum(p_w: np.ndarray, t: np.ndarray) -> np.ndarray:
    dt = np.diff(t)
    dt = np.where(dt > 0, dt, 0.0)
    return np.concatenate([[0.0], np.cumsum((p_w[1:] + p_w[:-1]) / 2 * dt)]) / 3.6e6


STEP_RESULTS_S = 4.0       # REQ-PERF-052: one row every 4 s in the full results
STEP_CYCLES_S = 2.0        # and every 2 s in the motor cycles


def grid(t_end: float, step: float) -> np.ndarray:
    """0, step, 2·step … and the end time (REQ-PERF-052)."""
    g = np.arange(0.0, max(float(t_end), 0.0), step)
    return np.append(g, float(t_end)) if (not len(g) or g[-1] < t_end - 1e-9) else g


def _at(t: np.ndarray, y, tg: np.ndarray) -> np.ndarray:
    """Linear interpolation at the times of the grid (non-finite values stay non-finite)."""
    y = np.asarray(y, float)
    if not np.all(np.isfinite(y)):
        return np.full_like(tg, np.nan)
    return np.interp(tg, t, y)


def result_rows(r: dict, step: float | None = STEP_RESULTS_S) -> list[list]:
    """Rows of the full results: one every ``step`` seconds (REQ-PERF-052; None = every calculation point)."""
    from ..thermal.run import profile_from_run
    t = np.asarray(r["t"], float)
    order = np.argsort(t, kind="stable")
    g = lambda k: np.asarray(r[k], float)[order]                  # noqa: E731
    t = t[order]
    x = g("x") - float(np.min(r["x"]))
    v = g("v_kmh")
    a = np.zeros_like(v)
    dt = np.diff(t)
    okd = dt > 1e-6
    a[1:][okd] = np.diff(v)[okd] / 3.6 / dt[okd]
    Ft, Fe, Ff = g("F_trac"), g("F_el"), g("F_fric")
    F_need = Ft - Fe - Ff
    try:
        prof = profile_from_run(r)
        n_m, T_m = np.asarray(prof["n"], float), np.asarray(prof["T"], float)
    except (ValueError, KeyError):
        n_m = T_m = np.full_like(t, np.nan)
    n_act = (r.get("drive") or {}).get("n_traction") or 0
    P_line = g("P_line")
    P_rheo = g("P_rheo")
    F_fric_P = Ff * v / KMH
    E_in, E_out = _cum(np.clip(P_line, 0, None), t), _cum(np.clip(-P_line, 0, None), t)
    E_rh, E_fr = _cum(P_rheo, t), _cum(F_fric_P, t)
    secs = r.get("sections") or []
    # next stop: the first section whose arrival is not before the time (vectorised)
    arr = np.array([sx["arrival_s"] for sx in secs]) if secs else np.array([np.inf])
    names = [sx["to"] for sx in secs] or [""]
    k = np.minimum(np.searchsorted(arr + 1e-6, t, side="left"), len(names) - 1)
    nxt = [names[i] for i in k]
    phase = np.where(v < 0.05, "standstill", np.where(Fe + Ff > 1.0, "braking",
                     np.where(Ft > 1.0, np.where(a > 0.01, "traction", "cruising"), "coasting"))).tolist()
    if len(n_m) != len(t):
        n_m = T_m = np.full_like(t, np.nan)
    A = {key: g(key) for key in ("vlim", "grad", "F_regen", "F_rheo", "F_res", "F_grad", "P_wheel", "P_aux", "U_dc", "I_line")}
    A["P_sources"] = np.asarray(r.get("P_sources", P_line), float)                    # REQ-PERF-065
    if step:                                          # fixed time step: interpolate, labels of the point at or before
        tg = grid(t[-1] - t[0], step) + t[0]
        idx = np.clip(np.searchsorted(t, tg + 1e-9, side="right") - 1, 0, len(t) - 1)
        phase, nxt = [phase[i] for i in idx], [nxt[i] for i in idx]
        x, v, a, Ft, Fe, Ff, F_need, n_m, T_m, P_line, P_rheo, E_in, E_out, E_rh, E_fr = (
            _at(t, y, tg) for y in (x, v, a, Ft, Fe, Ff, F_need, n_m, T_m, P_line, P_rheo, E_in, E_out, E_rh, E_fr))
        A = {key: _at(t, y, tg) for key, y in A.items()}
        t = tg - tg[0]

    def col(x, d):                                    # rounded in bulk, as plain Python numbers
        return np.round(np.asarray(x, float), d).tolist()

    def col_opt(x, d):
        x = np.asarray(x, float)
        return [None if not np.isfinite(q) else q for q in np.round(x, d).tolist()]
    cols = [col(t, 3), col(x, 2), col(v, 3), col(A["vlim"] * KMH, 1), col(a, 4), col(A["grad"], 2), phase, nxt,
            col(F_need / 1e3, 3), col(Ft / 1e3, 3), col(Fe / 1e3, 3), col(A["F_regen"] / 1e3, 3),
            col(A["F_rheo"] / 1e3, 3), col(Ff / 1e3, 3), col(A["F_res"] / 1e3, 3), col(A["F_grad"] / 1e3, 3),
            col_opt(n_m, 1), col_opt(T_m, 1), [n_act] * len(t), col(A["P_wheel"] / 1e3, 2), col(A["P_aux"] / 1e3, 2),
            col(P_line / 1e3, 2), col(A["U_dc"], 1), col(A["U_dc"], 1), col(A["I_line"], 1), col(P_rheo / 1e3, 2),
            col(E_in, 4), col(E_out, 4), col(E_rh, 4), col(E_fr, 4), col(A["P_sources"] / 1e3, 2)]
    return [list(row) for row in zip(*cols)]


def results_excel(project: dict, results: list[dict], revision: str | None = None, theme: dict | None = None) -> bytes:
    """Every numerical result of every case versus time (REQ-PERF-049): a cover with the cases and the legend of the
    columns, then one sheet per case (sheet name = case Id). The thermal results are not in this file."""
    from ..core import xlsx
    from .run import CASE_FIELDS, case_settings
    ok = [r for r in results if "error" not in r]
    if not ok:
        raise ValueError("No simulation result: run the cases first")
    book = xlsx.Book("Simulation results", project, theme, revision=revision)
    cases = {c.get("id"): case_settings(c) for c in (project.get("performance") or {}).get("cases") or []}
    rows = []
    for r in ok:
        c = cases.get(r["case"]["id"], {})
        opts = "; ".join(f"{CASE_FIELDS[k]}: {c[k]}" for k in ("power_source", "energy_strategy", "driving", "scheduled_strategy",
                                                                 *(("coast_to_kmh",) if c.get("driving") == "all_out_coast" else ()),
                                                                 "braking", "stop_traffic_lights", "stop_crossings")
                         if k in c and c[k] not in ("", None))
        if c.get("towed_static_t"):                                                    # REQ-PERF-064
            opts += f"; Towed static mass (t): {c['towed_static_t']:g}; Towed dynamic mass (t): {c['towed_dynamic_t']:g}"
        rows.append(_case_list([r])[0] + [opts])
    book.table("Cases", CASE_HEAD + ["Strategies and options"], rows, kind="summary",
               description="Cases of this file; one sheet per case (sheet name = case Id) with every result of the run "
                           "every 4 s (values interpolated linearly; phase and next stop of the point at or before)." + (f" Revision {revision}." if revision else ""))
    book.table("Legend", ["Column", "Meaning"], [list(c) for c in COLUMNS], kind="summary",
               description="Columns of the case sheets, with their units.")
    used: set = {"cases", "legend"}
    gens = [r for r in ok if r.get("gensets") and "error" not in r["gensets"]]
    if gens:                                                                           # REQ-VEH-058, REQ-PERF-065
        book.table("Diesel", ["Case", "How they run", "Fuel (L, one vehicle)", "Fuel (L, train)", "Energy at the DC link (kWh)",
                              "Specific fuel (L/kWh)", "Highest notch", "Max power (kW)", "Not supplied (kWh)"],
                   [[r["case"]["id"], r["gensets"]["how"], round(r["gensets"]["summary"]["fuel_L"], 3),
                     round(r["gensets"]["summary"]["fuel_train_L"], 3), round(r["gensets"]["summary"]["E_dc_kWh"], 3),
                     r["gensets"]["summary"]["L_per_kWh"] and round(r["gensets"]["summary"]["L_per_kWh"], 4),
                     r["gensets"]["summary"]["notch_max"], round(r["gensets"]["summary"]["P_max_kW"], 1),
                     round(r["gensets"]["summary"]["E_not_supplied_kWh"], 3)] for r in gens],
                   kind="summary", description="Diesel gensets of every case that runs them: fuel and energy.")
        used.add("diesel")
    from . import energy                                                               # REQ-PERF-080/081
    bal_head = ["Case"] + [lab + " (kWh)" for _, lab, _ in energy.ROWS] + ["Residual (kWh)", "kWh/km", "Wh/(t·km)"]
    book.table("Energy balance", bal_head,
               [[r["case"]["id"]] + [round(float((r["summary"].get("energy_balance") or {}).get(k) or 0), 3) for k, _, _ in energy.ROWS]
                + [round(float((r["summary"].get("energy_balance") or {}).get("residual") or 0), 3),
                   *[None if v is None else round(v, 3) for v in (energy.per_case(r["summary"])["kWh_per_km"],
                                                                 energy.per_case(r["summary"])["Wh_per_tkm"])]]
                for r in ok], kind="summary",
               description="Energy balance of every case: what the sources give and where it goes (losses of the traction "
                           "chain from the efficiencies of the components). The residual should be close to 0.")
    used.add("energy balance")
    sp = (project.get("performance") or {}).get("service_profile") or {}
    if sp.get("weights"):
        pr = energy.profile(results, sp)
        book.table("Service profile", ["Quantity", "Value"], profile_rows(pr, sp), kind="summary",
                   description="Energy of the service profile defined in Performance → Results (weights of the cases, "
                               "stabling and yearly kilometres entered by the user).")
        used.add("service profile")
    for r in ok:
        book.table(_sheet_name(r["case"]["id"], used), [c[0] for c in COLUMNS], result_rows(r),
                   description=f"{r['case']['id']} · {r['case'].get('name') or ''} · {r['case'].get('track_name') or ''}"
                               + (f" · Rev. {revision}" if revision else ""))
    return book.to_bytes()


def profile_rows(pr: dict, cfg: dict) -> list[list]:
    """Rows of the service profile (REQ-PERF-081) for the Excel and the PDF."""
    def f(v, nd=2, unit=""):
        return "—" if v is None else f"{v:.{nd}f}{unit}"
    rows = [[f"Case {c['id']} (weight {c['weight']:g})", f"{f(c['kWh_per_km'], 2, ' kWh/km')} · {f(c['Wh_per_tkm'], 1, ' Wh/(t·km)')}"]
            for c in pr["cases"] if c.get("weight")]
    rows.append(["Weighted energy per km", f(pr.get("kWh_per_km"), 3, " kWh/km")])
    rows.append(["Weighted energy per tonne-km", f(pr.get("Wh_per_tkm"), 1, " Wh/(t·km)")])
    if "stabling_kWh_day" in pr:
        rows.append(["Stabling", f"{cfg.get('stabling_h')} h/day × {cfg.get('stabling_kW')} kW = {pr['stabling_kWh_day']:.1f} kWh/day"])
    if "running_MWh_year" in pr:
        rows.append([f"Yearly energy ({float(cfg['yearly_km']):,.0f} km)",
                     f"{pr['running_MWh_year']:.1f} MWh running + {pr.get('stabling_MWh_year', 0):.1f} MWh stabling = "
                     f"{pr['total_MWh_year']:.1f} MWh"])
    return rows
