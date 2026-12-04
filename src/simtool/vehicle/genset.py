"""Diesel gensets of the architecture (REQ-VEH-055…057): diesel engine → traction generator → generator converter →
DC link.

The engine is defined by a table of notches (notch 0 = idle, power 0): engine speed, power at the shaft and fuel
consumption at that point. In a notch the engine gives up to the power of the notch; the fuel is interpolated linearly
in the power between the idle point and the point of the notch. The generator has a fixed efficiency and the
converter its own; both cut the power at their ratings. The power at the DC link in notch n is therefore

    P_dc(n) = min(min(P_n · η_gen, P_gen) · η_conv, P_conv)

Notch changes are instantaneous. All values of the examples are generic.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from ..core.library import DEFAULT_NOTCHES

COLUMNS = ("notch", "engine speed (rpm)", "power at the shaft (kW)", "fuel (L/h)")


def notch_table(rows, name: str = "Diesel engine") -> list[dict]:
    """The notch table of an engine, checked completely: every problem is listed together (``ValueError``)."""
    problems = []
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"{name}: the notch table is empty (at least idle and one notch)")
    table = []
    for i, r in enumerate(rows, start=1):
        if not isinstance(r, (list, tuple)) or len(r) != 4:
            problems.append(f"row {i}: four values are needed ({', '.join(COLUMNS)})")
            continue
        try:
            vals = [float(x) for x in r]
        except (TypeError, ValueError):
            problems.append(f"row {i}: «{', '.join(str(x) for x in r)}» are not all numbers")
            continue
        if not all(math.isfinite(x) for x in vals):
            problems.append(f"row {i}: the values must be finite numbers")
            continue
        if any(x < 0 for x in vals):
            problems.append(f"row {i}: no value can be negative")
            continue
        table.append({"notch": vals[0], "rpm": vals[1], "P_kW": vals[2], "fuel_L_h": vals[3]})
    if table:
        table.sort(key=lambda x: x["notch"])
        want = list(range(len(table)))
        if [x["notch"] for x in table] != want:
            got = ", ".join(f"{x['notch']:g}" for x in table)
            problems.append(f"the notches must be numbered 0, 1, 2… without gaps (got {got})")
        if len(table) < 2:
            problems.append("at least idle (notch 0) and one notch are needed")
        elif table[0]["P_kW"] != 0:
            problems.append("notch 0 is idle: its power must be 0 kW")
        for a, b in zip(table, table[1:]):
            if b["rpm"] < a["rpm"] or b["P_kW"] < a["P_kW"]:
                problems.append(f"notch {b['notch']:g}: speed and power cannot be lower than in notch {a['notch']:g}")
        if len(table) >= 2 and table[-1]["P_kW"] <= 0:
            problems.append("the highest notch must give some power")
    if problems:
        raise ValueError(f"{name}, notch table: " + "; ".join(problems))
    for x in table:
        x["notch"] = int(x["notch"])
    return table


@dataclass
class Genset:
    """One diesel engine with its generator and converter, as connected in the architecture."""
    engine: dict
    generator: dict
    converter: dict
    notches: list = field(default_factory=list)
    eta_gen: float = 1.0
    eta_conv: float = 1.0
    P_gen_W: float = math.inf
    P_conv_W: float = math.inf

    @property
    def name(self) -> str:
        return self.engine.get("name") or self.engine.get("id")

    @property
    def top(self) -> int:
        return self.notches[-1]["notch"]

    def P_dc(self, notch: int) -> float:
        """Power at the DC link in a notch (W)."""
        if notch <= 0:
            return 0.0
        P = self.notches[min(int(notch), self.top)]["P_kW"] * 1e3
        return min(min(P * self.eta_gen, self.P_gen_W) * self.eta_conv, self.P_conv_W)

    @property
    def P_max_W(self) -> float:
        """Power at the DC link in the highest notch (W)."""
        return self.P_dc(self.top)

    def follow(self, P_W: float) -> int:
        """Lowest notch whose power at the DC link covers ``P_W`` (the highest when none does); idle for P ≤ 0."""
        if P_W <= 0:
            return 0
        for x in self.notches[1:]:
            if self.P_dc(x["notch"]) >= P_W - 1e-6:
                return x["notch"]
        return self.top

    def fuel_L_h(self, notch: int, P_W: float) -> float:
        """Fuel flow (L/h) running in ``notch`` and giving ``P_W`` at the DC link: linear in the power between the idle
        point and the point of the notch."""
        f0 = self.notches[0]["fuel_L_h"]
        if notch <= 0:
            return f0
        n = min(int(notch), self.top)
        Pn, fn = self.P_dc(n), self.notches[n]["fuel_L_h"]
        if Pn <= 0:
            return fn
        r = min(max(P_W / Pn, 0.0), 1.0)
        return f0 + (fn - f0) * r


def _num(params: dict, key: str, label: str, name: str, default=None, hi=None) -> float:
    v = params.get(key, default)
    if v in (None, ""):
        if default is None:
            raise ValueError(f"{name}: {label} is empty")
        v = default
    if isinstance(v, bool):
        raise ValueError(f"{name}: {label} = «{v}» is not a number")
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise ValueError(f"{name}: {label} = «{v}» is not a number") from None
    if not math.isfinite(x) or x <= 0 or (hi is not None and x > hi):
        raise ValueError(f"{name}: {label} = «{v}» is not valid" + (f" (0 to {hi:g})" if hi else " (more than 0)"))
    return x


def gensets(graph, failed=frozenset()) -> tuple[list[Genset], list[str]]:
    """The complete, working gensets of an architecture graph (:class:`simtool.vehicle.powertrain.Graph`) and the
    problems of the incomplete ones (REQ-VEH-057: a diesel engine needs a generator on its shaft, a generator needs
    its converter, and the converter feeds a DC link; never a generator straight to the DC link)."""
    out, problems = [], []
    nodes = graph.nodes
    failed = set(failed or ())
    for e in graph.of_type("diesel_engine"):
        ename = e.get("name") or e["id"]
        gens = [nodes[i] for i in graph.mech[e["id"]] if nodes[i]["type"] == "traction_generator"]
        if not gens:
            problems.append(f"Diesel engine «{ename}» has no traction generator on its shaft")
            continue
        if len(gens) > 1:
            problems.append(f"Diesel engine «{ename}» drives several generators: connect one")
            continue
        g = gens[0]
        gname = g.get("name") or g["id"]
        convs = [nodes[i] for i in graph.adj[g["id"]] if nodes[i]["type"] == "generator_converter"]
        if not convs:
            others = [nodes[i] for i in graph.adj[g["id"]]]
            if any(o["type"] == "dc_link" for o in others):
                problems.append(f"Traction generator «{gname}» is connected straight to the DC link: put a generator "
                                "converter between them")
            else:
                problems.append(f"Traction generator «{gname}» has no generator converter")
            continue
        c = convs[0]
        cname = c.get("name") or c["id"]
        if not any(nodes[i]["type"] == "dc_link" for i in graph.adj[c["id"]]):
            problems.append(f"Generator converter «{cname}» is not connected to a DC link")
            continue
        try:
            table = notch_table(e["params"].get("notches", DEFAULT_NOTCHES), ename)
            gp, cp = g["params"], c["params"]
            gs = Genset(engine=e, generator=g, converter=c, notches=table,
                        eta_gen=_num(gp, "efficiency", "Efficiency", gname, hi=1),
                        eta_conv=_num(cp, "efficiency", "Efficiency", cname, hi=1),
                        P_gen_W=_num(gp, "P_kW", "Rated power", gname) * 1e3,
                        P_conv_W=_num(cp, "P_kW", "Rated power", cname) * 1e3)
        except ValueError as exc:
            problems.append(str(exc))
            continue
        if not {e["id"], g["id"], c["id"]} & failed:
            out.append(gs)
    for g in graph.of_type("traction_generator"):
        if not any(nodes[i]["type"] == "diesel_engine" for i in graph.mech[g["id"]]):
            problems.append(f"Traction generator «{g.get('name') or g['id']}» is not driven by a diesel engine")
    return out, problems


def share_notch(gs: list[Genset], P_W: float, notch: int | None = None) -> tuple[int, float, float]:
    """The gensets together asked for ``P_W`` at the DC link (shared equally, same notch for all). ``notch``: a fixed
    notch, or ``None`` to follow the demand (lowest notch that covers it). Returns (notch, power given W, fuel L/h)."""
    if not gs:
        return -1, 0.0, 0.0
    n = len(gs)
    each = max(P_W, 0.0) / n
    k = gs[0].follow(each) if notch is None else min(max(int(notch), 0), gs[0].top)
    given = sum(min(each, g.P_dc(k)) for g in gs)
    fuel = sum(g.fuel_L_h(k, min(each, g.P_dc(k))) for g in gs)
    return k, given, fuel


def follow_run(gs: list[Genset], t, P_W) -> dict:
    """Gensets following the demand of a run (Diesel condition, REQ-PERF-065): at each time the lowest notch that
    covers the traction power asked at the DC link; braking power is not taken (it goes to the rheostat).
    ``t`` in s, ``P_W`` the power the train asks at the DC link (W, > 0 traction)."""
    t, P = np.asarray(t, float), np.asarray(P_W, float)
    notch, given, fuel = np.zeros(len(t), int), np.zeros(len(t)), np.zeros(len(t))
    for i, p in enumerate(P):
        notch[i], given[i], fuel[i] = share_notch(gs, p)
    return summarise(gs, t, P, notch, given, fuel)


def summarise(gs: list[Genset], t, P, notch, given, fuel_L_h) -> dict:
    """Results of the gensets along a run: series and summary (energies in kWh, fuel in L)."""
    t, P, notch, given, fuel = (np.asarray(x, float) for x in (t, P, notch, given, fuel_L_h))
    dt = np.zeros(len(t))
    if len(t) > 1:                                        # trapezoid weight of each point (s)
        dt = np.concatenate([[(t[1] - t[0]) / 2], (t[2:] - t[:-2]) / 2, [(t[-1] - t[-2]) / 2]])
    used = np.cumsum(fuel * dt / 3600.0)
    short = np.clip(P - given, 0, None)
    per = []
    if gs:
        for k in range(0, gs[0].top + 1):
            m = notch == k
            per.append({"notch": k, "time_s": float(np.sum(dt[m])), "fuel_L": float(np.sum(fuel[m] * dt[m] / 3600.0))})
    E = lambda a: float(np.sum(a * dt) / 3.6e6)
    notes = []
    if E(short) > max(0.005, 1e-3 * E(given)):           # not the rounding of the run
        notes.append(f"The gensets cannot give all the traction power asked: {E(short):.2f} kWh not supplied")
    return {"names": [g.name for g in gs], "t": t, "notch": notch, "P_dc": given, "P_asked": P, "fuel_L_h": fuel,
            "fuel_L": used,
            "summary": {"fuel_L": float(used[-1]) if len(used) else 0.0, "E_dc_kWh": E(given),
                        "E_not_supplied_kWh": E(short), "notch_max": int(notch.max()) if len(notch) else 0,
                        "P_max_kW": float(given.max() / 1e3) if len(given) else 0.0,
                        "P_rated_kW": float(sum(g.P_max_W for g in gs) / 1e3),
                        "L_per_kWh": float(used[-1] / E(given)) if len(used) and E(given) > 0 else None},
            "per_notch": per, "notes": notes}
