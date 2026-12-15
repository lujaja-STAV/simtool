"""Automatic layout of the power architecture, top to bottom and by car (REQ-ARCH-014…016).

Levels from the line to the wheel: pantograph, breaker, line filter, DC link,
converters, motors, gearboxes, wheelsets, friction brakes. Each component goes
in the column of its car (the first car on the right, REQ-VEH-099): from its own ``car`` parameter, or from what it is
connected to (a motor from the axle of its wheelset, a motor converter from its
motors, a friction brake from its bogie); components without a car go to the
car of the first pantograph. The motor chains (motor, gearbox, wheelset) are
aligned in one column per axle, and each motor converter is centred over its
motors. The car columns are stored in ``architecture.cars`` for the editor.
"""
from __future__ import annotations

from collections import defaultdict

LEVEL = {"pantograph": 0, "transformer": 1, "lv_distribution": 6, "line_filter": 2, "line_converter": 2, "dc_link": 3,
         "traction_inverter": 4, "brake_chopper": 4, "aux_converter": 4, "esc": 4, "traction_battery": 5,
         "traction_motor": 5, "brake_resistor": 5, "battery_charger": 5, "gearbox": 6, "battery": 6,
         "wheelset": 7, "friction_brake": 8,
         # diesel genset under the DC link, feeding it upwards (REQ-VEH-055…057)
         "generator_converter": 4, "traction_generator": 5, "diesel_engine": 6}
W, H, SLOT, ROW, GAP, TOP = 168, 60, 196, 104, 56, 60


def _int(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def node_cars(project: dict) -> dict:
    """Car (1-based) of every architecture component: given, from its axle or bogie, from its motors, or from the
    components it is connected to (REQ-VEH-016); the same rule as the drawing."""
    from ..vehicle.layout import car_names
    arch = project.get("architecture") or {}
    nodes = {n["id"]: n for n in arch.get("nodes") or []}
    names = car_names((project.get("vehicle") or {}).get("layout")) or ["Car 1"]
    ncar = len(names)
    adj = defaultdict(set)
    for l in arch.get("links") or []:
        a, b = l["from"]["node"], l["to"]["node"]
        if a in nodes and b in nodes:
            adj[a].add(b)
            adj[b].add(a)
    def raw_car(n):
        p = n.get("params") or {}
        c = _int(p.get("car"))
        if n["type"] == "wheelset" and p.get("axle"):
            c = _int(str(p["axle"]).split(".")[0])
        if n["type"] == "friction_brake" and p.get("bogie"):
            c = _int(str(p["bogie"]).split(".")[0])
        return c if c and 1 <= c <= ncar else None

    car = {i: raw_car(n) for i, n in nodes.items()}
    axle = {}

    def chain(start):                      # mechanical chain of a motor
        seen, stack = {start}, [start]
        while stack:
            for nb in adj[stack.pop()]:
                if nb not in seen and nodes[nb]["type"] in ("gearbox", "wheelset"):
                    seen.add(nb)
                    stack.append(nb)
        return seen

    chains = {}
    for i, n in nodes.items():
        if n["type"] == "traction_motor":
            ch = chain(i)
            chains[i] = ch
            ws = next((nodes[x] for x in ch if nodes[x]["type"] == "wheelset"), None)
            ax = str((ws or {}).get("params", {}).get("axle") or "")
            axle[i] = ax
            c = _int(ax.split(".")[0]) if ax else None
            for x in ch:
                if c and 1 <= c <= ncar:
                    car[x] = c
    for i, n in nodes.items():
        if n["type"] == "traction_inverter" and car[i] is None:
            cs = [car[m] for m in adj[i] if nodes[m]["type"] == "traction_motor" and car[m]]
            car[i] = cs[0] if cs else None
    for _ in range(3):                     # take the car of a connected component that has one
        for i, n in nodes.items():
            if car[i] is None and n["type"] not in ("line_filter", "dc_link"):
                nb = [car[x] for x in adj[i] if car[x] and nodes[x]["type"] not in ("dc_link",)]
                if nb:
                    car[i] = nb[0]
    pant = next((car[i] for i, n in nodes.items() if n["type"] == "pantograph" and car[i]), None) or (ncar + 1) // 2
    for i in nodes:
        if car[i] is None:
            car[i] = pant

    return car


def arrange(project: dict) -> dict:
    """Sets x, y of every architecture node and the car columns; returns the architecture."""
    from ..vehicle.layout import car_names
    arch = project.setdefault("architecture", {"nodes": [], "links": []})
    nodes = {n["id"]: n for n in arch.get("nodes") or []}
    names = car_names((project.get("vehicle") or {}).get("layout")) or ["Car 1"]
    ncar = len(names)
    adj = defaultdict(set)
    for l in arch.get("links") or []:
        a, b = l["from"]["node"], l["to"]["node"]
        if a in nodes and b in nodes:
            adj[a].add(b)
            adj[b].add(a)

    def raw_car(n):
        p = n.get("params") or {}
        c = _int(p.get("car"))
        if n["type"] == "wheelset" and p.get("axle"):
            c = _int(str(p["axle"]).split(".")[0])
        if n["type"] == "friction_brake" and p.get("bogie"):
            c = _int(str(p["bogie"]).split(".")[0])
        return c if c and 1 <= c <= ncar else None

    car = {i: raw_car(n) for i, n in nodes.items()}
    axle = {}

    def chain(start):                      # mechanical chain of a motor
        seen, stack = {start}, [start]
        while stack:
            for nb in adj[stack.pop()]:
                if nb not in seen and nodes[nb]["type"] in ("gearbox", "wheelset"):
                    seen.add(nb)
                    stack.append(nb)
        return seen

    chains = {}
    for i, n in nodes.items():
        if n["type"] == "traction_motor":
            ch = chain(i)
            chains[i] = ch
            ws = next((nodes[x] for x in ch if nodes[x]["type"] == "wheelset"), None)
            ax = str((ws or {}).get("params", {}).get("axle") or "")
            axle[i] = ax
            c = _int(ax.split(".")[0]) if ax else None
            for x in ch:
                if c and 1 <= c <= ncar:
                    car[x] = c
    for i, n in nodes.items():
        if n["type"] == "traction_inverter" and car[i] is None:
            cs = [car[m] for m in adj[i] if nodes[m]["type"] == "traction_motor" and car[m]]
            car[i] = cs[0] if cs else None
    for _ in range(3):                     # take the car of a connected component that has one
        for i, n in nodes.items():
            if car[i] is None and n["type"] not in ("line_filter", "dc_link"):
                nb = [car[x] for x in adj[i] if car[x] and nodes[x]["type"] not in ("dc_link",)]
                if nb:
                    car[i] = nb[0]
    pant = next((car[i] for i, n in nodes.items() if n["type"] == "pantograph" and car[i]), None) or (ncar + 1) // 2
    for i in nodes:                        # part of the network: the car of the pantograph; alone: no car (REQ-VEH-037)
        if car[i] is None:
            car[i] = pant if adj[i] else 0

    # slots per car and level
    by = defaultdict(list)
    for i, n in nodes.items():
        by[(car[i], LEVEL.get(n["type"], 4))].append(i)
    motor_order = lambda i: (axle.get(i) or "~", nodes[i]["name"])
    width = {}
    no_car = any(c == 0 for c in car.values())
    for c in range(0 if no_car else 1, ncar + 1):
        motors = sorted([i for i in by[(c, 5)] if nodes[i]["type"] == "traction_motor"], key=motor_order)
        others = {lv: [i for i in by[(c, lv)] if nodes[i]["type"] not in ("traction_motor", "gearbox", "wheelset", "traction_inverter")]
                  for lv in range(9)}
        n_slots = max([len(motors) + len(others[lv]) for lv in (4, 5, 6, 7)] +
                      [len(others[lv]) for lv in (0, 1, 2, 3, 8)] + [1])
        width[c] = n_slots
    x0, cols = 40, []
    # the first car (first row of the layout) on the right (REQ-VEH-099); components with no car: a marked column
    # at the right end
    for c in list(range(ncar, 0, -1)) + ([0] if no_car else []):
        cols.append({"car": c, "name": names[c - 1] if c else "No car", "x0": x0 - GAP / 2, "x1": x0 + width[c] * SLOT - (SLOT - W) + GAP / 2})
        x0 += width[c] * SLOT + GAP + (GAP if c == 1 and no_car else 0)
    for col in cols:
        c, base = col["car"], col["x0"] + GAP / 2
        # motor chains in axle order from the right, like the vehicle (REQ-VEH-099)
        motors = sorted([i for i in by[(c, 5)] if nodes[i]["type"] == "traction_motor"], key=motor_order, reverse=True)
        mx = {}
        for k, m in enumerate(motors):
            mx[m] = base + k * SLOT
            for x in chains.get(m, ()):
                lv = LEVEL[nodes[x]["type"]]
                nodes[x]["x"], nodes[x]["y"] = mx[m], TOP + lv * ROW
        used = defaultdict(set)
        for m, x in mx.items():
            used[5].add(x)
            used[6].add(x)
            used[7].add(x)
        for i in sorted([i for i in nodes if car[i] == c and nodes[i]["type"] == "traction_inverter"], key=lambda i: nodes[i]["name"]):
            ms = [mx[m] for m in adj[i] if m in mx]
            x = sum(ms) / len(ms) if ms else base
            nodes[i]["x"], nodes[i]["y"] = x, TOP + 4 * ROW
            used[4].add(x)
        for lv in range(9):
            free = [i for i in by[(c, lv)] if nodes[i]["type"] not in ("traction_motor", "gearbox", "wheelset", "traction_inverter")
                    and i not in {x for ch in chains.values() for x in ch}]
            slot = len(motors) if lv in (4, 5, 6, 7) else 0
            for i in sorted(free, key=lambda i: nodes[i]["name"]):
                while any(abs(base + slot * SLOT - u) < W for u in used[lv]):
                    slot += 1
                x = base + slot * SLOT
                nodes[i]["x"], nodes[i]["y"] = x, TOP + lv * ROW
                used[lv].add(x)
                slot += 1
    for n in nodes.values():
        n["x"], n["y"] = round(float(n.get("x", 0)) / 4) * 4, round(float(n.get("y", 0)))
    arch["orientation"] = "vertical"
    arch["cars"] = cols
    return arch
