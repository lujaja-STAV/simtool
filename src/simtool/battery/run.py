"""Traction battery under a Performance run (REQ-VEH-044): after every simulated case the battery is calculated with
the power of the train (or the share entered by the user). It does not limit the tractive effort (REQ-VEH-045 is the
next step); the results say so."""
from __future__ import annotations

import math

import numpy as np

from .model import build, describe_cooling

NOT_LIMITING = "The battery does not limit the tractive effort in this version: it is calculated after the run."
LIMITING_ESS = ("ESS condition: the power the batteries can give at their initial SOC and temperature (cut by their ESC) "
                "limits the tractive effort of the run; the battery is then calculated with the power of the run.")
SERIES = {"t": ("Time", "s"), "P": ("Battery power", "kW"), "P_demand": ("Power demanded", "kW"),
          "U": ("Battery voltage", "V"), "I": ("Battery current", "A"), "soc": ("SOC", "%"),
          "T": ("Cell temperature", "°C"), "T_coolant": ("Coolant temperature", "°C"), "P_loss": ("Losses", "kW"),
          "P_unserved": ("Power not served", "kW"), "P_rejected": ("Power rejected", "kW"),
          "P_line_strategy": ("Line power (energy strategy)", "kW"), "state": ("State of the energy strategy", "")}


def nodes(project: dict) -> list[dict]:
    return [n for n in (project.get("architecture") or {}).get("nodes", []) if n.get("type") == "traction_battery"]


def links_of(project: dict, node_id: str, port: str) -> list[str]:
    """Ids of the nodes linked to one port of a node."""
    out = []
    for l in (project.get("architecture") or {}).get("links", []):
        a, b = l.get("from") or {}, l.get("to") or {}
        if a.get("node") == node_id and a.get("port") == port:
            out.append(b.get("node"))
        elif b.get("node") == node_id and b.get("port") == port:
            out.append(a.get("node"))
    return out


def esc_of(project: dict, node: dict) -> tuple[dict | None, str | None]:
    """The converter (ESC) of a battery from the diagram, and the problem if it cannot be used (REQ-VEH-048).
    ``(None, None)``: no ESC connected (calculated as a direct connection, with a warning)."""
    by_id = {n.get("id"): n for n in (project.get("architecture") or {}).get("nodes", [])}
    escs = [by_id[i] for i in links_of(project, node.get("id"), "dc") if by_id.get(i, {}).get("type") == "esc"]
    if not escs:
        return None, None
    if len(escs) > 1:
        return None, "Several ESCs are connected to this battery: connect it to one"
    e = escs[0]
    others = [by_id[i] for i in dict.fromkeys(links_of(project, e.get("id"), "bat"))
              if i != node.get("id") and by_id.get(i, {}).get("type") == "traction_battery"]
    mine = ((node.get("params") or {}).get("model") or {}).get("name")
    if any(((o.get("params") or {}).get("model") or {}).get("name") not in (None, mine) for o in others):
        return None, "Batteries of different models on one ESC are not supported: load the same model in all of them"
    n_on = 1 + len(others)                  # REQ-VEH-092: the batteries of one ESC share it equally
    p = {**{k: None for k in ("P_kW", "efficiency", "I_bat_max_A", "U_bat_min_V", "U_bat_max_V", "I_rated_A")}, "R_mohm": 0, **(e.get("params") or {})}
    kind = p.get("type") or "chopper"
    if kind not in ("chopper", "connection_box"):
        return None, f"ESC type «{kind}» is not known"

    def num(key, label, lo, optional=True):
        v = p.get(key)
        if v in (None, ""):
            if optional:
                return None
            raise ValueError(f"{e.get('name') or e.get('id')}: {label} is empty")
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v < lo:
            raise ValueError(f"{e.get('name') or e.get('id')}: {label} = «{v}» is not valid")
        return float(v)
    share = lambda x: None if x is None else x / n_on
    base = {"name": e.get("name") or e.get("id"), "shared_by": n_on}
    if kind == "chopper":
        eta = num("efficiency", "Efficiency", 1e-6, False)
        if eta > 1:
            raise ValueError(f"{e.get('name') or e.get('id')}: Efficiency = «{eta:g}» must be up to 1")
        return {"type": kind, **base, "efficiency": eta, "P_W": num("P_kW", "Rated power", 0, False) * 1e3 / n_on,
                "I_bat_max_A": share(num("I_bat_max_A", "Battery current limit", 0)),
                "U_bat_min_V": num("U_bat_min_V", "Voltage window minimum", 0),
                "U_bat_max_V": num("U_bat_max_V", "Voltage window maximum", 0)}, None
    # the current of every battery crosses the box: each one sees n times its resistance
    return {"type": kind, **base, "R_mohm": (num("R_mohm", "Resistance", 0, False) or 0.0) * n_on,
            "I_rated_A": share(num("I_rated_A", "Rated current", 0))}, None


def available_power(project: dict, battery_nodes, charge: bool = False) -> tuple[float, list[dict], list[str]]:
    """Power the traction batteries can give at the DC link (``charge``: take), at the initial SOC and temperature of
    each one, cut by the rated power of its ESC chopper (REQ-PERF-065). Returns (W, one entry per battery, problems);
    a battery that cannot be used is a problem and counts 0 W."""
    total, rows, problems = 0.0, [], []
    for n in battery_nodes:
        name = n.get("name") or n.get("id")
        p = {k: v for k, v in (n.get("params") or {}).items()}
        model = p.get("model")
        if not model:
            problems.append(f"{name}: no battery model loaded (use «Load .simbat model»)")
            continue
        try:
            esc, problem = esc_of(project, n)
            if problem:
                raise ValueError(problem)
            bat, s = build(model, p, esc)
        except ValueError as exc:
            problems.append(f"{name}: {str(exc).removeprefix('Traction battery: ')}")
            continue
        P = bat.max_power(s["soc0"], s["T0"], charge)
        cut = esc["P_W"] if esc and esc["type"] == "chopper" else None
        if cut is not None:
            P = min(P, cut)
        rows.append({"name": name, "P_kW": P / 1e3, "esc_kW": cut / 1e3 if cut is not None else None,
                     "soc0_pct": s["soc0"] * 100, "T0_C": s["T0"]})
        total += P
    return total, rows, problems


def describe_esc(esc: dict | None) -> str:
    if esc is None:
        return "None: direct connection (no ESC in the diagram)"
    n = esc.get("shared_by") or 1
    if esc["type"] == "chopper":
        if n > 1:
            return (f"{esc['name']}: ESC chopper, {esc['P_W'] * n / 1e3:g} kW shared by {n} batteries "
                    f"({esc['P_W'] / 1e3:.4g} kW each), efficiency {esc['efficiency'] * 100:g} %")
        return f"{esc['name']}: ESC chopper, {esc['P_W'] / 1e3:g} kW, efficiency {esc['efficiency'] * 100:g} %"
    if n > 1:
        return f"{esc['name']}: connection box, {esc['R_mohm'] / n:g} mΩ shared by {n} batteries"
    return f"{esc['name']}: connection box, {esc['R_mohm']:g} mΩ"


def strategy_of(project: dict, case: dict | None) -> tuple[dict | None, list]:
    """The energy management strategy chosen in a case and its sections without catenary (REQ-VEH-053).
    ``(None, [])`` when the case uses none. ``ValueError`` for an unknown name or a strategy that is not valid."""
    from ..strategy import StrategyError, check
    from ..strategy.engine import no_catenary
    name = str((case or {}).get("energy_strategy") or "").strip()
    gaps = no_catenary((case or {}).get("no_catenary_km"))
    if not name:
        return None, gaps
    found = [s for s in strategies(project) if s.get("name") == name]
    if not found:
        raise ValueError(f"Energy strategy «{name}» is not in the project (Vehicle → Energy management)")
    try:
        return check(found[0]), gaps
    except StrategyError as exc:
        raise ValueError(f"Energy strategy «{name}» is not valid: " + "; ".join(exc.problems)) from None


def strategies(project: dict) -> list[dict]:
    """Energy management strategies kept in the project (REQ-VEH-053)."""
    return list(((project.get("vehicle") or {}).get("energy_strategies")) or [])


def of_case(project: dict, res: dict, case: dict | None = None, cap=None) -> tuple[list[dict], dict | None]:
    """The traction batteries and the diesel gensets of the project under the run ``res`` (REQ-VEH-044, REQ-PERF-065).
    Returns (one result per battery, the result of the gensets or ``None``). A battery without a model is listed as
    such; a battery with wrong or missing inputs raises ``ValueError`` naming the field (the case does not start).
    ``case``: the settings of the case (energy strategy, sections without catenary, power source condition); ``cap``:
    the capability of the run (its working gensets).

    By condition: Electric — no batteries and no gensets; ESS — every battery takes its share of the train power;
    Diesel — the gensets follow the demand; Hybrid — the state machine of the case (with none, every battery takes its
    share of the train power, as before)."""
    from ..strategy.file import uses_diesel
    case = case or {}
    cond = str(case.get("power_source") or "hybrid").lower()
    gs = list(getattr(cap, "gensets", ()) or ())
    n_veh = max(int(case.get("vehicles") or 1), 1)
    strategy, gaps = strategy_of(project, case)
    gaps = sorted(set(gaps) | {(a / 1000.0, b / 1000.0) for a, b in res.get("no_catenary_m") or []})   # REQ-PERF-067
    notes = []
    if strategy is not None and cond != "hybrid":
        notes.append(f"The energy strategy «{strategy['name']}» is used only in the Hybrid condition: not used in this case")
        strategy = None
    if cond == "electric":
        return [], None
    if cond == "diesel":
        if not gs:
            raise ValueError("Condition Diesel: the architecture has no complete, working diesel genset")
        from ..vehicle.genset import follow_run
        t = np.asarray(res["t"], float)
        P = np.asarray(res.get("P_sources", res["P_line"]), float) / n_veh        # gensets of one vehicle
        o = np.argsort(t, kind="stable")
        g = follow_run(gs, t[o] - t[o][0], P[o])
        return [], _genset_result(g, n_veh, "follows the demand (lowest notch that covers it)", notes)
    if strategy is not None and not nodes(project) and not uses_diesel(strategy):
        raise ValueError(f"Energy strategy «{strategy['name']}»: the architecture has no traction battery")
    if strategy is not None and uses_diesel(strategy) and len(nodes(project)) > 1:
        raise ValueError(f"Energy strategy «{strategy['name']}» runs the diesel: with several traction batteries this is "
                         "not supported yet (use one traction battery)")
    gensets = None
    if strategy is not None and uses_diesel(strategy) and not nodes(project):          # line and diesel, no battery
        from ..strategy.engine import run_alone
        t = np.asarray(res["t"], float)
        o = np.argsort(t, kind="stable")
        n0 = len(t)
        sr = run_alone(strategy, t[o] - t[o][0], np.asarray(res.get("P_sources", res["P_line"]), float)[o] / n_veh,
                       np.asarray(res.get("v_kmh", np.zeros(n0)), float)[o], np.asarray(res.get("x", np.zeros(n0)), float)[o],
                       gaps, gs)
        gensets = _genset_result(sr["diesel"], n_veh, f"commanded by the energy strategy «{strategy['name']}»",
                                 notes + sr["notes"], strategy=sr) if sr.get("diesel") else \
            {"error": "; ".join(sr["notes"]) or "The diesel gives nothing", "strategy": sr}
        return [], gensets
    out, built = [], []
    for n in nodes(project):
        p = n.get("params") or {}
        name = n.get("name") or n.get("id")
        model = p.get("model")
        if not model:
            out.append({"node": n.get("id"), "name": name, "error": "No battery model loaded: use «Load .simbat model»"})
            continue
        esc, problem = esc_of(project, n)
        if problem:
            out.append({"node": n.get("id"), "name": name, "error": problem})
            continue
        try:
            bat, s = build(model, p, esc)
        except ValueError as exc:
            raise ValueError(f"{name}: {str(exc).removeprefix('Traction battery: ')}") from None
        built.append((n, name, model, esc, bat, s))
    if strategy is not None and built:                 # one state machine for the vehicle (REQ-VEH-085)
        results = together(res, built, strategy, gaps, gs, case, cap)
    else:
        results = [bat.from_run(res, share=s["share"], P_limit_W=esc["P_W"] if esc and esc["type"] == "chopper" else None,
                                soc0=s["soc0"], T0=s["T0"], T_amb=s["T_amb"]) for n, name, model, esc, bat, s in built]
    for (n, name, model, esc, bat, s), r in zip(built, results):
        r["node"], r["name"], r["model"] = n.get("id"), name, model["name"]
        r["state"], r["share"], r["cooling"] = s["state"], s["share"], describe_cooling(s)
        r["esc"] = describe_esc(esc)
        r["size"] = {"ns": bat.ns, "np": bat.np, "n_packs": s["n_packs"], "n_series": s["n_series"], **bat.summary()}
        sm = r["summary"]
        if esc is None:
            r["notes"].append("The battery is not connected to an ESC: calculated as a direct connection to the DC link")
        elif esc["type"] == "chopper":
            if esc["I_bat_max_A"] and max(abs(sm["I_max_A"]), abs(sm["I_min_A"])) > esc["I_bat_max_A"]:
                r["notes"].append(f"Battery current above the limit of the ESC chopper ({esc['I_bat_max_A']:g} A)")
            lo, hi = esc["U_bat_min_V"], esc["U_bat_max_V"]
            if (lo and sm["U_min_V"] < lo) or (hi and sm["U_max_V"] > hi):
                r["notes"].append("Battery voltage outside the voltage window of the ESC chopper")
        elif esc["I_rated_A"] and max(abs(sm["I_max_A"]), abs(sm["I_min_A"])) > esc["I_rated_A"]:
            r["notes"].append(f"Battery current above the rated current of the connection box ({esc['I_rated_A']:g} A)")
        if strategy is None and (case.get("no_catenary_km") or "").strip() and cond == "hybrid":
            r["notes"].append("Sections without catenary are given but the case has no energy strategy: they are not used")
        r["notes"] = notes + r["notes"]
        r["limits_traction"] = cond == "ess"
        out.append(r)
        st = r.get("strategy")
        if st is not None and st.get("diesel"):
            gensets = _genset_result(st["diesel"], n_veh, f"commanded by the energy strategy «{strategy['name']}»", [])
    if strategy is not None and uses_diesel(strategy) and gensets is None and out and "error" not in out[0]:
        gensets = {"error": "; ".join(n for n in out[0].get("notes", []) if "diesel" in n) or "The diesel gives nothing"}
    return out, gensets


def together(res: dict, built: list, strategy: dict, gaps, gensets, case: dict, cap=None) -> list[dict]:
    """The traction batteries of the vehicle calculated together step by step under one state machine (REQ-VEH-085):
    the state is common, the transitions read every battery and each battery takes its share of what the state gives
    to the batteries. ``built``: (node, name, model, esc, battery, settings) of each battery. One result per battery."""
    from ..strategy.engine import Controller, line_voltage
    from .model import esc_cut
    t, P = np.asarray(res["t"], float), np.asarray(res.get("P_sources", res["P_line"]), float)   # REQ-PERF-065
    o = np.argsort(t, kind="stable")
    n0 = len(t)
    t, P = t[o] - t[o][0], P[o]
    aux = np.asarray(res.get("P_aux", np.zeros(n0)), float)[o]
    v = np.asarray(res.get("v_kmh", np.zeros(n0)), float)[o]
    x = np.asarray(res.get("x", np.zeros(n0)), float)[o]
    shares = [float(b[5]["share"]) for b in built]
    tot = sum(shares)
    U_nom = float(getattr(cap, "U_line", math.nan) or math.nan) if cap is not None else math.nan
    ctrl = Controller(strategy, t, P * tot, v, x, gaps, gensets, batteries=[b[0].get("id") for b in built],
                      weights=[w / tot for w in shares], aux_W=aux * tot,
                      u_sections=line_voltage((case or {}).get("line_voltage_km")), u_nominal=U_nom)
    lim = [esc["P_W"] if esc and esc["type"] == "chopper" else None for _, _, _, esc, _, _ in built]
    gens = [bat.steps(t, np.zeros_like(t), soc0=s["soc0"], T0=s["T0"], T_amb=s["T_amb"], controlled=True)
            for _, _, _, _, bat, s in built]
    asks = [next(g) for g in gens]
    asked: list[list[float]] = [[] for _ in built]
    outs: list = [None] * len(built)
    ids = [b[0].get("id") for b in built]
    while any(o_ is None for o_ in outs):
        k, tk = asks[0][0], asks[0][1]
        cmd = ctrl.step(k, tk, {i: a[2] for i, a in zip(ids, asks)}, {i: a[3] for i, a in zip(ids, asks)})
        for j, g in enumerate(gens):
            if outs[j] is not None:
                continue
            p = cmd[ids[j]]
            asked[j].append(p)
            try:
                asks[j] = g.send(p if lim[j] is None else min(max(p, -lim[j]), lim[j]))
            except StopIteration as stop:
                outs[j] = stop.value
    h = (t[-1] - t[0]) / len(outs[0]["t"])
    sr = ctrl.result(h)
    for j, out in enumerate(outs):
        esc_cut(out, t, asked[j], lim[j])
        out["strategy"] = sr
        out["notes"] += sr["notes"]
    return outs


def precheck(project: dict, case: dict) -> None:
    """What stops a case before it runs (clear messages first): a strategy that cannot be used or needs a battery that
    the architecture does not have."""
    from ..strategy.file import uses_diesel
    if str(case.get("power_source") or "hybrid").lower() != "hybrid":
        return
    strategy, _ = strategy_of(project, case)
    if strategy is not None and not nodes(project) and not uses_diesel(strategy):
        raise ValueError(f"Energy strategy «{strategy['name']}»: the architecture has no traction battery")


def _genset_result(g: dict, n_veh: int, how: str, notes: list, strategy: dict | None = None) -> dict:
    """What the results show of the gensets (REQ-VEH-058, REQ-PERF-065): one vehicle; the train totals are × n."""
    out = {**g, "how": how, "vehicles": n_veh, "notes": list(notes) + list(g.get("notes") or [])}
    sm = dict(g["summary"])
    sm["fuel_train_L"] = sm["fuel_L"] * n_veh
    out["summary"] = sm
    if strategy is not None:
        out["strategy"] = strategy
    return out


def series(r: dict, max_points: int = 4000) -> dict:
    """Time series of one battery result for the interactive plot, thinned to at most ``max_points``."""
    t = np.asarray(r["t"], float)
    d = {"t": t, "P": r["P"] / 1e3, "P_demand": r["P_demand"] / 1e3, "U": r["U"], "I": r["I"], "soc": r["soc"] * 100,
         "T": r["T"], "T_coolant": r["T_coolant"], "P_loss": r["P_loss"] / 1e3, "P_unserved": r["P_unserved"] / 1e3,
         "P_rejected": r["P_rejected"] / 1e3}
    st = r.get("strategy")
    if st is not None:                       # REQ-VEH-052: state of the energy management and power of the line
        d["P_line_strategy"], d["state"] = st["P_line"], st["state"]
    idx = np.arange(len(t))
    if len(t) > max_points:
        idx = idx[:: int(np.ceil(len(t) / max_points))]
    return {k: [round(float(x), 4) for x in np.asarray(v, float)[idx]] for k, v in d.items()}


def strategy_detail(r: dict, max_transitions: int = 500) -> dict | None:
    """What the results show of the energy strategy of one battery (REQ-VEH-052): states, transitions with their SysFD
    reference, time and energies per state."""
    st = r.get("strategy")
    if st is None:
        return None
    def rd(d):
        return {k: (round(float(v), 4) if isinstance(v, (int, float)) and not isinstance(v, bool) else v) for k, v in d.items()}
    tr = st["transitions"]
    return {"name": st["name"], "states": st["states"], "sysfd": st["sysfd"], "per_state": [rd(x) for x in st["per_state"]],
            "totals": rd(st["totals"]), "transitions": [rd(x) for x in tr[:max_transitions]], "n_transitions": len(tr)}
