"""Railway network: conductors along the track + elements placed by distance.

The network is one-dimensional: each element is placed at a position x (m) and
connects to the conductors at that point. The positions of all the elements
(and, optionally, a regular mesh for the profiles) split the track into
multiconductor line sections that are generated automatically.

Node references in the file:
  ocl            conductor 'ocl' at the position of the element
  rail1:L        left side (lower x) of a joint in rail1
  rail1@2800     conductor at an explicit position
  rail1@2800:R   same, right side of the joint
  B1.c           internal node 'c' of element B1
  earth          tierra lejana (referencia)
"""
from __future__ import annotations

import re

import numpy as np

from .components import EARTH, Component, LineSection
from .conductors import ConductorSet

_REF = re.compile(r"^([A-Za-z_]\w*)(?:@([-+]?\d*\.?\d+))?(?::([LR]))?$")


def xkey(x: float) -> float:
    return round(float(x), 3)


class RailNetwork:
    def __init__(self, conductors: ConductorSet, x_start: float, x_end: float,
                 elements: list[Component], mesh_step: float | None = None,
                 line_model: str = "exact", pi_cells_per_km: float = 20.0, name: str = "network"):
        if x_end <= x_start:
            raise ValueError("The network needs x_end > x_start")
        if line_model not in ("exact", "pi"):
            raise ValueError("line_model must be 'exact' or 'pi'")
        self.name = name
        self.conductors = conductors
        self.x_start, self.x_end = float(x_start), float(x_end)
        self.elements = list(elements)
        self.mesh_step = mesh_step
        self.line_model = line_model
        self.pi_cells_per_km = pi_cells_per_km
        self.build()

    # -------------------------------------------------------------- consulta
    def element(self, name: str) -> Component:
        try:
            return self._by_name[name]
        except KeyError:
            raise KeyError(f"There is no element called '{name}'") from None

    def of_type(self, cls) -> list[Component]:
        return [e for e in self.elements if isinstance(e, cls)]

    def node_key(self, cond: str, x: float, side: str | None = None) -> str:
        k = f"{cond}@{xkey(x):.3f}"
        return f"{k}:{side}" if side else k

    def is_split(self, cond: str, x: float) -> bool:
        return (cond, xkey(x)) in self.splits

    def resolve(self, ref: str, x: float | None, owner: str = "") -> str:
        """Turns a file reference into a node key."""
        ref = str(ref).strip()
        if ref == EARTH:
            return EARTH
        head = ref.split(".")[0]
        if "." in ref and head in self._by_name:
            node = ref.split(".", 1)[1]
            if node not in self._by_name[head].internal_nodes():
                raise KeyError(f"{owner}: element {head} has no node '{node}'")
            return f"{head}.{node}"
        m = _REF.match(ref)
        if not m:
            raise ValueError(f"{owner}: invalid node reference '{ref}'")
        cond, xs, side = m.groups()
        self.conductors.index(cond)
        xx = float(xs) if xs is not None else x
        if xx is None:
            raise ValueError(f"{owner}: '{ref}' needs a position (use {cond}@x)")
        xx = xkey(xx)
        if xx not in self._pos_set:
            raise ValueError(f"{owner}: position {xx} m is not a point of the network (place an element there or use mesh_step_m)")
        if (cond, xx) in self.splits:
            if side is None:
                raise ValueError(f"{owner}: there is a joint in {cond} at {xx} m; give {cond}:L or {cond}:R")
            return self.node_key(cond, xx, side)
        if side is not None:
            raise ValueError(f"{owner}: there is no joint in {cond} at {xx} m ('{ref}')")
        return self.node_key(cond, xx)

    def conductor_nodes(self, cond: str) -> list[tuple[float, str, str]]:
        """(x, left-side node, right-side node) along a conductor."""
        out = []
        for x in self.positions:
            if self.is_split(cond, x):
                out.append((x, self.node_key(cond, x, "L"), self.node_key(cond, x, "R")))
            else:
                k = self.node_key(cond, x)
                out.append((x, k, k))
        return out

    # ----------------------------------------------------------- construction
    def build(self) -> None:
        names = [e.name for e in self.elements]
        dup = {n for n in names if names.count(n) > 1}
        if dup:
            raise ValueError(f"Repeated element names: {sorted(dup)}")
        self._by_name = {e.name: e for e in self.elements}

        pos = {xkey(self.x_start), xkey(self.x_end)}
        for e in self.elements:
            if e.x is not None:
                if not (self.x_start <= e.x <= self.x_end):
                    raise ValueError(f"{e.name} at {e.x} m is outside the network")
                pos.add(xkey(e.x))
            for ref in e.terminals().values():
                m = _REF.match(str(ref))
                if m and m.group(2) is not None:
                    pos.add(xkey(float(m.group(2))))
        if self.mesh_step:
            pos.update(xkey(v) for v in np.arange(self.x_start, self.x_end, self.mesh_step))
        self.positions = sorted(pos)
        self._pos_set = set(self.positions)

        self.splits = set()
        for e in self.elements:
            for c in e.splits():
                self.conductors.index(c)
                self.splits.add((c, xkey(e.x)))

        names_c = self.conductors.names
        self.sections: list[LineSection] = []
        for x0, x1 in zip(self.positions[:-1], self.positions[1:]):
            left = [self.node_key(c, x0, "R") if self.is_split(c, x0) else self.node_key(c, x0)
                    for c in names_c]
            right = [self.node_key(c, x1, "L") if self.is_split(c, x1) else self.node_key(c, x1)
                     for c in names_c]
            self.sections.append(LineSection(self.conductors, x0, x1, left, right,
                                             self.line_model, self.pi_cells_per_km))

        for e in self.elements:
            e.bind(self)

        keys = []
        for c in names_c:
            for _, kl, kr in self.conductor_nodes(c):
                keys += [kl, kr]
        for e in self.elements:
            keys += list(e._keys.values())
        self.nodes = list(dict.fromkeys(k for k in keys if k != EARTH))
        self.index = {k: i for i, k in enumerate(self.nodes)}

    def describe(self) -> str:
        lines = [f"Network '{self.name}': {self.x_start:.0f}–{self.x_end:.0f} m, "
                 f"conductors {self.conductors.names}, {len(self.sections)} sections "
                 f"({self.line_model}), {len(self.nodes)} nodes"]
        lines += ["  " + e.describe() for e in sorted(self.elements, key=lambda e: (e.x is None, e.x or 0))]
        return "\n".join(lines)
