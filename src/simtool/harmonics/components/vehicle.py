"""Vehicle: input admittance Y(f), optional harmonic source and DC load.

Nodes: pantograph (connected to the catenary) and its own return 'r', joined to
each rail through the wheel–rail resistance. So the vehicle short-circuits
the rails to each other (axle shunt), as in a real track circuit.

Harmonics: Y(f) between pantograph and return (input filter, Y capacitors,
or a measured table) and, if given, a harmonic current source leaving the
vehicle towards the catenary (emission). For the passive approach Y(f) is enough.
DC: constant power load P (traction > 0, regeneration < 0) plus
auxiliaries, with a minimum voltage and regeneration cut-back on overvoltage.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ...core.impedance import Impedance, parse_impedance, q
from .base import Component, Stamp, register


@register("vehicle")
@dataclass
class Vehicle(Component):
    ocl: str = "ocl"
    rails: list[str] = field(default_factory=lambda: ["rail1", "rail2"])
    R_wheel: float = 1e-3
    admittance: Impedance | None = None
    harmonic_current: dict = field(default_factory=dict)   # {f: RMS phasor leaving to the catenary}
    P: float = 0.0
    P_aux: float = 0.0
    U_min: float = 500.0
    U_max_regen: float = 900.0
    U_nom: float = 750.0

    def terminals(self):
        t = {"pant": self.ocl}
        t.update({f"rail{i}": r for i, r in enumerate(self.rails)})
        return t

    def internal_nodes(self):
        return ["r"]

    def port(self):
        return self.key("pant"), self.key("r")

    # ------------------------------------------------------------ harmonic
    def _wheels(self) -> list[Stamp]:
        g = 1.0 / self.R_wheel
        return [Stamp.branch(self.key("r"), self.key(f"rail{i}"), g) for i in range(len(self.rails))]

    def stamp(self, f, sources=True, omit_port=False):
        st = self._wheels()
        if not omit_port and self.admittance is not None:
            st.append(Stamp.branch(self.key("pant"), self.key("r"), self.admittance.Y(f)))
        if sources and not omit_port:
            i = self.harmonic_current.get(round(f, 6), 0j)
            if i:
                # leaves the vehicle to the catenary and comes back through the return
                st.append(Stamp.branch(self.key("r"), self.key("pant"), 0j, i))
        return st

    def source_frequencies(self, f_max):
        return np.array(sorted(f for f in self.harmonic_current if f <= f_max))

    def results(self, f, V):
        u = V(self.key("pant")) - V(self.key("r"))
        y = self.admittance.Y(f) if self.admittance is not None else 0j
        i_src = self.harmonic_current.get(round(f, 6), 0j)
        out = {"U_pantograph": u, "I_pantograph": y * u - i_src}
        for i in range(len(self.rails)):
            out[f"I_wheel_{self.rails[i]}"] = (V(self.key("r")) - V(self.key(f"rail{i}"))) / self.R_wheel
        return out

    # ----------------------------------------------------------------- DC
    @property
    def P_total(self) -> float:
        return self.P + self.P_aux

    def _dc_current(self, u: float) -> float:
        p = self.P_total
        if p >= 0:
            return p / max(u, self.U_min)
        i = p / max(u, 1.0)
        if u > self.U_max_regen:   # linear regeneration cut-back over 50 V
            i *= max(0.0, 1 - (u - self.U_max_regen) / 50.0)
        return i

    def dc_init(self):
        return {"I": self._dc_current(self.U_nom)}

    def dc_stamp(self, state):
        st = self._wheels()
        st.append(Stamp.branch(self.key("pant"), self.key("r"), 0j, state["I"]))
        return st

    def dc_update(self, V, state):
        u = (V(self.key("pant")) - V(self.key("r"))).real
        new = self._dc_current(u)
        old = state["I"]
        state["I"] = old + 0.7 * (new - old)
        return abs(new - old) / max(1.0, abs(old))

    def dc_results(self, V, state):
        u = (V(self.key("pant")) - V(self.key("r"))).real
        return {"U_pantograph": u, "I_pantograph": state["I"], "P": u * state["I"],
                "U_rail_earth": V(self.key("r")).real}

    # ------------------------------------------------------------- file
    @classmethod
    def from_dict(cls, d: dict, grid=None, base_dir: Path | None = None):
        hc = {}
        for h in d.get("harmonic_current") or []:
            hc[round(q(h["f_Hz"]), 6)] = q(h["I_A"]) * np.exp(1j * math.radians(q(h.get("phase_deg"), 0.0)))
        return cls(name=d["name"], x=q(d["x_m"]), ocl=d.get("ocl", "ocl"),
                   rails=list(d.get("rails", ["rail1", "rail2"])),
                   R_wheel=q(d.get("R_wheel_ohm"), 1e-3),
                   admittance=parse_impedance(d.get("input_impedance"), base_dir),
                   harmonic_current=hc, P=q(d.get("P_W"), 0.0), P_aux=q(d.get("P_aux_W"), 0.0),
                   U_min=q(d.get("U_min_V"), 500.0), U_max_regen=q(d.get("U_max_regen_V"), 900.0),
                   U_nom=q(d.get("U_nom_V"), 750.0))

    def describe(self):
        z = self.admittance.describe() if self.admittance is not None else "no admittance"
        return f"Vehicle {self.name} at {self.x:.0f} m — P = {self.P_total / 1e3:.0f} kW, input {z}"
