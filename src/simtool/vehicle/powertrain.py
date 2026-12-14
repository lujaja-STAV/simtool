"""Reading the power architecture as a graph.

The architecture diagram is the single source of the vehicle (REQ-ARCH-004):
which motors exist, which gearbox and wheelset each one drives, which motor
converter feeds it, and what is still available when components fail.

Availability in a mode with a set of failed components and the sources of the
power source condition of the simulation (REQ-PERF-065: line, ESS, diesel):
- a motor can **pull** if there is an electrical path from a working source of
  the condition to it that does not go through a failed component (a pantograph
  for the line, an ESC with its traction battery for the ESS, the generator
  converter of a complete genset for the diesel);
- it can **brake electrically** if it reaches a working DC link: regeneratively
  when a working source that takes power is reachable (a pantograph, or an ESC
  with its battery; never the diesel), to the resistor (rheostatic) when a
  working brake chopper is reachable.
Without a condition the source is the line, as before.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from ..core.library import ELECTRIC_KINDS, defaults, port_kind
from .motor import Drive, envelopes, limited, wheel_diameters


def _num(params: dict, key: str, default: float) -> float:
    v = params.get(key)
    try:
        return float(v) if v not in (None, "") else float(default)
    except (TypeError, ValueError):
        raise ValueError(f"Parameter {key} = {v!r} is not a number") from None


@dataclass
class Graph:
    nodes: dict                                 # id → node dict (params completed with defaults)
    adj: dict = field(default_factory=lambda: defaultdict(set))       # electrical links
    mech: dict = field(default_factory=lambda: defaultdict(set))      # mechanical links

    @classmethod
    def from_architecture(cls, arch: dict) -> "Graph":
        nodes = {}
        for n in (arch or {}).get("nodes") or []:
            nodes[n["id"]] = {**n, "params": {**defaults(n.get("type")), **(n.get("params") or {})}}
        g = cls(nodes)
        for l in (arch or {}).get("links") or []:
            a, b = l["from"]["node"], l["to"]["node"]
            if a not in nodes or b not in nodes:
                continue
            k = port_kind(nodes[a]["type"], l["from"]["port"])
            (g.mech if k == "mech" else g.adj)[a].add(b)
            (g.mech if k == "mech" else g.adj)[b].add(a)
        return g

    def of_type(self, t: str) -> list[dict]:
        return [n for n in self.nodes.values() if n.get("type") == t]

    def reach(self, start: str, failed: set[str], links=None) -> set[str]:
        links = self.adj if links is None else links
        if start in failed:
            return set()
        seen, stack = {start}, [start]
        while stack:
            for nb in links[stack.pop()]:
                if nb not in seen and nb not in failed:
                    seen.add(nb)
                    stack.append(nb)
        return seen


def drives(g: Graph, wheels: str | None = "half") -> list[Drive]:
    """Motors with their gearbox, wheelset (axle) and converter, with the wheel diameter of the wheel state
    ``wheels`` (new, half or worn; REQ-PERF-096) and the torque limited to keep the new-wheel effort (REQ-VEH-097)."""
    out = []
    for m in g.of_type("traction_motor"):
        mech = g.reach(m["id"], set(), g.mech)
        gb = next((g.nodes[i] for i in mech if g.nodes[i]["type"] == "gearbox"), None)
        ws = next((g.nodes[i] for i in mech if g.nodes[i]["type"] == "wheelset"), None)
        if gb is None or ws is None:
            raise ValueError(f"Motor «{m['name']}» needs a gearbox and a wheelset connected to its shaft")
        axle = str(ws["params"].get("axle") or "")
        if not axle:
            raise ValueError(f"Wheelset «{ws['name']}» is not assigned to an axle of the layout")
        inv = next((g.nodes[i] for i in g.adj[m["id"]] if g.nodes[i]["type"] == "traction_inverter"), None)
        p = m["params"]
        D, D_ref = wheel_diameters(ws, wheels or "half")
        out.append(Drive(id=m["id"], name=m["name"], axle=axle, env=limited(envelopes(p), D / D_ref),
                         ratio=_num(gb["params"], "ratio", 6.5), eta_gear=_num(gb["params"], "efficiency", 0.975),
                         eta_motor=_num(p, "efficiency", 0.94), D=D,
                         inverter=inv["id"] if inv else None,
                         eta_inv=_num(inv["params"], "efficiency", 0.97) if inv else 1.0))
    axles = [d.axle for d in out]
    dup = {a for a in axles if axles.count(a) > 1}
    if dup:
        raise ValueError(f"Several motors drive the same axle: {', '.join(sorted(dup))}")
    return out


#: Sources of each power source condition of a simulation (REQ-PERF-065, REQ-PERF-066)
CONDITIONS = {"electric": {"line"}, "ess": {"ess"}, "diesel": {"diesel"}, "hybrid": {"line", "ess", "diesel"}}
CONDITION_LABELS = {"hybrid": "Hybrid (energy strategy)", "electric": "Electric (line only)", "ess": "ESS (batteries only)",
                    "diesel": "Diesel (gensets only)"}


def condition_sources(condition: str | None) -> set[str]:
    """Sources of a power source condition; ``None`` or empty: the line (the behaviour before REQ-PERF-065)."""
    if condition in (None, ""):
        return {"line"}
    c = str(condition).strip().lower()
    if c not in CONDITIONS:
        raise ValueError(f"Power source condition «{condition}» is not known (Hybrid, Electric, ESS or Diesel)")
    return set(CONDITIONS[c])


@dataclass
class Availability:
    traction: set[str]          # motor ids that can pull
    regen: set[str]             # motor ids that can brake regeneratively (to the line or to a battery)
    rheostatic: set[str]        # motor ids that can brake to a resistor
    pantographs: list[dict]     # working pantographs (empty when the line is not a source of the condition)
    choppers: list[dict]        # working brake choppers
    friction: list[dict]        # working friction brakes
    inverters: dict             # inverter id → {"P_max": W, "motors": [...]}
    ess: list = field(default_factory=list)       # working (ESC, traction battery) pairs of the condition
    gensets: list = field(default_factory=list)   # working gensets of the condition (simtool.vehicle.genset.Genset)
    sources: set = field(default_factory=lambda: {"line"})


def ess_pairs(g: Graph, failed: set[str]) -> list[tuple[dict, dict]]:
    """Working ESCs with their working traction battery, connected to a DC link (REQ-VEH-048)."""
    out = []
    for e in g.of_type("esc"):
        if e["id"] in failed or not any(g.nodes[i]["type"] == "dc_link" for i in g.adj[e["id"]]):
            continue
        for b in [g.nodes[i] for i in g.adj[e["id"]] if g.nodes[i]["type"] == "traction_battery"]:
            if b["id"] not in failed:
                out.append((e, b))
    return out


def availability(g: Graph, failed: set[str], sources: set[str] | None = None) -> Availability:
    from .genset import gensets
    failed = set(failed or ())
    sources = {"line"} if sources is None else set(sources)
    pant = [p for p in g.of_type("pantograph") if p["id"] not in failed] if "line" in sources else []
    ess = ess_pairs(g, failed) if "ess" in sources else []
    gs = gensets(g, failed)[0] if "diesel" in sources else []
    roots = [p["id"] for p in pant] + [e["id"] for e, _ in ess] + [x.converter["id"] for x in gs]
    live = set()
    for r in roots:
        live |= g.reach(r, failed)
    sinks = {p["id"] for p in pant} | {e["id"] for e, _ in ess}          # take braking power (never the diesel)
    tr, rg, rh = set(), set(), set()
    for m in g.of_type("traction_motor"):
        if m["id"] in failed:
            continue
        mech = g.reach(m["id"], set(), g.mech)
        if any(i in failed for i in mech):
            continue
        reach = g.reach(m["id"], failed)
        has_dc = any(g.nodes[i]["type"] == "dc_link" for i in reach)
        if m["id"] in live:
            tr.add(m["id"])
        if has_dc and reach & sinks:
            rg.add(m["id"])
        if has_dc and any(g.nodes[i]["type"] == "brake_chopper" for i in reach):
            rh.add(m["id"])
    choppers = [c for c in g.of_type("brake_chopper") if c["id"] not in failed]
    fr = [b for b in g.of_type("friction_brake") if b["id"] not in failed]
    invs = {}
    for inv in g.of_type("traction_inverter"):
        motors = [i for i in g.adj[inv["id"]] if g.nodes[i]["type"] == "traction_motor"]
        invs[inv["id"]] = {"P_max": _num(inv["params"], "P_kW", 0) * 1e3, "motors": motors}
    return Availability(tr, rg, rh, pant, choppers, fr, invs, ess, gs, sources)


def component_choices(g: Graph) -> list[dict]:
    """Components that can fail in a degraded mode."""
    kinds = ("pantograph", "line_converter", "line_filter", "traction_inverter", "traction_motor",
             "brake_chopper", "friction_brake", "aux_converter", "transformer", "battery_charger",
             "esc", "traction_battery", "diesel_engine", "traction_generator", "generator_converter")
    return [{"id": n["id"], "name": n["name"], "type": n["type"]} for n in g.nodes.values() if n["type"] in kinds]


def electric_kind(k: str) -> bool:
    return k in ELECTRIC_KINDS
