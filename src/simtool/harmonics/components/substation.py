"""DC traction substation with diode rectifier.

Internal scheme (own nodes n, a, p):

    n ──[ E(f) + Z_source(f) ]── a ──[ smoothing reactor ]── p ──┬── feeders → catenary
    │                                                              │
    └───────────────[ output filter (tuned branches) ]─────┘
    n ── return cables → rails (or centre of impedance bonds)
    n ── earthing (optional: floating if not defined)

In harmonics, E(f) are the rectifier harmonics (Norton E/Z on a–n).
In DC, the source branch is U0 behind R_i with an ideal diode: if the current
would become negative (regeneration raising the voltage), the substation blocks.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ...core.impedance import Impedance, inv, parse_impedance, q
from ..rectifier import Bridge, GridSupply, Rectifier
from .base import EARTH, Component, Stamp, Volt, register, two_terminal


@dataclass
class Connection:
    to: str                    # node reference (e.g. "ocl", "ocl:L", "B1.c")
    cable: Impedance | None    # None = direct connection


@register("substation")
@dataclass
class Substation(Component):
    rectifier: Rectifier | None = None
    U0_override: float | None = None
    R_i_override: float | None = None
    source_impedance: Impedance | None = None     # replaces that of the rectifier if given
    reactor: Impedance | None = None
    output_filter: Impedance | None = None
    feeders: list[Connection] = field(default_factory=list)
    returns: list[Connection] = field(default_factory=list)
    earthing: Impedance | None = None
    operating_current: float | str = "auto"        # A, or "auto" = from the DC load flow

    _Id: float = field(default=0.0, init=False, repr=False)
    _E: dict = field(default_factory=dict, init=False, repr=False)
    _E_fmax: float = field(default=-1.0, init=False, repr=False)
    _ideal: bool = field(default=False, init=False, repr=False)
    _conducting: bool = field(default=True, init=False, repr=False)

    # ------------------------------------------------------------ topology
    def internal_nodes(self):
        return ["n", "a", "p"] if self.reactor is not None else ["n", "a"]

    def terminals(self):
        t = {f"feeder{i}": c.to for i, c in enumerate(self.feeders)}
        t.update({f"return{i}": c.to for i, c in enumerate(self.returns)})
        return t

    def bind(self, net):
        super().bind(net)
        if self.reactor is None:
            self._keys["p"] = self._keys["a"]

    def port(self):
        return self.key("a"), self.key("n")

    # ------------------------------------------------------- operating point
    @property
    def U0(self) -> float:
        return self.U0_override if self.U0_override is not None else self.rectifier.U0()

    @property
    def R_i(self) -> float:
        return self.R_i_override if self.R_i_override is not None else self.rectifier.R_i()

    def set_operating_current(self, Id: float, conducting: bool = True) -> None:
        """DC current of the substation used to compute the harmonics.

        If the diodes do not conduct (substation blocked by regeneration), the
        rectifier is also disconnected in the harmonic analysis.
        """
        self._conducting = bool(conducting)
        Id = max(0.0, float(Id))
        if abs(Id - self._Id) > 1e-6:
            self._Id = Id
            self._E = {}
            self._E_fmax = -1.0

    @property
    def Id(self) -> float:
        return self._Id

    def emf(self, f_max: float) -> dict:
        if self._ideal:
            return {}
        if self._E_fmax < f_max:
            freqs, E = self.rectifier.harmonics(self._Id, f_max)
            self._E = {round(float(fi), 6): e for fi, e in zip(freqs, E)}
            self._E_fmax = f_max
        return self._E

    def source_frequencies(self, f_max):
        return np.array(sorted(k for k in self.emf(f_max) if k <= f_max))

    def _Zsrc(self, f: float) -> complex:
        if self.source_impedance is not None:
            return self.source_impedance.Z(f)
        return self.rectifier.source_impedance(f)

    # ------------------------------------------------------------ estampas
    def _passive(self, f: float) -> list[Stamp]:
        k = self.key
        st = two_terminal(k("a"), k("p"), self.reactor, f) if self.reactor is not None else []
        st += two_terminal(k("p"), k("n"), self.output_filter, f)
        for i, c in enumerate(self.feeders):
            st.append(Stamp.branch(k("p"), k(f"feeder{i}"), _y(c.cable, f)))
        for i, c in enumerate(self.returns):
            st.append(Stamp.branch(k("n"), k(f"return{i}"), _y(c.cable, f)))
        if self.earthing is not None:
            st.append(Stamp.branch(k("n"), EARTH, self.earthing.Y(f)))
        return st

    def stamp(self, f, sources=True, omit_port=False):
        st = self._passive(f)
        if not omit_port and self._conducting:
            y = inv(self._Zsrc(f))
            E = self.emf(f).get(round(f, 6), 0j) if (sources and f > 0) else 0j
            # source E in series with Z: Norton of a with respect to n
            st.append(Stamp.branch(self.key("n"), self.key("a"), y, E * y))
        return st

    def results(self, f, V):
        k = self.key
        out = {"U_out": V(k("p")) - V(k("n"))}
        total = 0j
        for i, c in enumerate(self.feeders):
            ii = (V(k("p")) - V(k(f"feeder{i}"))) * _y(c.cable, f)
            out[f"I_alimentador_{i}"] = ii
            total += ii
        out["I_out"] = total
        return out

    # ----------------------------------------------------------------- DC
    def dc_init(self):
        return {"on": True}

    def dc_stamp(self, state):
        st = self._passive(0.0)
        if state["on"]:
            g = 1.0 / self.R_i
            st.append(Stamp.branch(self.key("n"), self.key("a"), g, self.U0 * g))
        return st

    def dc_update(self, V, state):
        u = (V(self.key("a")) - V(self.key("n"))).real
        i_src = (self.U0 - u) / self.R_i
        if state["on"] and i_src < -1e-6:
            state["on"] = False
            return 1.0
        if not state["on"] and u < self.U0 - 1e-6:
            state["on"] = True
            return 1.0
        return 0.0

    def dc_results(self, V, state):
        r = {k: v.real for k, v in self.results(0.0, V).items()}
        u = (V(self.key("a")) - V(self.key("n"))).real
        r["I_rectifier"] = (self.U0 - u) / self.R_i if state["on"] else 0.0
        r["conducting"] = 1.0 if state["on"] else 0.0
        r["U_negative_earth"] = V(self.key("n")).real
        return r

    # ------------------------------------------------------------- file
    @classmethod
    def from_dict(cls, d: dict, grid: GridSupply, base_dir: Path | None = None):
        rd = d.get("rectifier") or {}
        bridges = [Bridge.from_dict(b) for b in rd.get("bridges", [])]
        rect = Rectifier(bridges, rd.get("connection", "parallel"),
                         GridSupply.from_dict(d.get("grid"), grid)) if bridges else None
        if rect is None and d.get("U0_V") is None:
            raise ValueError(f"Substation {d['name']}: rectifier.bridges or U0_V is missing")
        conn = lambda lst: [Connection(c["to"], parse_impedance(c.get("cable"), base_dir))
                            for c in lst]
        feeders = conn(d.get("feeders") or [{"to": "ocl"}])
        returns = conn(d.get("returns") or [{"to": "rail1"}, {"to": "rail2"}])
        oc = d.get("operating_current_A", "auto")
        ss = cls(name=d["name"], x=q(d["x_m"]), rectifier=rect,
                 U0_override=q(d.get("U0_V")), R_i_override=q(d.get("R_i_ohm")),
                 source_impedance=parse_impedance(d.get("source_impedance"), base_dir),
                 reactor=parse_impedance(d.get("reactor"), base_dir),
                 output_filter=parse_impedance(d.get("output_filter"), base_dir),
                 feeders=feeders, returns=returns,
                 earthing=parse_impedance(d.get("earthing"), base_dir),
                 operating_current=oc if oc == "auto" else q(oc))
        if rect is None:
            # Without rectifier: ideal DC source without harmonics (useful for DC studies)
            ss.rectifier = Rectifier([Bridge(U_ll=ss.U0_override * np.pi / (3 * np.sqrt(2)))])
            ss.R_i_override = ss.R_i_override if ss.R_i_override is not None else 0.01
            ss._ideal = True
        if oc != "auto":
            ss.set_operating_current(q(oc))
        return ss

    def describe(self):
        r = self.rectifier.describe() if self.rectifier else "DC source"
        return f"Substation {self.name} at {self.x:.0f} m — {r}, U0 = {self.U0:.0f} V, R_i = {self.R_i * 1e3:.1f} mΩ"


def _y(z: Impedance | None, f: float) -> complex:
    return inv(0j) if z is None else z.Y(f)
