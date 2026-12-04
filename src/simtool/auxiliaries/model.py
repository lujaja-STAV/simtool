"""Auxiliary balance (REQ-AUX-002…029): data model and evaluation at nominal voltage.

Project section ``auxiliaries``::

    buses:      main bus sections fed by an auxiliary converter of the architecture, and sub-buses
      - {id: BUS1, name: 3×400 VAC · AUX 1, converter: aux1, voltage_V: 400, phases: 3, cars: [1, 2]}
      - {id: SOCK1, name: 230 VAC sockets, parent: BUS1, transformer: true, voltage_V: 230, phases: 1, car: 1}
    couplers:   K_AUX contactors anywhere in the network (REQ-AUX-021), by ``kind``:
      - {id: K1, name: K_AUX 1, a: BUS1, b: BUS2, car: 2}              # couple (default): between two main buses
      - {id: K2, kind: bus, bus: BUS1, between: [1, 2]}                # on a main bus, between two cars
      - {id: K3, kind: feeder, bus: SOCK1}                             # on the feeder of a sub-bus
      - {id: K4, kind: load, load: L5, car: 2}                         # on the feeder of a load or group (car optional)
    systems:    section rows of the load table, in order
    loads:      one entry per load; a group has ``group: true`` and its sub-loads point to it with ``parent``
      - {id, name, system, units: {"1": 2, "3": 2}, P_W, cos_phi, P_peak_W, location, source,
         bus: {"1": BUS1}, internal: false, above: false, to_battery: false}
      - {id, name, parent: G1, qty: 2, P_W, cos_phi, ...}            # sub-load of group G1
    modes:      converters out of service and the state of each K_AUX, set by hand
      - {id: normal, name: Normal, converters_out: [], couplers: {K1: open}}
    cases:      operating conditions
      - {id: summer, name: Summer}
    factors:    utilisation factor per combination "mode|case", per load and car (default 1)
      {"normal|summer": {L1: {"1": 0.8}}}

Units of a sub-load in a car = qty × units of its group in that car. The bus of
a load in a car is ``bus[car]`` (or its group's), else the main bus section
that runs through that car. A load internal to a converter hangs from the
converter's own section.

Feeding in a mode (REQ-AUX-024): every main bus is split into one segment per car; consecutive segments are
joined unless a K_AUX on the bus between them is open, and closed couplers join two buses. The loads of a group of
joined segments are shared equally by the converters of the group that are in service. A K_AUX has the state set
for the mode; when a mode does not set it, a coupler between buses is open and every other K_AUX is closed.
Each load and car is then:

* *fed*: it reaches at least one converter in service;
* *disconnected*: its path is cut by an open K_AUX (on purpose, e.g. load shedding): information only;
* *unfed*: its path reaches only converters out of service: a warning.

Disconnected and unfed loads are excluded from the converter loads.
Everything is evaluated at nominal voltage: S = P / cos φ, Q = √(S² − P²).
"""
from __future__ import annotations

import math
from collections import defaultdict

from ..vehicle.layout import car_names
from ..vehicle.powertrain import Graph


def _num(v, default=0.0):
    try:
        return float(v) if v not in (None, "") else float(default)
    except (TypeError, ValueError):
        return float(default)


def converters(project: dict) -> list[dict]:
    """Auxiliary converters of the architecture (read-only here, REQ-AUX-002)."""
    g = Graph.from_architecture(project.get("architecture"))
    out = []
    for n in g.of_type("aux_converter"):
        p = n["params"]
        charger = [g.nodes[i] for i in g.adj[n["id"]] if g.nodes[i]["type"] == "battery_charger"]
        out.append({"id": n["id"], "name": n["name"], "car": int(_num(p.get("car"), 1)),
                    "S_VA": _num(p.get("S_kVA")) * 1e3, "P_W": _num(p.get("P_max_kW")) * 1e3,
                    "cos_phi": _num(p.get("cos_phi"), 0.85), "U_V": _num(p.get("U_out_V"), 400),
                    "chargers": [{"id": c["id"], "name": c["name"], "P_W": _num(c["params"].get("P_kW")) * 1e3} for c in charger]})
    return out


def combinations(aux: dict) -> list[tuple[dict, dict]]:
    return [(m, c) for m in aux.get("modes") or [] for c in aux.get("cases") or []]


def combo_key(mode_id: str, case_id: str) -> str:
    return f"{mode_id}|{case_id}"


def _bus_index(aux):
    return {b["id"]: b for b in aux.get("buses") or []}


def root_bus(aux: dict, bus_id: str) -> dict | None:
    buses = _bus_index(aux)
    b = buses.get(bus_id)
    seen = set()
    while b is not None and b.get("parent") and b["id"] not in seen:
        seen.add(b["id"])
        b = buses.get(b["parent"])
    return b


def default_bus(aux: dict, car: int) -> str | None:
    for b in aux.get("buses") or []:
        if b.get("converter") and car in [int(c) for c in b.get("cars") or []]:
            return b["id"]
    return None


def leaves(aux: dict) -> list[dict]:
    """Loads that consume power (not the groups)."""
    return [l for l in aux.get("loads") or [] if not l.get("group")]


def units(aux: dict, load: dict, car: int) -> float:
    if load.get("parent"):
        g = next((x for x in aux.get("loads") or [] if x.get("id") == load["parent"]), None)
        gu = _num(((g or {}).get("units") or {}).get(str(car)))
        return _num(load.get("qty"), 1) * gu
    return _num((load.get("units") or {}).get(str(car)))


def bus_of(aux: dict, load: dict, car: int, conv_bus: dict) -> str | None:
    if load.get("internal") and load.get("converter"):
        return conv_bus.get(load["converter"])
    b = (load.get("bus") or {}).get(str(car))
    if not b and load.get("parent"):
        g = next((x for x in aux.get("loads") or [] if x.get("id") == load["parent"]), None)
        b = ((g or {}).get("bus") or {}).get(str(car))
    return b or default_bus(aux, car)


def factor(aux: dict, mode_id: str, case_id: str, load_id: str, car: int) -> float:
    f = aux.get("factors") or {}
    for key in (combo_key(mode_id, case_id), combo_key(((aux.get("modes") or [{}])[0]).get("id", ""), case_id)):
        v = ((f.get(key) or {}).get(load_id) or {}).get(str(car))
        if v not in (None, ""):
            return _num(v, 1.0)
    return 1.0


def unit_power(load: dict) -> tuple[float, float, float, float]:
    """(P, cos φ, S, Q) of one unit at nominal voltage."""
    P = _num(load.get("P_W"))
    c = min(max(_num(load.get("cos_phi"), 1.0), 1e-3), 1.0)
    S = P / c
    return P, c, S, math.sqrt(max(S * S - P * P, 0.0))


def coupler_kind(k: dict) -> str:
    return k.get("kind") or ("couple" if k.get("a") and k.get("b") else "bus")


def coupler_closed(mode: dict, k: dict) -> bool:
    """State of a K_AUX in a mode; when not set, a coupler between buses is open and any other K_AUX closed."""
    v = (mode.get("couplers") or {}).get(k["id"])
    if v in (None, ""):
        return coupler_kind(k) != "couple"
    return str(v).lower() == "closed"


def _cars(b: dict) -> list[int]:
    return sorted({int(_num(c, 1)) for c in b.get("cars") or []}) or [int(_num(b.get("car"), 1))]


def _near(cars: list[int], car) -> int:
    car = int(_num(car, cars[0]))
    return min(cars, key=lambda c: (abs(c - car), c))


def segments(project: dict, mode: dict) -> dict:
    """Segment "BUS@car" of every main bus → {"feeders": converters in service, "converters": every converter of
    its group (in service or not)} in the mode."""
    aux = project.get("auxiliaries") or {}
    convs = {c["id"]: c for c in converters(project)}
    out_ = set(mode.get("converters_out") or [])
    mains = [b for b in aux.get("buses") or [] if b.get("converter")]
    adj = defaultdict(set)
    cut = set()
    for k in aux.get("couplers") or []:
        if coupler_kind(k) == "bus" and not coupler_closed(mode, k):
            pair = sorted(int(_num(c)) for c in (k.get("between") or [])[:2])
            if len(pair) == 2:
                cut.add((k.get("bus"), pair[0], pair[1]))
    for b in mains:
        cs = _cars(b)
        for c1, c2 in zip(cs, cs[1:]):
            if not any(bus == b["id"] and lo <= c1 and c2 <= hi for bus, lo, hi in cut):
                adj[f"{b['id']}@{c1}"].add(f"{b['id']}@{c2}")
                adj[f"{b['id']}@{c2}"].add(f"{b['id']}@{c1}")
    idx = _bus_index(aux)
    for k in aux.get("couplers") or []:
        if coupler_kind(k) == "couple" and coupler_closed(mode, k) and k.get("a") in idx and k.get("b") in idx:
            a = f"{k['a']}@{_near(_cars(idx[k['a']]), k.get('car'))}"
            b = f"{k['b']}@{_near(_cars(idx[k['b']]), k.get('car'))}"
            adj[a].add(b)
            adj[b].add(a)
    src = defaultdict(set)
    for b in mains:
        c = convs.get(b["converter"])
        if c:
            src[f"{b['id']}@{_near(_cars(b), c['car'])}"].add(c["id"])
    res, seen = {}, set()
    for b in mains:
        for car in _cars(b):
            s0 = f"{b['id']}@{car}"
            if s0 in seen:
                continue
            comp, stack = [], [s0]
            seen.add(s0)
            while stack:
                x = stack.pop()
                comp.append(x)
                for y in adj[x]:
                    if y not in seen:
                        seen.add(y)
                        stack.append(y)
            allc = sorted({c for x in comp for c in src[x]})
            alive = [c for c in allc if c not in out_]
            for x in comp:
                res[x] = {"feeders": alive, "converters": allc}
    return res


def feeding(project: dict, mode: dict) -> dict:
    """Main bus id → converter ids feeding it in the mode ([] = unfed), the union over its segments."""
    aux = project.get("auxiliaries") or {}
    seg = segments(project, mode)
    return {b["id"]: sorted({c for car in _cars(b) for c in seg.get(f"{b['id']}@{car}", {}).get("feeders", [])})
            for b in aux.get("buses") or [] if b.get("converter")}


def segment_of(aux: dict, bus_id: str, car: int) -> str | None:
    """Main bus segment a bus (or sub-bus) hangs from in a car."""
    idx = _bus_index(aux)
    b, seen = idx.get(bus_id), set()
    while b is not None and b.get("parent") and b["id"] not in seen:
        seen.add(b["id"])
        if b.get("car"):
            car = int(_num(b["car"], car))
        b = idx.get(b["parent"])
    if b is None:
        return None
    return f"{b['id']}@{_near(_cars(b), car)}"


def open_switch(aux: dict, mode: dict, load: dict, car: int, bus_id: str | None) -> dict | None:
    """The open K_AUX (on a sub-bus feeder or on the feeder of the load or of its group) that cuts this load."""
    idx = _bus_index(aux)
    chain, b, seen = set(), idx.get(bus_id), set()
    while b is not None and b.get("parent") and b["id"] not in seen:
        seen.add(b["id"])
        chain.add(b["id"])
        b = idx.get(b["parent"])
    ids = {load.get("id"), load.get("parent")} - {None}
    for k in aux.get("couplers") or []:
        kind = coupler_kind(k)
        if coupler_closed(mode, k):
            continue
        if kind == "feeder" and k.get("bus") in chain:
            return k
        if kind == "load" and k.get("load") in ids and (k.get("car") in (None, "") or int(_num(k["car"])) == car):
            return k
    return None


def evaluate(project: dict, mode: dict, case: dict) -> dict:
    """Load table and converter loads for one mode × case combination."""
    aux = project.get("auxiliaries") or {}
    convs = converters(project)
    cmap = {c["id"]: c for c in convs}
    conv_bus = {b["converter"]: b["id"] for b in aux.get("buses") or [] if b.get("converter")}
    ncar = len(car_names((project.get("vehicle") or {}).get("layout")))
    cars = list(range(1, ncar + 1))
    seg = segments(project, mode)
    feed = feeding(project, mode)
    load_conv = defaultdict(lambda: [0.0, 0.0])            # converter → [P, Q]
    load_bus = defaultdict(lambda: [0.0, 0.0])
    rows, unfed, disconnected = [], [], []
    for l in leaves(aux):
        P1, c1, S1, Q1 = unit_power(l)
        per_car = []
        Pt = Qt = 0.0
        for car in cars:
            n = units(aux, l, car)
            if l.get("internal") and l.get("converter") in (mode.get("converters_out") or []):
                n = 0                                 # the fans of a converter out of service do not run
            if n <= 0:
                per_car.append({"car": car, "units": 0, "network": None, "factor": None})
                continue
            f = factor(aux, mode["id"], case["id"], l["id"], car)
            bid = bus_of(aux, l, car, conv_bus)
            sg = seg.get(segment_of(aux, bid, car)) if bid else None
            k_open = open_switch(aux, mode, l, car, bid) if bid else None
            feeders = [] if k_open else (sg or {}).get("feeders", [])
            P, Q = n * P1 * f, n * Q1 * f
            if bid and feeders:
                load_bus[bid][0] += P
                load_bus[bid][1] += Q
            if k_open or (bid and sg is not None and not sg["converters"]):
                k = k_open or next((x for x in aux.get("couplers") or [] if coupler_kind(x) == "bus"
                                    and not coupler_closed(mode, x)), {})
                net = "disconnected"
                disconnected.append({"load": l["name"], "car": car, "coupler": k.get("name") or k.get("id") or ""})
            elif feeders:
                for cid in feeders:
                    load_conv[cid][0] += P / len(feeders)
                    load_conv[cid][1] += Q / len(feeders)
                net = " + ".join(cmap[c]["name"] for c in feeders)
                Pt += P
                Qt += Q
            else:
                net = "unfed"
                if P > 0 or not bid:
                    unfed.append({"load": l["name"], "car": car, "bus": bid,
                                  "reason": "no bus in this car" if not bid else
                                  "it reaches only converters out of service"})
            per_car.append({"car": car, "units": n, "network": net, "factor": f, "bus": bid})
        rows.append({"id": l["id"], "name": l["name"], "parent": l.get("parent"), "system": l.get("system") or "",
                     "P_W": P1, "cos_phi": c1, "S_VA": S1, "Q_var": Q1, "source": l.get("source") or "",
                     "cars": per_car, "P_total_W": Pt, "Q_total_var": Qt})
    res_conv = []
    out_ = set(mode.get("converters_out") or [])
    # converters in parallel: closed K_AUX join two or more in-service converters (allowed, with a warning; AUX-030)
    parallel = sorted({tuple(v["feeders"]) for v in seg.values() if len(v["feeders"]) > 1})
    for c in convs:
        P, Q = load_conv.get(c["id"], (0.0, 0.0))
        S = math.hypot(P, Q)
        cos = P / S if S > 0 else 1.0
        u_S = S / c["S_VA"] if c["S_VA"] > 0 else None
        u_P = P / c["P_W"] if c["P_W"] > 0 else None
        util = max(x for x in (u_S, u_P, 0.0) if x is not None)
        warn = []
        if c["id"] in out_:
            warn.append("out of service")
        if u_S is not None and u_S > 1:
            warn.append(f"apparent power exceeds the rating ({S / 1e3:.1f} > {c['S_VA'] / 1e3:.1f} kVA)")
        if u_P is not None and u_P > 1:
            warn.append(f"active power exceeds the maximum ({P / 1e3:.1f} > {c['P_W'] / 1e3:.1f} kW)")
        if S > 0 and cos < c["cos_phi"] - 1e-9:
            warn.append(f"load cos φ {cos:.2f} below the rated {c['cos_phi']:.2f}")
        for grp in parallel:
            if c["id"] in grp:
                others = [cmap[x]["name"] for x in grp if x != c["id"]]
                warn.append(f"in parallel with {', '.join(others)} (closed K_AUX)")
        res_conv.append({"id": c["id"], "name": c["name"], "P_W": P, "Q_var": Q, "S_VA": S, "cos_phi": cos,
                         "S_rated_VA": c["S_VA"], "P_rated_W": c["P_W"], "cos_rated": c["cos_phi"],
                         "utilisation": util, "margin_pct": (1 - util) * 100, "out": c["id"] in out_,
                         "pass": c["id"] in out_ or (util <= 1 + 1e-9 and not (S > 0 and cos < c["cos_phi"] - 1e-9)),
                         "warnings": warn})
    buses = [{"id": b["id"], "name": b.get("name", b["id"]), "P_W": load_bus[b["id"]][0], "Q_var": load_bus[b["id"]][1],
              "S_VA": math.hypot(*load_bus[b["id"]])} for b in aux.get("buses") or []]
    return {"mode": mode, "case": case, "rows": rows, "converters": res_conv, "buses": buses, "unfed": unfed,
            "disconnected": disconnected, "feeding": feed,
            "segments": {k: v["feeders"] for k, v in seg.items()}, "cars": cars,
            "parallel": [[cmap[x]["name"] for x in grp] for grp in parallel]}


def evaluate_all(project: dict) -> list[dict]:
    aux = project.get("auxiliaries") or {}
    return [evaluate(project, m, c) for m, c in combinations(aux)]


def validate(project: dict) -> list[str]:
    """Problems in the auxiliary data (shown in the UI, never blocking)."""
    aux = project.get("auxiliaries") or {}
    msgs = []
    convs = {c["id"] for c in converters(project)}
    ids = [b["id"] for b in aux.get("buses") or []]
    if len(ids) != len(set(ids)):
        msgs.append("Repeated bus ids")
    for b in aux.get("buses") or []:
        if b.get("converter") and b["converter"] not in convs:
            msgs.append(f"Bus {b.get('name', b['id'])}: auxiliary converter {b['converter']} is not in the architecture")
        if not b.get("converter") and b.get("parent") not in ids:
            msgs.append(f"Bus {b.get('name', b['id'])}: it needs a converter or a parent bus")
    lids0 = {l["id"] for l in aux.get("loads") or []}
    for k in aux.get("couplers") or []:
        nm, kind = k.get("name", k.get("id")), coupler_kind(k)
        if kind == "couple" and (k.get("a") not in ids or k.get("b") not in ids):
            msgs.append(f"{nm}: it must join two buses")
        elif kind == "bus":
            b = _bus_index(aux).get(k.get("bus"))
            pair = [int(_num(c)) for c in (k.get("between") or [])[:2]]
            if not b or not b.get("converter"):
                msgs.append(f"{nm}: choose the main bus it sits on")
            elif len(pair) != 2 or not set(pair) <= set(_cars(b)):
                msgs.append(f"{nm}: choose two cars of {b.get('name', b['id'])} it sits between")
        elif kind == "feeder" and (k.get("bus") not in ids or not (_bus_index(aux).get(k.get("bus")) or {}).get("parent")):
            msgs.append(f"{nm}: choose the sub-bus whose feeder it switches")
        elif kind == "load" and k.get("load") not in lids0:
            msgs.append(f"{nm}: choose the load or group whose feeder it switches")
    lids = {l["id"] for l in aux.get("loads") or []}
    for l in aux.get("loads") or []:
        if l.get("parent") and l["parent"] not in lids:
            msgs.append(f"Load {l.get('name')}: its group {l['parent']} does not exist")
    for c in convs:
        if not any(b.get("converter") == c for b in aux.get("buses") or []):
            msgs.append(f"Auxiliary converter {c} feeds no bus: add its bus section")
    return msgs
