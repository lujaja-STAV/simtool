"""Quick build of a typical power architecture from the layout (REQ-VEH-063).

From a few choices (supply, motored bogies, converters per bogie / motor / car, traction units, brake chopper,
auxiliary converters, friction brakes) it writes a complete, connected architecture with the generic defaults of
each component type, every component in its car, identical components grouped (REQ-VEH-036), and arranged by car
(REQ-VEH-017).

Options (all optional)::

    supply: dc | ac                       # DC line: pantograph → line filter → DC link
                                          # AC line: pantograph → main transformer → line converter → DC link
    U_line_V: 750
    motored_bogies: ["1.1", "3.1"]        # default: the bogies of the end cars (all of them with one car)
    converters: per_bogie | per_motor | per_car
    units: vehicle | per_car              # one traction unit (filter/converter + DC link) or one per motored car
    brake_chopper: true                   # brake chopper + resistor per traction unit
    aux: none | vehicle | per_unit        # auxiliary converters
    friction: true                        # friction brake on every bogie
"""
from __future__ import annotations

import copy

from ..core.arrange import arrange
from ..core.library import arch_type, defaults
from .layout import axles_of, bogies_of


def default_motored(layout: dict) -> list[str]:
    """Bogies of the end cars (every bogie when the vehicle has one car)."""
    cars = (layout or {}).get("cars") or []
    ends = {1, len(cars)} if cars else set()
    return [b for b in bogies_of(layout) if int(b.split(".")[0]) in ends]


class _Builder:
    def __init__(self):
        self.nodes: list[dict] = []
        self.links: list[dict] = []
        self.count: dict[str, int] = {}

    def node(self, type_: str, name: str | None = None, same: str | None = None, **params) -> dict:
        t = arch_type(type_)
        self.count[type_] = self.count.get(type_, 0) + 1
        k = self.count[type_]
        p = copy.deepcopy(defaults(type_))
        p.update({key: v for key, v in params.items() if v is not None})
        n = {"id": f"{_PREFIX[type_]}{k}", "type": type_, "name": name or f"{t['label']} {k}", "x": 0, "y": 0,
             "tags": [], "params": p}
        if same:
            n["same"] = same
        self.nodes.append(n)
        return n

    def link(self, a: dict, pa: str, b: dict, pb: str) -> None:
        self.links.append({"id": f"l{len(self.links) + 1}", "from": {"node": a["id"], "port": pa},
                           "to": {"node": b["id"], "port": pb}})


_PREFIX = {"pantograph": "pt", "line_filter": "lf", "transformer": "tr", "line_converter": "lc", "dc_link": "dc",
           "traction_inverter": "inv", "traction_motor": "m", "gearbox": "gb", "wheelset": "ws",
           "brake_chopper": "bch", "brake_resistor": "br", "aux_converter": "aux", "friction_brake": "fb"}


def _same(b: _Builder, type_: str) -> None:
    """Every component of this type in one group of identical components, when there are two or more."""
    ns = [n for n in b.nodes if n["type"] == type_]
    if len(ns) > 1:
        for n in ns:
            n["same"] = f"{arch_type(type_)['label']} type 1"


def build(project: dict, options: dict | None = None) -> dict:
    """The architecture for these options (a new dictionary; the project is not changed)."""
    o = dict(options or {})
    layout = project["vehicle"]["layout"]
    cars = layout.get("cars") or []
    if not cars:
        raise ValueError("The layout has no cars: describe the cars, bogies and axles first")
    supply = o.get("supply") or "dc"
    if supply not in ("dc", "ac"):
        raise ValueError(f"Unknown supply «{supply}»: dc or ac")
    conv = o.get("converters") or "per_bogie"
    if conv not in ("per_bogie", "per_motor", "per_car"):
        raise ValueError(f"Unknown converter arrangement «{conv}»")
    units = o.get("units") or "vehicle"
    if units not in ("vehicle", "per_car"):
        raise ValueError(f"Unknown traction units «{units}»")
    aux = o.get("aux") or "vehicle"
    if aux not in ("none", "vehicle", "per_unit"):
        raise ValueError(f"Unknown auxiliary converters «{aux}»")
    all_bogies = bogies_of(layout)
    motored = [str(x) for x in (o["motored_bogies"] if o.get("motored_bogies") is not None else default_motored(layout))]
    bad = [x for x in motored if x not in all_bogies]
    if bad:
        raise ValueError(f"Bogie {', '.join(bad)} is not in the layout")
    if not motored:
        raise ValueError("Tick at least one motored bogie")
    motored = [x for x in all_bogies if x in motored]                 # in layout order
    axles = [a for a in axles_of(layout) if a.bogie_id in motored]
    U = o.get("U_line_V")
    U = float(U) if U not in (None, "") else (25000.0 if supply == "ac" else 750.0)
    motor_cars = sorted({a.car for a in axles})
    centre = (len(cars) + 1) // 2                                     # the pantograph and a single unit: middle car
    mid = centre if units == "vehicle" else None

    b = _Builder()
    pant = b.node("pantograph", "Pantograph", U_line_V=U, car=centre)
    unit_cars = [mid] if units == "vehicle" else motor_cars
    dcs = {}
    for k, car in enumerate(unit_cars, start=1):
        sfx = f" {k}" if len(unit_cars) > 1 else ""
        if supply == "dc":
            lf = b.node("line_filter", f"Line filter{sfx}", car=car)
            dc = b.node("dc_link", f"DC link{sfx}", U_nom_V=U, car=car)
            b.link(pant, "out", lf, "in")
            b.link(lf, "out", dc, "a")
        else:
            tr = b.node("transformer", f"Main transformer{sfx}", U1_V=U, car=car)
            lc = b.node("line_converter", f"Line converter{sfx}", car=car)
            dc = b.node("dc_link", f"DC link{sfx}", car=car)
            b.link(pant, "out", tr, "prim")
            b.link(tr, "sec", lc, "ac")
            b.link(lc, "dc", dc, "a")
        if o.get("brake_chopper", True):
            ch = b.node("brake_chopper", f"Brake chopper{sfx}", car=car)
            br = b.node("brake_resistor", f"Brake resistor{sfx}", car=car)
            b.link(dc, "c", ch, "dc")
            b.link(ch, "out", br, "in")
        if aux == "per_unit" or (aux == "vehicle" and k == 1):
            ax = b.node("aux_converter", None, car=car)
            b.link(dc, "c", ax, "dc")
        dcs[car] = dc
    unit_of = (lambda car: dcs[mid]) if units == "vehicle" else (lambda car: dcs[car])

    # motor converters, then motor → gearbox → wheelset for every motored axle
    groups: dict[str, list] = {}
    for a in axles:
        key = {"per_bogie": a.bogie_id, "per_motor": a.id, "per_car": str(a.car)}[conv]
        groups.setdefault(key, []).append(a)
    for key, ax in groups.items():
        car = ax[0].car
        inv = b.node("traction_inverter", None, car=car)
        b.link(unit_of(car), "b", inv, "dc")
        for a in ax:
            m = b.node("traction_motor", f"Motor {b.count.get('traction_motor', 0) + 1}")
            gb = b.node("gearbox", f"Gearbox {b.count.get('gearbox', 0) + 1}")
            ws = b.node("wheelset", f"Axle {a.id}", axle=a.id, D_new_mm=680, D_worn_mm=600)   # REQ-VEH-097
            b.link(inv, "ac", m, "ac")
            b.link(m, "shaft", gb, "in")
            b.link(gb, "out", ws, "in")
    if o.get("friction", True):
        for bg in all_bogies:
            b.node("friction_brake", f"Friction brake bogie {bg}", bogie=bg)
    for t in ("traction_inverter", "traction_motor", "gearbox", "wheelset", "friction_brake", "line_filter",
              "dc_link", "brake_chopper", "brake_resistor", "transformer", "line_converter", "aux_converter"):
        _same(b, t)

    old = project.get("architecture") or {}
    arch = {"nodes": b.nodes, "links": b.links, "orientation": "vertical",
            "cable_settings": copy.deepcopy(old.get("cable_settings") or {"temperature_C": 20.0, "L_uH_per_m": 1.0})}
    p = copy.deepcopy(project)
    p["architecture"] = arch
    return arrange(p)


def summary(arch: dict) -> str:
    """«4 motors, 2 motor converters, 1 DC link, 3 friction brakes»."""
    order = [("traction_motor", "motor"), ("traction_inverter", "motor converter"), ("dc_link", "DC link"),
             ("line_converter", "line converter"), ("brake_chopper", "brake chopper"),
             ("aux_converter", "auxiliary converter"), ("friction_brake", "friction brake")]
    out = []
    for t, word in order:
        n = sum(1 for x in arch["nodes"] if x["type"] == t)
        if n:
            out.append(f"{n} {word}{'s' if n > 1 else ''}")
    return ", ".join(out)


def clean_modes(project: dict, arch: dict) -> int:
    """Failed components that no longer exist are removed from the modes; returns how many were removed."""
    ids = {n["id"] for n in arch["nodes"]}
    k = 0
    for m in project["vehicle"].get("modes") or []:
        f = [x for x in m.get("failed") or [] if x in ids]
        k += len(m.get("failed") or []) - len(f)
        m["failed"] = f
    return k
