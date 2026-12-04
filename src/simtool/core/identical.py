"""Identical components of the power architecture (REQ-VEH-036).

Components of the same type can share a group name in ``node["same"]``: their data are edited once, and a change of
any of them applies to all of the group. The data of each installation stay per component: name, car, axle or bogie
(parameters of kind ``car``, ``axle``, ``bogie``), schematic device tags, the position in the diagram, and for motor
converters the carrier phase and the speed factor of their motors (interleaving and wheel wear belong to the
installation, not to the converter type).

The page keeps the groups consistent while the user edits; :func:`sync` makes a file edited by hand consistent at
opening (the first component of each group, in the order of the file, gives the values) and says what it changed.
"""
from __future__ import annotations

import copy

from .library import arch_type

#: parameters of a motor converter that belong to its installation
INSTALLATION_PARAMS = {"car", "carrier_phase_deg", "speed_factor"}


def per_installation(node_type: str) -> set[str]:
    """Parameter keys that stay per component in a group of identical components."""
    t = arch_type(node_type) or {"params": []}
    keys = {p["key"] for p in t["params"] if p.get("kind") in ("car", "axle", "bogie")}
    return keys | INSTALLATION_PARAMS


def shared(node: dict) -> dict:
    """The parameters a component shares with the components identical to it."""
    keep = per_installation(node.get("type", ""))
    return {k: v for k, v in (node.get("params") or {}).items() if k not in keep}


def groups(arch: dict) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for n in (arch or {}).get("nodes") or []:
        g = str(n.get("same") or "").strip()
        if g:
            out.setdefault(g, []).append(n)
    return out


def sync(project: dict) -> list[str]:
    """Make every group consistent (in place) and return notes on what changed. A group mixing component types is
    split: only the components of the type of the first one stay in it."""
    notes = []
    arch = project.get("architecture") or {}
    for g, nodes in groups(arch).items():
        ref = nodes[0]
        for n in nodes[1:]:
            if n.get("type") != ref.get("type"):
                n.pop("same", None)
                notes.append(f"{n.get('name') or n.get('id')} is not of the type of «{g}» "
                             f"({ref.get('type')}): it is no longer in that group of identical components.")
                continue
            want = copy.deepcopy(shared(ref))
            have = shared(n)
            diff = sorted(k for k in set(want) | set(have) if want.get(k) != have.get(k))
            if diff:
                keep = {k: v for k, v in (n.get("params") or {}).items() if k in per_installation(n.get("type", ""))}
                n["params"] = {**want, **keep}
                notes.append(f"{n.get('name') or n.get('id')} had values different from {ref.get('name') or ref['id']} "
                             f"in the group of identical components «{g}» ({', '.join(diff[:6])}"
                             f"{'…' if len(diff) > 6 else ''}): it now has the values of the group.")
        alone = [n for n in nodes if str(n.get("same") or "") == g]
        if len(alone) == 1:
            alone[0].pop("same", None)
    return notes
