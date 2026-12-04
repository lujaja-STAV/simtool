"""Reading the network file (YAML)."""
from __future__ import annotations

from pathlib import Path

import yaml

from .components import REGISTRY
from .conductors import ConductorSet
from ..core.impedance import q
from .network import RailNetwork
from .rectifier import GridSupply


def load_case(path: str | Path) -> tuple[RailNetwork, dict]:
    """Returns (network, analysis settings) from a YAML file."""
    path = Path(path)
    with open(path, encoding="utf-8") as fh:
        d = yaml.safe_load(fh)
    return build_network(d, path.parent), d.get("analysis") or {}


def build_network(d: dict, base_dir: Path | None = None) -> RailNetwork:
    nd = d.get("network") or {}
    cs = ConductorSet.from_dict(d["conductors"])
    grid = GridSupply.from_dict(d.get("grid"))
    elements = []
    for ed in d.get("elements") or []:
        t = ed.get("type")
        if t not in REGISTRY:
            raise ValueError(f"Unknown element type '{t}' (valid: {sorted(REGISTRY)})")
        try:
            elements.append(REGISTRY[t].from_dict(ed, grid, base_dir))
        except KeyError as exc:
            raise ValueError(f"Element {ed.get('name', '?')} ({t}): parameter {exc} is missing") from None
    x0, x1 = (q(v) for v in nd.get("extent_m", [0, 10000]))
    return RailNetwork(cs, x0, x1, elements, mesh_step=q(nd.get("mesh_step_m")),
                       line_model=nd.get("line_model", "exact"),
                       pi_cells_per_km=float(nd.get("pi_cells_per_km", 20)),
                       name=nd.get("name", "network"))
