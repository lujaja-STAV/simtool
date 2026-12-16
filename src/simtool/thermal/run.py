"""Thermal simulation of the traction motor along a load profile (REQ-THERM-010, 011, 015, 019, 020).

Load profile: time, motor speed (rpm) and torque per motor (N·m, + traction, − braking), optionally the ambient
temperature. It comes from a Performance run (REQ-THERM-010: the efforts of the run shared out over the motors that
pull or brake in that mode) or from an Excel file of another program (REQ-THERM-019). The model is that of Appendix A
of ``docs/requirements/thermal.md``: losses on a 0.25 s grid, averaged over the integration step (A.2), implicit
Euler with copper losses at the temperature of their node at the start of the step.

Project section ``thermal``::

    ambient_C: 25                     # default ambient (inlet air) temperature
    initial: ambient | given | nodes  # cold start; the given Ts, Ty, Tr (A.4); or the nodes with mass given
    initial_C: {winding: 80, yoke: 60, rotor: 90}
    initial_nodes: {WS: .., WE: .., …}   # the nodes with mass of the network of the motor (A.1 or A.7)
    step_s: 2.0                       # integration step dt (A.2)
    motor: ""                         # traction motor component modelled (default: the first one)
    cases: {<case id>: {ambient_C, initial, ...}}   # per simulation (REQ-THERM-011)

The pulse pattern and the braking voltage are data of the motor, in its component (``params.pulse_pattern``,
``params.u_brake_V``; REQ-THERM-047, REQ-VEH-076), never settings of Thermal.
"""
from __future__ import annotations

import io
import math

import numpy as np

from . import defaults as dflt
from .losses import Motor, check
from . import topology as topo_mod
from .network import Network, build

RPM = 2 * math.pi / 60
H_FINE = 0.25                         # s: grid of the losses (A.2)
DEFAULT_SETTINGS = {"ambient_C": 25.0, "initial": "ambient",
                    "initial_C": {"winding": 80.0, "yoke": 60.0, "rotor": 90.0},
                    "initial_nodes": {}, "repeat": "cycles", "cycles": 1, "duration_h": 2.0, "step_s": 2.0,
                    "motor": "", "cases": {},
                    "steady_tol_K": 0.1, "steady_max_cycles": 60}
RESULTS = {"winding": "Winding (average)", "rotor_avg": "Rotor (bars and rings)", "yoke_avg": "Stator yoke",
           "outlet_air": "Outlet air"}
MAX_STEPS = 400_000
MAX_FINE = 3_000_000
CHUNK = 20_000


REPEAT_KEYS = ("repeat", "cycles", "duration_h")


def settings(project: dict) -> dict:
    t = project.get("thermal") or {}
    s = {**DEFAULT_SETTINGS, **{k: v for k, v in t.items() if v not in (None, "") and k not in REPEAT_KEYS}}
    # REQ-THERM-049: the repetition of the load cycle is set only per case (Performance → Simulation cases); one time
    # when the case does not say
    s["initial_C"] = {**DEFAULT_SETTINGS["initial_C"], **(t.get("initial_C") or {})}
    s["initial_nodes"] = dict(t.get("initial_nodes") or {})
    s["cases"] = case_options(project)
    return s


def case_repeat(case: dict, old: dict | None = None) -> dict:
    """Thermal repetition of a simulation case (REQ-PERF-057): «thermal_repeat» of the case (with its cycles or
    duration), else the per-case value of older projects; {} = the setting of Thermal."""
    rep = str(case.get("thermal_repeat") or "")
    if rep:
        out = {"repeat": rep}
        if rep == "cycles" and case.get("thermal_cycles") not in (None, ""):
            out["cycles"] = case["thermal_cycles"]
        if rep == "duration" and case.get("thermal_duration_h") not in (None, ""):
            out["duration_h"] = case["thermal_duration_h"]
        return out
    return {k: v for k, v in (old or {}).items() if k in REPEAT_KEYS and v not in (None, "")}


def case_options(project: dict) -> dict:
    """Per-case thermal options: ambient, braking voltage, pulse pattern and initial state (Thermal → Simulations)
    and the repetition set in the simulation case (REQ-PERF-057)."""
    t = project.get("thermal") or {}
    perf = project.get("performance") or {}
    olds = t.get("cases") or {}
    out = {cid: {k: v for k, v in o.items() if k not in REPEAT_KEYS} for cid, o in olds.items()}
    for c in perf.get("cases") or []:
        rr = case_repeat(c, olds.get(c.get("id")))
        if rr:
            out[c.get("id")] = {**out.get(c.get("id"), {}), **rr}
    return {k: v for k, v in out.items() if v}


def loss_data(node: dict) -> tuple[dict, str]:
    """Loss data of a motor component and where they come from: the component's own, or the defaults (REQ-THERM-018)."""
    d = (node.get("params") or {}).get("loss_data") or {}
    if d.get("motor"):
        return d, d.get("source") or "motor component"
    return dflt.motor_data(), "defaults"


def motors(project: dict) -> list[dict]:
    """Traction motor components of the architecture, with their loss data state."""
    out = []
    for n in (project.get("architecture") or {}).get("nodes") or []:
        if n.get("type") != "traction_motor":
            continue
        data, src = loss_data(n)
        p = n.get("params") or {}
        out.append({"id": n["id"], "name": n.get("name") or n["id"], "has_data": not check(data),
                    "pulse_pattern": p.get("pulse_pattern") or "", "u_brake_V": p.get("u_brake_V") or None,
                    "patterns": list((data.get("harmonic") or {}).keys()), "source": src,
                    "own_data": bool((n.get("params") or {}).get("loss_data", {}).get("motor"))})
    return out


def operation(node: dict, motor: Motor | None = None) -> tuple[str | None, float | None]:
    """Pulse pattern and braking voltage of a motor component (REQ-THERM-047, REQ-VEH-076): those of its form; empty
    pattern = the first of its model, empty braking voltage = U_TRAC of the model (``None``)."""
    p = node.get("params") or {}
    if motor is None:
        motor = model_of(node)[0]
    pattern = str(p.get("pulse_pattern") or "") or (motor.patterns[0] if motor.patterns else None)
    if pattern and motor.patterns and pattern not in motor.patterns:
        raise ValueError(f"Pulse pattern «{pattern}» of {node.get('name') or node.get('id')} is not in its model "
                         f"({', '.join(motor.patterns)}): choose one in the form of the motor")
    ub = p.get("u_brake_V")
    try:
        ub = float(ub) if ub not in (None, "", 0, 0.0) else None
    except (TypeError, ValueError):
        raise ValueError(f"Braking voltage of {node.get('name') or node.get('id')}: «{ub}» is not a number") from None
    return pattern, ub


def motor_node(project: dict, motor_id: str | None = None) -> dict:
    nodes = [n for n in (project.get("architecture") or {}).get("nodes") or [] if n.get("type") == "traction_motor"]
    if not nodes:
        raise ValueError("There is no traction motor in the power architecture")
    if motor_id:
        n = next((x for x in nodes if x["id"] == motor_id), None)
        if n is None:
            raise ValueError(f"Motor component «{motor_id}» not found")
        return n
    return nodes[0]


def model_of(node: dict) -> tuple[Motor, Network, dict]:
    p = node.get("params") or {}
    data, _ = loss_data(node)
    try:
        motor = Motor(data)
    except ValueError as exc:
        raise ValueError(f"{node.get('name')}: {exc}") from None
    par = network_params(node)
    try:
        net = build(par, data.get("topology"))
    except ValueError as exc:
        raise ValueError(f"{node.get('name')}: {exc}") from None
    return motor, net, par


def topology_params(data: dict) -> list[str]:
    """Network parameters named by the network of a model (REQ-THERM-051) that are not those of A.5."""
    t = data.get("topology")
    if not t:
        return []
    problems, top = topo_mod.check(t)
    return [] if problems else [k for k in top["params"] if k not in dflt.NETWORK]


def param_groups(data: dict) -> list | None:
    """Parameters of the network declared in a model (REQ-THERM-051), grouped as the advanced settings show them:
    [[title, [[key, label], …]], …]; None for the base network (the client knows its groups)."""
    t = data.get("topology")
    if not t:
        return None
    problems, top = topo_mod.check(t)
    if problems:
        return None
    lab = top["labels"]
    caps = [[f"C_{k}", lab[k]] for k in top["nodes"]]
    cond = [[k, f"{lab[a]} ↔ {lab[b]}"] for a, b, k in top["conduction"]]
    conv = [[k + s, f"{lab[a]} ↔ {lab[b]}: G{s}"] for a, b, k in top["convection"] for s in "01"]
    used = {k for g in (caps, cond, conv) for k, _ in g}
    shares = [[k, "Share or weight of the model"] for k in top["params"] if k not in used]
    return [["Thermal capacities (J/K)", caps], ["Conduction (W/K)", cond],
            ["Convection G0 + G1·u (W/K), u = (|n|/n_max)^U_EXP", conv],
            ["Ventilation and speed", [["n_max", "n_max (rpm): speed normalisation"], ["U_EXP", "Exponent U_EXP of the convection"],
                                       ["W0", "Ventilation W0 (W/K)"], ["W1", "Ventilation W1 (W/K at n_max)"]]],
            ["Split of the losses (p.u.)", shares + [["K_HR", "Harmonic losses: in the rotor (without a rotor-share curve)"],
                                                     ["KSAT", "Overload factor of the harmonic losses"]]]]


def base_network(node: dict) -> tuple[dict, str]:
    """Network parameters before the overrides of the advanced menu: those of the motor thermal model given to the
    component (REQ-THERM-024), else the defaults (REQ-THERM-018); and where they come from."""
    data = (node.get("params") or {}).get("loss_data") or {}
    if data.get("network"):
        known = set(dflt.NETWORK) | set(topology_params(data))
        return {**dflt.NETWORK, **{k: float(v) for k, v in data["network"].items() if k in known}}, \
            f"motor thermal model «{data.get('model') or data.get('source') or 'of the component'}»"
    d, _, origin = dflt.load()
    return d, origin


def network_params(node: dict) -> dict:
    d, _ = base_network(node)
    for k, v in ((node.get("params") or {}).get("thermal_network") or {}).items():
        if k in d and v not in (None, ""):
            d[k] = float(v)
    return d


# ------------------------------------------------------------------ load profiles
def profile_from_run(res: dict) -> dict:
    """Per-motor load profile from a Performance result (REQ-THERM-010)."""
    d = res.get("drive")
    if not d:
        raise ValueError("The performance result has no motor data")
    t = np.asarray(res["t"], float)
    v = np.asarray(res["v_kmh"], float) / 3.6
    r, i, eg = d["D"] / 2, d["ratio"], d["eta_gear"]
    n = v / r * i / RPM
    Ft = np.asarray(res["F_trac"], float)
    Fe = np.asarray(res["F_el"], float)
    T = Ft * r / (i * eg * max(d["n_traction"], 1)) - (Fe * r * eg / (i * d["n_brake"]) if d["n_brake"] else 0 * Fe)
    order = np.argsort(t, kind="stable")
    return {"t": t[order], "n": n[order], "T": T[order], "T_amb": None,
            "motors": d, "name": f"{res['case']['id']} · {res['case'].get('name') or ''}".strip(" ·")}


PROFILE_COLUMNS = ("time_s", "speed_rpm", "torque_Nm", "ambient_C")


def profile_template(project: dict, theme: dict | None = None) -> bytes:
    """Excel template of an external load profile (REQ-THERM-019)."""
    from ..core import xlsx
    book = xlsx.Book("Thermal load profile", project, theme, translate=False)  # read back by simtool (REQ-GEN-089)
    rows = [[0, 0, 0, ""], [10, 800, 1000, ""], [20, 1600, 900, ""], [40, 2400, 0, ""],
            [60, 2200, -900, ""], [75, 0, 0, ""], [105, 0, 0, ""]]
    book.table("Profile", list(PROFILE_COLUMNS), rows,
               description="One row per time point, per motor: time (s), motor speed (rpm), motor torque (N·m; + "
                           "traction, − braking). Optional: ambient temperature (°C); empty cells take the value of the "
                           "simulation. Values are interpolated linearly between rows. Replace the example rows.")
    return book.to_bytes()


def read_profile(raw: bytes, name: str = "profile.xlsx") -> dict:
    """External load profile from Excel (the template above, or any sheet with those column names)."""
    from openpyxl import load_workbook
    try:
        wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"«{name}» is not an Excel workbook that can be read ({exc})") from None
    for ws in wb.worksheets:
        rows = list(ws.iter_rows(values_only=True))
        for h, r in enumerate(rows[:30]):
            head = [str(x or "").strip().lower() for x in r]
            if {"time_s", "speed_rpm", "torque_nm"} <= set(head):
                col = {k: head.index(k.lower()) for k in PROFILE_COLUMNS if k.lower() in head}
                data = []
                for k, row in enumerate(rows[h + 1:], start=h + 2):
                    if row is None or all(x in (None, "") for x in row):
                        continue
                    try:
                        vals = [float(row[col[c]]) if c in col and row[col[c]] not in (None, "") else math.nan
                                for c in PROFILE_COLUMNS]
                    except (TypeError, ValueError):
                        raise ValueError(f"«{name}», sheet {ws.title}, row {k}: not a number") from None
                    if math.isnan(vals[0]) or math.isnan(vals[1]) or math.isnan(vals[2]):
                        raise ValueError(f"«{name}», sheet {ws.title}, row {k}: time, speed and torque are needed")
                    data.append(vals)
                wb.close()
                if len(data) < 2:
                    raise ValueError(f"«{name}»: the profile needs at least two rows")
                a = np.array(data)
                if np.any(np.diff(a[:, 0]) < 0):
                    raise ValueError(f"«{name}»: the time must not decrease")
                return {"t": a[:, 0], "n": a[:, 1], "T": a[:, 2], "T_amb": a[:, 3],
                        "name": name, "motors": None}
    wb.close()
    raise ValueError(f"«{name}»: no sheet with the columns time_s, speed_rpm and torque_Nm")


# ------------------------------------------------------------------ simulation
def repeat_profile(prof: dict, st: dict) -> tuple[dict, int, float]:
    """The load cycle repeated N times or up to a duration (A.4): period = t_last − t_first + (t_last − t_second-to-last);
    every copy is shifted by the period. Returns (profile, number of cycles, period)."""
    t = np.asarray(prof["t"], float)
    t = t - t[0]
    period = float(t[-1] + (t[-1] - t[-2] if len(t) > 1 else 0.0))
    if period <= 0:
        raise ValueError("The load profile has no duration")
    amb = prof.get("T_amb")
    if st["repeat"] == "duration":
        total = float(st.get("duration_h") or 1) * 3600.0
        cycles = max(1, math.ceil(total / period))
    else:
        cycles = max(1, int(float(st.get("cycles") or 1)))
        total = None
    if cycles * len(t) > 5_000_000:
        raise ValueError("The load cycle repeated that many times has too many points")
    tt = np.concatenate([t + m * period for m in range(cycles)])
    cols = {"n": np.tile(np.asarray(prof["n"], float), cycles), "T": np.tile(np.asarray(prof["T"], float), cycles),
            "T_amb": None if amb is None else np.tile(np.asarray(amb, float), cycles)}
    if total is not None:                                   # points after the duration are dropped (A.4)
        keep = tt <= total
        tt = tt[keep]
        cols = {k: (None if v is None else v[keep]) for k, v in cols.items()}
    return {"t": tt, **cols, "name": prof.get("name")}, cycles, period


def _points(motor: Motor, M, n, u_brake, pattern, ksat) -> dict:
    out: dict = {}
    for i in range(0, len(M), CHUNK):
        r = motor.points(M[i:i + CHUNK], n[i:i + CHUNK], u_brake, pattern, ksat)
        for k, v in r.items():
            out.setdefault(k, []).append(v)
    return {k: np.concatenate(v) for k, v in out.items()}


def case_settings(st: dict, opts: dict | None) -> dict:
    """Settings of one run: the project-wide ones with the choices of the case (REQ-THERM-025, REQ-THERM-027):
    repetition «once» / «cycles» (N) / «duration» (h) and initial state «ambient» / «given» / «nodes»; empty = the
    project-wide setting."""
    o, eff = opts or {}, dict(st)
    rep_ = o.get("repeat") or ""
    if rep_ == "once":
        eff.update(repeat="cycles", cycles=1)
    elif rep_ == "cycles":
        eff.update(repeat="cycles", cycles=o.get("cycles") or st.get("cycles") or 1)
    elif rep_ == "duration":
        eff.update(repeat="duration", duration_h=o.get("duration_h") or st.get("duration_h") or 1)
    elif rep_ == "steady":
        eff.update(repeat="steady")
    ini = o.get("initial") or ""
    if ini in ("ambient", "given", "nodes"):
        eff["initial"] = ini
        if ini == "given":
            eff["initial_C"] = {**st["initial_C"], **{k: float(v) for k, v in (o.get("initial_C") or {}).items()
                                                       if v not in (None, "")}}
        if ini == "nodes":
            eff["initial_nodes"] = {**(st.get("initial_nodes") or {}), **{k: float(v) for k, v in (o.get("initial_nodes") or {}).items()
                                                                           if v not in (None, "")}}
    return eff


def repeat_label(eff: dict, cycles: int | None = None) -> str:
    if eff["repeat"] == "steady":
        return "steady state" + ("" if cycles is None else f" ({cycles} cycles)")
    if eff["repeat"] == "duration":
        return f"up to {float(eff.get('duration_h') or 1):g} h"
    n = int(float(eff.get("cycles") or 1)) if cycles is None else cycles
    return "one time" if n == 1 else f"{n} cycles"


def initial_label(eff: dict) -> str:
    if eff["initial"] == "given":
        c = eff["initial_C"]
        return f"given (winding {float(c['winding']):g} °C, yoke {float(c['yoke']):g} °C, rotor {float(c['rotor']):g} °C)"
    if eff["initial"] == "nodes":
        return "all nodes given"
    return "cold start at the ambient"


LIMIT_KEYS = {"winding": "Winding", "rotor_avg": "Rotor", "yoke_avg": "Stator yoke", "outlet_air": "Outlet air"}


def limits(node: dict) -> dict:
    """Maximum admissible temperatures stored with the motor (REQ-THERM-026, °C); empty = no check."""
    lim = ((node or {}).get("params") or {}).get("temp_limits") or {}
    out = {}
    for k in LIMIT_KEYS:
        try:
            if lim.get(k) not in (None, ""):
                out[k] = float(lim[k])
        except (TypeError, ValueError):
            pass
    return out


def check_limits(runs: list[dict], lim: dict) -> dict:
    """Every maximum against its limit: per run the keys above the limit, and «n of N within the limits»."""
    over = {r["name"]: [k for k, v in lim.items() if r["max"][k]["max_C"] > v] for r in runs}
    bad = [n for n, ks in over.items() if ks]
    return {"limits": lim, "over": over, "n_ok": len(runs) - len(bad), "n": len(runs), "exceeding": bad,
            "text": (f"{len(runs) - len(bad)} of {len(runs)} simulations within the limits"
                     + (f"; above: {', '.join(bad)}" if bad else "")) if lim else ""}


def _cycle_end_nodes(r: dict, prof: dict, c: int) -> np.ndarray:
    """Node temperatures (those with mass) at the last point of cycle c (1-based) of a run of whole cycles."""
    t = np.asarray(prof["t"], float)
    span = float(t[-1] - t[0])
    j = min(int(np.searchsorted(r["time"], (c - 1) * r["period_s"] + span)), len(r["time"]) - 1)
    return r["nodes"][j, :r.get("n_mass", 8)]


def simulate_steady(node: dict, prof: dict, st: dict, case_opts: dict | None = None) -> dict:
    """Load cycle repeated until it repeats itself (REQ-THERM-032): the run stops at the first cycle c ≥ 2 whose end
    temperatures (the nodes with mass) differ from those of cycle c − 1 by less than ``steady_tol_K`` (default
    0.1 K) in every node. Up to ``steady_max_cycles`` (default 60); if that is not enough the run keeps them all and
    ``r["steady"]["converged"]`` is False. ``r["steady"]``: converged, cycles, tol_K, max_diff_K."""
    tol = float(st.get("steady_tol_K") or 0.1)
    cap = max(2, int(float(st.get("steady_max_cycles") or 60)))
    opts = {**(case_opts or {})}
    n = min(cap, 4)
    while True:
        r = simulate(node, prof, st, {**opts, "repeat": "cycles", "cycles": n})
        diffs = [float(np.max(np.abs(_cycle_end_nodes(r, prof, c) - _cycle_end_nodes(r, prof, c - 1))))
                 for c in range(2, n + 1)]
        hit = next((c for c, d in zip(range(2, n + 1), diffs) if d < tol), None)
        if hit is not None:
            if hit < n:
                r = simulate(node, prof, st, {**opts, "repeat": "cycles", "cycles": hit})
            r["steady"] = {"converged": True, "cycles": hit, "tol_K": tol, "max_diff_K": diffs[hit - 2]}
            break
        if n >= cap:
            r["steady"] = {"converged": False, "cycles": n, "tol_K": tol, "max_diff_K": diffs[-1] if diffs else math.nan}
            break
        n = min(cap, n * 2)
    r["repeat_label"] = repeat_label({"repeat": "steady"}, r["cycles"]) + ("" if r["steady"]["converged"] else
                                                                           f" — NOT converged (Δ {r['steady']['max_diff_K']:.1f} K)")
    return r


def simulate(node: dict, prof: dict, st: dict, case_opts: dict | None = None) -> dict:
    """Thermal run of one motor for one load profile (Appendix A.2)."""
    motor, net, par = model_of(node)
    opts = {**(case_opts or {})}
    st = case_settings(st, opts)                           # per-case repetition and initial state
    if st["repeat"] == "steady":
        return simulate_steady(node, prof, st, opts)
    T_amb0 = float(opts.get("ambient_C") if opts.get("ambient_C") not in (None, "") else st["ambient_C"])
    pattern, ub = operation(node, motor)
    dt = float(st.get("step_s") or 2.0)
    if not H_FINE <= dt <= 60:
        raise ValueError(f"The integration step must be between {H_FINE:g} s and 60 s")
    ext, cycles, period = repeat_profile(prof, st)
    t = ext["t"]
    t0, tN = float(t[0]), float(t[-1])
    n_f = int(math.floor((tN - t0) / H_FINE + 1e-9)) + 1
    if n_f > MAX_FINE:
        raise ValueError(f"{n_f} points on the 0.25 s grid: too long. Use a shorter duration")
    tf = t0 + H_FINE * np.arange(n_f)
    nf = np.interp(tf, t, ext["n"])
    Mf = np.interp(tf, t, ext["T"])
    if ext.get("T_amb") is not None and np.any(np.isfinite(ext["T_amb"])):
        a = np.asarray(ext["T_amb"], float)
        ok = np.isfinite(a)
        Taf = np.interp(tf, t[ok], a[ok])
    else:
        Taf = np.full(n_f, T_amb0)
    pts = _points(motor, Mf, nf, ub, pattern, par["KSAT"])
    k = max(1, int(round(dt / H_FINE)))
    nb = n_f // k
    if nb < 1:
        raise ValueError("The load profile is shorter than the integration step")
    if nb > MAX_STEPS:
        raise ValueError(f"{nb} integration steps: too many. Use a longer step or a shorter duration (at most {MAX_STEPS})")

    def avg(a):
        return np.asarray(a, float)[:nb * k].reshape(nb, k).mean(axis=1)
    A = {key: avg(pts[key]) for key in ("Is2", "Ir2", "P_fe", "P_h", "P_add", "P_fric")}
    # harmonic losses of the rotor: the curve of the pattern at each f1 of the fine grid (REQ-THERM-052), else K_HR
    A["P_hr"] = avg(pts["P_h"] * pts["rotor_share"]) if "rotor_share" in pts else A["P_h"] * par["K_HR"]
    x = avg(np.abs(nf) / net.n_max)
    for lt, key in dflt.SPEED_FACTORS.items():                         # REQ-THERM-033 (copper: on the squared current)
        a1, a2 = par.get(f"X_{lt}_1", 0.0), par.get(f"X_{lt}_2", 0.0)
        if a1 or a2:
            f = 1.0 + a1 * x + a2 * x * x
            if np.any(f < 0):
                raise ValueError(f"Speed factor of the {lt} losses is negative at some speed (X_{lt}_1, X_{lt}_2)")
            A[key] = A[key] * f
            if key == "P_h":
                A["P_hr"] = A["P_hr"] * f
    A["P_hs"] = A["P_h"] - A["P_hr"]
    Ta = avg(Taf)
    t_end = tf[0:nb * k:k] + dt - t0                                     # step i ends at t_fine(first of block) + dt
    time = np.concatenate([[0.0], t_end])
    T0 = net.initial(T_amb0, st["initial_C"] if st["initial"] == "given" else None,
                     st.get("initial_nodes") if st["initial"] == "nodes" else None)
    cu = np.zeros((nb, 2))

    def node_losses(i, Told):
        P, by = net.split(A["Is2"][i], A["Ir2"][i], motor, A["P_fe"][i], A["P_hs"][i], A["P_hr"][i], A["P_add"][i],
                          A["P_fric"][i], Told)
        cu[i] = (by["P_cu1"], by["P_cu2"])
        return P
    Tn = net.integrate(dt, x, Ta, node_losses, T0)
    amb_t = np.concatenate([[Ta[0]], Ta])
    res_t = net.results(Tn, amb_t)
    P = {"P_cu1": cu[:, 0], "P_cu2": cu[:, 1], "P_fe": A["P_fe"], "P_h": A["P_h"], "P_add": A["P_add"],
         "P_fw": A["P_fric"]}
    P_tot = sum(P.values())
    mx = {}
    for key, lab in RESULTS.items():
        a = res_t[key]
        j = int(np.argmax(a))
        mx[key] = {"label": lab, "max_C": float(a[j]), "t_s": float(time[j]), "end_C": float(a[-1])}
    for key in net.names:
        a = Tn[:, net.idx[key]]
        j = int(np.argmax(a))
        mx[key] = {"label": net.labels[key], "max_C": float(a[j]), "t_s": float(time[j]), "end_C": float(a[-1])}
    ends = []
    if st["repeat"] != "duration" and cycles <= 200:
        for c_ in range(1, cycles + 1):
            j = min(int(np.searchsorted(time, c_ * period - (period - (prof["t"][-1] - prof["t"][0]))) ), nb)
            ends.append({"cycle": c_, **{key: float(res_t[key][j]) for key in RESULTS}})
    E = {key: float(np.sum(v) * dt / 3.6e6) for key, v in P.items()}
    return {"name": prof.get("name"), "motor": node.get("name"), "pattern": pattern, "ambient_C": T_amb0,
            "repeat_label": repeat_label(st, cycles), "initial_label": initial_label(st),
            "dt": dt, "cycles": cycles, "period_s": period, "duration_s": float(time[-1]),
            "time": time, "nodes": Tn, "node_names": list(net.names), "node_labels": dict(net.labels),
            "node_index": dict(net.idx), "n_mass": net.n_mass, "results": res_t, "losses": P, "P_total": P_tot, "speed": avg(np.abs(nf)),
            "torque": avg(Mf), "max": mx, "cycle_ends": ends, "E_loss_kWh": E,
            "P_mean_kW": float(np.mean(P_tot) / 1e3), "limited_share": 0.0,
            "T_requested_max": float(np.max(np.abs(Mf))) if Mf.size else 0.0}


def summary(r: dict) -> dict:
    return {"name": r["name"], "motor": r["motor"], "pattern": r["pattern"], "ambient_C": r["ambient_C"],
            "repeat": r.get("repeat_label"), "initial": r.get("initial_label"), "cycles": r["cycles"], "duration_s": r["duration_s"], "P_mean_kW": r["P_mean_kW"],
            "limited_share": r["limited_share"],
            **{f"{k}_max_C": r["max"][k]["max_C"] for k in RESULTS}}


def decimate(r: dict, max_points: int = 3000) -> dict:
    """Series for the interactive plots (at most ``max_points`` per curve, maxima kept)."""
    N = len(r["time"])
    step = max(1, math.ceil(N / max_points))
    sl = slice(None, None, step)
    out = {"t_min": (r["time"][sl] / 60).round(3).tolist(),
           "results": {k: np.round(v[sl], 2).tolist() for k, v in r["results"].items()},
           "nodes": {k: np.round(r["nodes"][sl, r["node_index"][k]], 2).tolist() for k in r["node_names"]}}
    Nl = len(r["P_total"])
    st2 = max(1, math.ceil(Nl / max_points))
    out["t_loss_min"] = (r["time"][1:][::st2] / 60).round(3).tolist()
    out["losses"] = {k: np.round(v[::st2] / 1e3, 3).tolist() for k, v in r["losses"].items()}
    out["speed"] = np.round(r["speed"][::st2], 1).tolist()
    out["torque"] = np.round(r["torque"][::st2], 1).tolist()
    return out


def run_results(project: dict, results: list[dict]) -> tuple[list[dict], list[str]]:
    """Thermal runs of the motor for Performance results (each simulation, REQ-THERM-010); errors per case."""
    st = settings(project)
    node = motor_node(project, st.get("motor") or None)
    runs, errors = [], []
    for r in results:
        if "error" in r:
            continue
        try:
            prof = profile_from_run(r)
            runs.append(simulate(node, prof, st, st["cases"].get(r["case"]["id"])))
        except ValueError as exc:
            errors.append(f"{r['case']['id']}: {exc}")
    return runs, errors
