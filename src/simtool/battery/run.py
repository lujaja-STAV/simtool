"""Traction battery under a Performance run (REQ-VEH-044): after every simulated case the battery is calculated with
the power of the train (or the share entered by the user). It does not limit the tractive effort (REQ-VEH-045 is the
next step); the results say so."""
from __future__ import annotations

import numpy as np

from .model import build, describe_cooling

NOT_LIMITING = "The battery does not limit the tractive effort in this version: it is calculated after the run."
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
    others = [i for i in links_of(project, e.get("id"), "bat") if i != node.get("id") and by_id.get(i, {}).get("type") == "traction_battery"]
    if others:
        return None, "Several batteries on one ESC are not supported yet: use one ESC per battery"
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
    if kind == "chopper":
        eta = num("efficiency", "Efficiency", 1e-6, False)
        if eta > 1:
            raise ValueError(f"{e.get('name') or e.get('id')}: Efficiency = «{eta:g}» must be up to 1")
        return {"type": kind, "name": e.get("name") or e.get("id"), "efficiency": eta, "P_W": num("P_kW", "Rated power", 0, False) * 1e3,
                "I_bat_max_A": num("I_bat_max_A", "Battery current limit", 0), "U_bat_min_V": num("U_bat_min_V", "Voltage window minimum", 0),
                "U_bat_max_V": num("U_bat_max_V", "Voltage window maximum", 0)}, None
    return {"type": kind, "name": e.get("name") or e.get("id"), "R_mohm": num("R_mohm", "Resistance", 0, False) or 0.0,
            "I_rated_A": num("I_rated_A", "Rated current", 0)}, None


def describe_esc(esc: dict | None) -> str:
    if esc is None:
        return "None: direct connection (no ESC in the diagram)"
    if esc["type"] == "chopper":
        return f"{esc['name']}: ESC chopper, {esc['P_W'] / 1e3:g} kW, efficiency {esc['efficiency'] * 100:g} %"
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


def of_case(project: dict, res: dict, case: dict | None = None) -> list[dict]:
    """The result of every traction battery of the project under the run ``res``. A battery without a model is listed
    as such; a battery with wrong or missing inputs raises ``ValueError`` naming the field (the case does not start).
    ``case``: the settings of the case, for its energy management strategy (REQ-VEH-052, REQ-VEH-053)."""
    out = []
    strategy, gaps = strategy_of(project, case)
    if strategy is not None and not nodes(project):
        raise ValueError(f"Energy strategy «{strategy['name']}»: the architecture has no traction battery")
    for n in nodes(project):
        p = n.get("params") or {}
        name = n.get("name") or n.get("id")
        model = p.get("model")
        if not model:
            out.append({"node": n.get("id"), "name": name, "error": "No battery model loaded: use «Load .yaml model»"})
            continue
        esc, problem = esc_of(project, n)
        if problem:
            out.append({"node": n.get("id"), "name": name, "error": problem})
            continue
        try:
            bat, s = build(model, p, esc)
        except ValueError as exc:
            raise ValueError(f"{name}: {str(exc).removeprefix('Traction battery: ')}") from None
        r = bat.from_run(res, share=s["share"], P_limit_W=esc["P_W"] if esc and esc["type"] == "chopper" else None,
                         soc0=s["soc0"], T0=s["T0"], T_amb=s["T_amb"], strategy=strategy, gaps=gaps)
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
        if strategy is None and gaps:
            r["notes"].append("Sections without catenary are given but the case has no energy strategy: they are not used")
        r["limits_traction"] = False
        out.append(r)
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
