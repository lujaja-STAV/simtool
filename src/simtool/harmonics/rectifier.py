"""Diode rectifier of the substation: DC voltage with its harmonics.

The output voltage of each 6-pulse bridge is synthesised in time from
the actual phase voltages of the secondary, with:
  - grid unbalance (negative sequence u_neg) and background harmonics,
  - phase shift of the secondary (0°, 30°, or an imperfect value such as 29.5°),
  - different voltage ratio per bridge and factors per phase,
  - commutation reactance per phase (impedance unbalance),
  - commutation overlap with constant DC current Id.

During commutation j→k, with reactances Xj and Xk:
    v_out = (Xk·vj + Xj·vk) / (Xj + Xk)
    ending when ∫(vk − vj) dθ = (Xj + Xk)·Id
The FFT of one grid period gives all the harmonics (characteristic and non-
characteristic) consistently with the parameters.

Bridges in 'parallel' (ideal interphase reactor): output = mean of the bridges,
each with Id/n. In 'series': output = sum, all with Id.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from ..core.impedance import q

SAMPLES_PER_PERIOD = 14400


@dataclass
class GridSupply:
    """AC grid feeding the substation."""

    f_Hz: float = 50.0
    u_neg: float = 0.0              # secuencia inversa / directa (p.u.)
    u_neg_angle_deg: float = 0.0
    phase_deg: float = 0.0          # grid phase at this substation (coherence between substations)
    harmonics: list[dict] = field(default_factory=list)  # {h, mag, angle_deg, seq: +1/-1}

    @classmethod
    def from_dict(cls, d: dict | None, defaults: "GridSupply | None" = None) -> "GridSupply":
        base = defaults or cls()
        d = d or {}
        return cls(
            f_Hz=q(d.get("f_Hz"), base.f_Hz),
            u_neg=q(d.get("u_neg"), base.u_neg),
            u_neg_angle_deg=q(d.get("u_neg_angle_deg"), base.u_neg_angle_deg),
            phase_deg=q(d.get("phase_deg"), base.phase_deg),
            harmonics=list(d.get("harmonics", base.harmonics)),
        )


@dataclass
class Bridge:
    """6-pulse bridge with its secondary winding."""

    U_ll: float                                   # secondary line-to-line voltage, RMS (V)
    phase_shift_deg: float = 0.0                  # secondary phase shift (Yy0 = 0, Dy11 = 30)
    X_c: tuple[float, float, float] = (0.0, 0.0, 0.0)  # commutation reactance per phase (Ω)
    R_ac: float = 0.0                             # resistance per phase (Ω)
    phase_factors: tuple[float, float, float] = (1.0, 1.0, 1.0)

    @classmethod
    def from_dict(cls, d: dict) -> "Bridge":
        xc = d.get("X_c_ohm", 0.0)
        xc = tuple(q(v) for v in xc) if isinstance(xc, (list, tuple)) else (q(xc),) * 3
        pf = tuple(float(v) for v in d.get("phase_factors", (1.0, 1.0, 1.0)))
        if len(xc) != 3 or len(pf) != 3:
            raise ValueError("X_c_ohm and phase_factors need 1 or 3 values")
        return cls(U_ll=q(d["U_ll_V"]), phase_shift_deg=q(d.get("phase_shift_deg"), 0.0),
                   X_c=xc, R_ac=q(d.get("R_ac_ohm"), 0.0), phase_factors=pf)

    @property
    def Vd0(self) -> float:
        return 3 * math.sqrt(2) / math.pi * self.U_ll

    def overlap_deg(self, Id: float) -> float:
        """Overlap angle μ (α = 0) with the mean reactance."""
        xc = float(np.mean(self.X_c))
        c = 1 - 2 * xc * Id / (math.sqrt(2) * self.U_ll)
        return math.degrees(math.acos(max(-1.0, min(1.0, c))))


class Rectifier:
    def __init__(self, bridges: list[Bridge], connection: str = "parallel",
                 grid: GridSupply | None = None):
        if not bridges:
            raise ValueError("The rectifier needs at least one bridge")
        if connection not in ("parallel", "series"):
            raise ValueError("connection must be 'parallel' or 'series'")
        self.bridges = bridges
        self.connection = connection
        self.grid = grid or GridSupply()

    # --------------------------------------------------------------- DC
    @property
    def pulses(self) -> int:
        return 6 * len(self.bridges)

    def bridge_current(self, Id: float) -> float:
        return Id / len(self.bridges) if self.connection == "parallel" else Id

    def U0(self) -> float:
        """No-load DC voltage (mean of the waveform synthesised with Id = 0)."""
        if getattr(self, "_U0", None) is None:
            _, _, vout = self.waveform(0.0)
            self._U0 = float(np.mean(vout))
        return self._U0

    def R_i(self) -> float:
        """Equivalent DC internal resistance (commutation drop + AC resistance)."""
        rb = [3 * float(np.mean(b.X_c)) / math.pi + 2 * b.R_ac for b in self.bridges]
        if self.connection == "series":
            return sum(rb)
        g = sum(1 / max(r, 1e-9) for r in rb)
        return 1 / g

    def source_impedance(self, f: float) -> complex:
        """DC-side internal impedance at frequency f (two phases in series per bridge)."""
        zb = [2 * (b.R_ac + 1j * float(np.mean(b.X_c)) * f / self.grid.f_Hz) + 1e-9
              for b in self.bridges]
        if self.connection == "series":
            return sum(zb)
        return 1 / sum(1 / z for z in zb)

    # --------------------------------------------------------- waveform
    def phase_voltages(self, bridge: Bridge, theta: np.ndarray) -> np.ndarray:
        """Phase-to-neutral voltages of the secondary (3 × N), instantaneous volts."""
        g = self.grid
        th = theta + math.radians(g.phase_deg)
        psi = math.radians(bridge.phase_shift_deg)
        U_ph = bridge.U_ll / math.sqrt(3)
        v = np.empty((3, theta.size))
        a2 = math.radians(g.u_neg_angle_deg)
        for p in range(3):
            off = p * 2 * math.pi / 3
            w = np.cos(th + psi - off) + g.u_neg * np.cos(th + a2 - psi + off)
            for h in g.harmonics:
                order = float(h["h"])
                seq = int(h.get("seq", 1))
                ang = math.radians(float(h.get("angle_deg", 0.0)))
                w = w + float(h["mag"]) * np.cos(order * th + ang + seq * (psi - off))
            v[p] = math.sqrt(2) * U_ph * bridge.phase_factors[p] * w
        return v

    def bridge_voltage(self, bridge: Bridge, Id_bridge: float,
                       n: int = SAMPLES_PER_PERIOD) -> tuple[np.ndarray, np.ndarray]:
        """DC voltage of one bridge over one grid period (steady state)."""
        theta = np.arange(2 * n) * (2 * math.pi / n)
        v = self.phase_voltages(bridge, theta)
        dth = 2 * math.pi / n
        xc = np.asarray(bridge.X_c, float)
        top = _commutated_envelope(v, xc, Id_bridge, dth)
        bottom = -_commutated_envelope(-v, xc, Id_bridge, dth)
        vd = top - bottom
        return theta[:n], vd[n:]                   # second period: steady state

    def waveform(self, Id: float, n: int = SAMPLES_PER_PERIOD):
        """(θ, voltage of each bridge, output voltage) over one grid period."""
        ib = self.bridge_current(Id)
        vb = []
        theta = None
        for b in self.bridges:
            theta, vd = self.bridge_voltage(b, ib, n)
            vb.append(vd)
        vb = np.array(vb)
        vout = vb.sum(axis=0) if self.connection == "series" else vb.mean(axis=0)
        return theta, vb, vout

    def harmonics(self, Id: float, f_max: float, rel_floor: float = 1e-6):
        """Harmonics of the output voltage: (frequencies, complex RMS phasors).

        Those below rel_floor·U0 are discarded so that empty frequencies
        are not solved.
        """
        _, _, vout = self.waveform(Id)
        n = vout.size
        c = np.fft.rfft(vout) * 2 / n                # pico complejo, referencia cos
        kmax = int(min(f_max / self.grid.f_Hz, c.size - 1))
        k = np.arange(1, kmax + 1)
        E = c[k] / math.sqrt(2)                       # RMS
        keep = np.abs(E) > rel_floor * abs(c[0] / 2)
        return k[keep] * self.grid.f_Hz, E[keep]

    def describe(self) -> str:
        shifts = ", ".join(f"{b.phase_shift_deg:g}°" for b in self.bridges)
        return f"{self.pulses} pulsos ({self.connection}, desfases {shifts})"


def _commutated_envelope(v: np.ndarray, xc: np.ndarray, Id: float, dth: float) -> np.ndarray:
    """Upper envelope of three voltages with diode commutation and constant Id."""
    n = v.shape[1]
    out = np.empty(n)
    vt = v.T.tolist()
    j = int(np.argmax(v[:, 0]))
    k = -1
    area = 0.0
    target = 0.0
    for i in range(n):
        vi = vt[i]
        if k >= 0:
            area += (vi[k] - vi[j]) * dth
            if area >= target:
                j, k = k, -1
            else:
                xs = xc[j] + xc[k]
                out[i] = (xc[k] * vi[j] + xc[j] * vi[k]) / xs
                continue
        m = max(range(3), key=vi.__getitem__)
        if m != j and vi[m] > vi[j]:
            target = (xc[j] + xc[m]) * Id
            if target <= 0:
                j = m
            else:
                k, area = m, 0.0
                xs = xc[j] + xc[k]
                out[i] = (xc[k] * vi[j] + xc[j] * vi[k]) / xs
                continue
        out[i] = vi[j]
    return out
