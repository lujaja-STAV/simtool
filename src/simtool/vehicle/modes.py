"""Modes of the vehicle at a glance and typical degraded modes (REQ-VEH-068, REQ-VEH-069).

What remains in a mode is computed with the same availability rules as the calculations
(``powertrain.availability``), with every power source of the vehicle.
"""
from __future__ import annotations

import re

from .powertrain import Graph, availability

#: component types whose single failure gives a typical degraded mode, in the order they are offered
TYPICAL = ("traction_inverter", "brake_chopper", "line_converter", "pantograph")


def overview(project: dict) -> list[dict]:
    """For every mode: motors in traction, with regenerative and rheostatic brake, friction brakes in service."""
    g = Graph.from_architecture(project.get("architecture"))
    motors = len(g.of_type("traction_motor"))
    fric = len(g.of_type("friction_brake"))
    out = []
    for m in project["vehicle"].get("modes") or []:
        failed = set(m.get("failed") or [])
        av = availability(g, failed, {"line", "ess", "diesel"})
        out.append({"id": m.get("id"), "motors": motors, "traction": len(av.traction), "regen": len(av.regen),
                    "rheostatic": len(av.rheostatic), "friction": len(av.friction), "friction_total": fric,
                    "failed": [g.nodes[i]["name"] for i in m.get("failed") or [] if i in g.nodes]})
    return out


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_") or "mode"


def typical(project: dict) -> list[dict]:
    """New modes, one per single failure of the components of ``TYPICAL``, skipping the failures already modelled."""
    g = Graph.from_architecture(project.get("architecture"))
    modes = project["vehicle"].get("modes") or []
    have = {frozenset(m.get("failed") or []) for m in modes}
    ids = {m.get("id") for m in modes}
    new = []
    for t in TYPICAL:
        comps = g.of_type(t)
        if t == "pantograph" and len(comps) < 2:
            continue
        for c in comps:
            if frozenset([c["id"]]) in have:
                continue
            base = _slug(f"{c['name']} out")
            mid, k = base, 2
            while mid in ids:
                mid, k = f"{base}_{k}", k + 1
            ids.add(mid)
            have.add(frozenset([c["id"]]))
            new.append({"id": mid, "name": f"{c['name']} out", "failed": [c["id"]], "traction_boost": False,
                        "brake_boost": False, "v_max_kmh": None})
    return new
