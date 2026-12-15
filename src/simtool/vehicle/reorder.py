"""Order of the cars (REQ-VEH-099): move a car up or down, or turn the whole vehicle round.

The cars are numbered by their row (1 = first row = the car drawn on the right). Moving cars changes the
numbers and the identifiers ``car.bogie.axle`` / ``car.bogie``, so every reference to them is rewritten:
the vehicle (layout, axle masses), the power architecture (car, axle and bogie parameters, component names
that end in an identifier, bogie names, car columns with their components) and the auxiliaries (cars of the
buses, K_AUX, units, buses and factors of each load per car).

``reorder(project, order)`` takes ``order`` = the old 0-based rows in their new order. In an articulated
vehicle (shared bogies) only the full reversal is possible: each shared bogie then moves to the car that now
comes first, so every joint stays between the same two cars.
"""
from __future__ import annotations

import copy

from ..core.library import arch_type


class OrderError(ValueError):
    pass


def _maps_permutation(cars: list[dict], order: list[int]):
    """Car, bogie and axle maps (old id → new id) for a plain permutation (no shared bogies)."""
    new_of = {old + 1: new + 1 for new, old in enumerate(order)}
    bogie, axle = {}, {}
    for old, car in enumerate(cars, start=1):
        for b, n in enumerate(car.get("bogies") or [], start=1):
            bogie[f"{old}.{b}"] = f"{new_of[old]}.{b}"
            for a in range(1, int(n) + 1):
                axle[f"{old}.{b}.{a}"] = f"{new_of[old]}.{b}.{a}"
    return new_of, bogie, axle, [copy.deepcopy(cars[o]) for o in order]


def _maps_reverse(cars: list[dict]):
    """The same for the whole vehicle turned round: bogies and axles of each car mirrored, and each shared bogie
    given to the car that now comes first."""
    n = len(cars)
    new_of = {old: n + 1 - old for old in range(1, n + 1)}
    shared = [bool(c.get("shared_next")) and bool(c.get("bogies")) and i < n - 1 for i, c in enumerate(cars)]
    new_cars, bogie, axle = [], {}, {}
    for old in range(n, 0, -1):                       # new row k = old car n + 1 - k
        c = cars[old - 1]
        bl = list(c.get("bogies") or [])
        own = list(range(1, len(bl) + 1))
        if shared[old - 1]:
            own = own[:-1]                            # its last bogie goes to the next car (which now comes first)
        seq = [(old, b) for b in reversed(own)]
        if old >= 2 and shared[old - 2]:
            seq.append((old - 1, len(cars[old - 2]["bogies"])))   # the bogie shared with the previous car is now its last
        nc = copy.deepcopy(c)
        nc["bogies"] = [int(cars[oc - 1]["bogies"][ob - 1]) for oc, ob in seq]
        nc.pop("shared_next", None)
        if old >= 2 and shared[old - 2]:
            nc["shared_next"] = True
        k = new_of[old]
        for nb, (oc, ob) in enumerate(seq, start=1):
            bogie[f"{oc}.{ob}"] = f"{k}.{nb}"
            na = int(cars[oc - 1]["bogies"][ob - 1])
            for a in range(1, na + 1):
                axle[f"{oc}.{ob}.{a}"] = f"{k}.{nb}.{na + 1 - a}"
        new_cars.append(nc)
    return new_of, bogie, axle, new_cars


def _int(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def reorder(project: dict, order: list[int]) -> dict:
    """A copy of the project with the cars in the new order (see the module docstring)."""
    p = copy.deepcopy(project)
    veh = p.setdefault("vehicle", {})
    cars = (veh.get("layout") or {}).get("cars") or []
    n = len(cars)
    order = [int(x) for x in order]
    if sorted(order) != list(range(n)):
        raise OrderError(f"The new order must list each of the {n} cars once")
    if order == list(range(n)):
        return p
    articulated = any(c.get("shared_next") for c in cars[:-1])
    if order == list(range(n - 1, -1, -1)):
        new_of, bmap, amap, new_cars = _maps_reverse(cars)
    elif articulated:
        raise OrderError("The cars share bogies (articulated vehicle): one car cannot be moved alone; "
                         "use «Reverse order» to turn the whole vehicle round")
    else:
        new_of, bmap, amap, new_cars = _maps_permutation(cars, order)
    veh["layout"]["cars"] = new_cars

    car = lambda v: new_of.get(_int(v)) if _int(v) is not None else None
    # vehicle: axle masses
    if isinstance(veh.get("axles"), dict):
        veh["axles"] = {amap.get(k, k): v for k, v in veh["axles"].items()}

    # power architecture
    arch = p.get("architecture") or {}
    for nd in arch.get("nodes") or []:
        t = arch_type(nd.get("type", "")) or {"params": []}
        prm = nd.get("params") or {}
        for d in t["params"]:
            kind, key = d.get("kind"), d.get("key")
            if kind not in ("car", "axle", "bogie") or prm.get(key) in (None, ""):
                continue
            old = str(prm[key]).strip()
            if kind == "car":
                c = car(old)
                if c is None:
                    continue
                new = c if isinstance(prm[key], (int, float)) else str(c)
            else:
                new = (amap if kind == "axle" else bmap).get(old)
                if new is None:
                    continue
            prm[key] = new
            if kind != "car" and str(nd.get("name", "")).endswith(" " + old):
                nd["name"] = nd["name"][: -len(old)] + str(new)        # «Axle 3.1.1» → «Axle 1.1.1»
    if isinstance(arch.get("bogie_names"), dict):
        arch["bogie_names"] = {bmap.get(k, k): v for k, v in arch["bogie_names"].items()}
    _move_columns(arch, new_of, new_cars)

    # auxiliaries
    aux = p.get("auxiliaries") or {}
    rekey = lambda d: {str(new_of.get(_int(k), k)) if _int(k) is not None else k: v for k, v in d.items()}
    for b in aux.get("buses") or []:
        if b.get("cars"):
            b["cars"] = sorted(car(c) or c for c in b["cars"])
        if b.get("car") not in (None, "") and car(b["car"]) is not None:
            b["car"] = car(b["car"])
    for k in aux.get("couplers") or []:
        if k.get("car") not in (None, "") and car(k["car"]) is not None:
            k["car"] = car(k["car"])
        if k.get("between"):
            k["between"] = sorted(car(c) or c for c in k["between"])
    for ld in aux.get("loads") or []:
        for key in ("units", "bus"):
            if isinstance(ld.get(key), dict):
                ld[key] = rekey(ld[key])
    for combo in (aux.get("factors") or {}).values():
        for lid, per in list((combo or {}).items()):
            if isinstance(per, dict):
                combo[lid] = rekey(per)
    return p


def _move_columns(arch: dict, new_of: dict, new_cars: list[dict]) -> None:
    """Car columns of the architecture drawing in the new order (first row on the right), each with its
    components and its width; the «No car» column stays at the right end."""
    cols = arch.get("cars") or []
    if not cols:
        return
    nodes = arch.get("nodes") or []
    W = 168
    home = {}
    for nd in nodes:                                   # the column a component is drawn in
        cx = float(nd.get("x", 0)) + W / 2
        home[id(nd)] = next((c for c in cols if float(c["x0"]) <= cx < float(c["x1"])), None)
    gap = 56.0
    if len(cols) > 1:
        s = sorted(cols, key=lambda c: float(c["x0"]))
        gap = max(0.0, float(s[1]["x0"]) - float(s[0]["x1"]))
    by_new = {}
    for c in cols:
        old = _int(c.get("car"))
        if old:
            by_new[new_of.get(old, old)] = c
    seq = [by_new[k] for k in range(len(new_cars), 0, -1) if k in by_new] + [c for c in cols if not _int(c.get("car"))]
    cursor = min(float(c["x0"]) for c in cols)
    shift, out = {}, []
    for c in seq:
        w = float(c["x1"]) - float(c["x0"])
        shift[id(c)] = cursor - float(c["x0"])
        k = _int(c.get("car"))
        nc = {**c, "x0": cursor, "x1": cursor + w}
        if k:
            nc["car"] = new_of.get(k, k)
            nc["name"] = str(new_cars[nc["car"] - 1].get("name") or f"Car {nc['car']}")
        out.append(nc)
        cursor += w + gap
    for nd in nodes:
        c = home[id(nd)]
        if c is not None and shift.get(id(c)):
            nd["x"] = round(float(nd.get("x", 0)) + shift[id(c)])
    arch["cars"] = out
