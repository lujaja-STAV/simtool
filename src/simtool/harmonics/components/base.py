"""Base class of the network elements and their registry by type.

Each element contributes its electrical behaviour to the nodal matrix through
"stamps" (Stamp): a small admittance matrix on some nodes and a
vector of injected currents. That is the only contract with the solvers:

  stamp(f, sources, omit_port)  -> harmonic analysis (RMS phasors)
  dc_stamp(state)               -> DC load flow (f = 0, nonlinear)
  time_model()                  -> time domain (future phase)

Convention: injected currents are those ENTERING the node from the
element. Phasors are RMS, referred to cos(ωt) of the substation grid.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Callable, ClassVar

import numpy as np

from ...core.impedance import Impedance

if TYPE_CHECKING:  # pragma: no cover
    from ..network import RailNetwork

EARTH = "earth"


@dataclass
class Stamp:
    nodes: list[str]
    Y: np.ndarray
    I: np.ndarray | None = None

    @classmethod
    def branch(cls, a: str, b: str, y: complex, i_ab: complex = 0j) -> "Stamp":
        """Branch a–b of admittance y, with current source i_ab leaving a and entering b."""
        Y = np.array([[y, -y], [-y, y]], complex)
        I = np.array([-i_ab, i_ab], complex) if i_ab else None
        return cls([a, b], Y, I)

    @classmethod
    def injection(cls, node: str, i: complex) -> "Stamp":
        return cls([node], np.zeros((1, 1), complex), np.array([i], complex))


Volt = Callable[[str], complex]

REGISTRY: dict[str, type["Component"]] = {}


def register(type_name: str):
    def deco(cls):
        cls.type_name = type_name
        REGISTRY[type_name] = cls
        return cls
    return deco


@dataclass
class Component:
    """Network element. `x` is its position in metres (None if it has none)."""

    name: str
    x: float | None = None
    type_name: ClassVar[str] = "component"
    _keys: dict[str, str] = field(default_factory=dict, init=False, repr=False)

    # ---------------------------------------------------------- topology
    def terminals(self) -> dict[str, str]:
        """External terminals: {logical name: node reference in the file}."""
        return {}

    def internal_nodes(self) -> list[str]:
        """Own nodes of the element (named '<element>.<node>')."""
        return []

    def splits(self) -> list[str]:
        """Conductors that the element cuts at its position (insulated joints)."""
        return []

    def bind(self, net: "RailNetwork") -> None:
        """Resolves the terminals to node keys once the network is built."""
        self._keys = {k: net.resolve(ref, self.x, self.name) for k, ref in self.terminals().items()}
        for n in self.internal_nodes():
            self._keys[n] = f"{self.name}.{n}"

    def key(self, logical: str) -> str:
        return self._keys[logical]

    def port(self) -> tuple[str, str] | None:
        """Natural port of the element, for impedance scans."""
        return None

    # ---------------------------------------------------------- harmonic
    def stamp(self, f: float, sources: bool = True, omit_port: bool = False) -> list[Stamp]:
        raise NotImplementedError

    def source_frequencies(self, f_max: float) -> np.ndarray:
        return np.empty(0)

    def results(self, f: float, V: Volt) -> dict[str, complex]:
        return {}

    # ---------------------------------------------------------- DC
    def dc_init(self) -> dict:
        return {}

    def dc_stamp(self, state: dict) -> list[Stamp]:
        return self.stamp(0.0, sources=False)

    def dc_update(self, V: Volt, state: dict) -> float:
        """Updates the nonlinear state; returns the relative change (0 = converged)."""
        return 0.0

    def dc_results(self, V: Volt, state: dict) -> dict[str, float]:
        return {k: v.real for k, v in self.results(0.0, V).items()}

    # ---------------------------------------------------------- tiempo
    def time_model(self):
        """Model for the time-domain solver (future phase)."""
        raise NotImplementedError(f"{type(self).__name__}: time domain not implemented yet")

    # ---------------------------------------------------------- utilities
    def describe(self) -> str:
        pos = f" at {self.x:.0f} m" if self.x is not None else ""
        return f"{self.type_name} {self.name}{pos}"


def two_terminal(a: str, b: str, z: Impedance | None, f: float) -> list[Stamp]:
    if z is None:
        return []
    return [Stamp.branch(a, b, z.Y(f))]
