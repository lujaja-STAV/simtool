"""Track elements: insulated joints, impedance bonds, connections and track circuits."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ...core.impedance import Impedance, Resistor, parse_impedance, q
from .base import EARTH, Component, Stamp, register, two_terminal


# ---------------------------------------------------------------------------
@register("insulated_joint")
@dataclass
class InsulatedJoint(Component):
    """Insulated joint (or catenary section insulator): cuts the conductors at x.

    From here on the terminals at that position are called 'cond:L' (side of
    lower x) and 'cond:R' (side of higher x). `leakage` is the impedance of the
    joint itself between both sides (default: perfect insulation).
    """

    conductors: list[str] = field(default_factory=lambda: ["rail1", "rail2"])
    leakage: Impedance | None = None

    def splits(self):
        return list(self.conductors)

    def terminals(self):
        t = {}
        for c in self.conductors:
            t[f"{c}:L"] = f"{c}:L"
            t[f"{c}:R"] = f"{c}:R"
        return t

    def stamp(self, f, sources=True, omit_port=False):
        st = []
        for c in self.conductors:
            st += two_terminal(self.key(f"{c}:L"), self.key(f"{c}:R"), self.leakage, f)
        return st

    @classmethod
    def from_dict(cls, d, grid=None, base_dir=None):
        return cls(name=d["name"], x=q(d["x_m"]),
                   conductors=list(d.get("conductors", ["rail1", "rail2"])),
                   leakage=parse_impedance(d.get("leakage"), base_dir))


# ---------------------------------------------------------------------------
@register("impedance_bond")
@dataclass
class ImpedanceBond(Component):
    """Centre-tapped impedance bond between two rails.

    Two coupled half windings (a–c and c–b) with self inductance L_half,
    coupling coefficient k and resistance R_half. To the differential mode
    (track-circuit current) it presents ≈ 2·jω·L_half·(1+k); to the common mode
    (traction return towards the centre), only ≈ R_half/2 + jω·L_half·(1−k)/2.
    The centre 'c' is used to join bonds across the joint or to
    connect the substation return. `tuning` is a capacitor or network in
    parallel with the winding (tuned bonds). `asymmetry` (e.g. 0.02)
    makes the two half windings different: (1 ± asymmetry/2). Without some
    asymmetry in the network, the traction current does not reach the receiver.
    """

    a: str = "rail1"
    b: str = "rail2"
    L_half: float = 0.5e-3
    k: float = 0.98
    R_half: float = 0.5e-3
    tuning: Impedance | None = None
    asymmetry: float = 0.0

    def terminals(self):
        return {"a": self.a, "b": self.b}

    def internal_nodes(self):
        return ["c"]

    def port(self):
        return self.key("a"), self.key("b")

    def winding_admittance(self, f: float) -> np.ndarray:
        w = 2 * math.pi * f
        d = self.asymmetry / 2
        L1, L2 = self.L_half * (1 + d), self.L_half * (1 - d)
        R1, R2 = self.R_half * (1 + d), self.R_half * (1 - d)
        Zm = 1j * w * self.k * math.sqrt(L1 * L2)
        Zw = np.array([[R1 + 1j * w * L1, Zm], [Zm, R2 + 1j * w * L2]])
        return np.linalg.inv(Zw)

    def stamp(self, f, sources=True, omit_port=False):
        A = np.array([[1, -1, 0], [0, 1, -1]], float)      # nodes [a, c, b]
        Yn = A.T @ self.winding_admittance(f) @ A
        st = [Stamp([self.key("a"), self.key("c"), self.key("b")], Yn)]
        st += two_terminal(self.key("a"), self.key("b"), self.tuning, f)
        return st

    def results(self, f, V):
        Yw = self.winding_admittance(f)
        va, vc, vb = V(self.key("a")), V(self.key("c")), V(self.key("b"))
        i1, i2 = Yw @ np.array([va - vc, vc - vb])
        return {"I_diferencial": (i1 + i2) / 2, "I_modo_comun": i1 - i2, "U_ab": va - vb}

    @classmethod
    def from_dict(cls, d, grid=None, base_dir=None):
        return cls(name=d["name"], x=q(d["x_m"]), a=d.get("a", "rail1"), b=d.get("b", "rail2"),
                   L_half=q(d.get("L_half_H"), 0.5e-3), k=float(d.get("k", 0.98)),
                   R_half=q(d.get("R_half_ohm"), 0.5e-3),
                   asymmetry=float(d.get("asymmetry", 0.0)),
                   tuning=parse_impedance(d.get("tuning"), base_dir))


# ---------------------------------------------------------------------------
@register("branch")
@dataclass
class Branch(Component):
    """Generic impedance between two nodes, with an optional series voltage source.

    Used for filters, cables, earth connections, links between bond centres,
    etc. Terminals accept 'cond', 'cond:L', 'cond@x', 'earth' or
    'Element.node'. The source is a list of {f_Hz, V, phase_deg} (RMS), with
    the positive at terminal a.
    """

    a: str = "rail1"
    b: str = "rail2"
    impedance: Impedance | None = None
    source: dict = field(default_factory=dict)
    result_name: str = "I"

    def terminals(self):
        return {"a": self.a, "b": self.b}

    def port(self):
        return self.key("a"), self.key("b")

    def stamp(self, f, sources=True, omit_port=False):
        if omit_port or self.impedance is None:
            return []
        y = self.impedance.Y(f)
        e = self.source.get(round(f, 6), 0j) if sources else 0j
        return [Stamp.branch(self.key("b"), self.key("a"), y, e * y)]

    def source_frequencies(self, f_max):
        return np.array(sorted(f for f in self.source if f <= f_max))

    def results(self, f, V):
        if self.impedance is None:
            return {}
        e = self.source.get(round(f, 6), 0j)
        u = V(self.key("a")) - V(self.key("b"))
        return {self.result_name: (u - e) * self.impedance.Y(f), "U": u}

    @classmethod
    def from_dict(cls, d, grid=None, base_dir=None, **defaults):
        src = {}
        for s in d.get("source") or []:
            src[round(q(s["f_Hz"]), 6)] = q(s["V"]) * np.exp(1j * math.radians(q(s.get("phase_deg"), 0.0)))
        imp = d.get("impedance", defaults.get("impedance"))
        return cls(name=d["name"], x=q(d.get("x_m")), a=d.get("a", defaults.get("a", "rail1")),
                   b=d.get("b", defaults.get("b", "rail2")),
                   impedance=parse_impedance(imp, base_dir), source=src,
                   result_name=defaults.get("result_name", "I"))


@register("cross_bond")
@dataclass
class CrossBond(Branch):
    """Cross bond between rails (default rail1–rail2, 0.1 mΩ)."""

    @classmethod
    def from_dict(cls, d, grid=None, base_dir=None):
        return super().from_dict(d, grid, base_dir, impedance=1e-4)


@register("earth_connection")
@dataclass
class EarthConnection(Branch):
    """Connection of a conductor to earth (e.g. earthing of a mast or of a rail)."""

    @classmethod
    def from_dict(cls, d, grid=None, base_dir=None):
        return super().from_dict(d, grid, base_dir, b=EARTH)


@register("track_circuit_rx")
@dataclass
class TrackCircuitReceiver(Branch):
    """Track-circuit receiver: its current is the interference quantity."""

    @classmethod
    def from_dict(cls, d, grid=None, base_dir=None):
        return super().from_dict(d, grid, base_dir, result_name="I_receiver")


@register("track_circuit_tx")
@dataclass
class TrackCircuitTransmitter(Branch):
    """Track-circuit transmitter: output impedance and, optionally, its signal."""

    @classmethod
    def from_dict(cls, d, grid=None, base_dir=None):
        return super().from_dict(d, grid, base_dir, result_name="I_emisor")
