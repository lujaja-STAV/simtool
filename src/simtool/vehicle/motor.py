"""Traction motor torque envelope and effort at the wheel.

Three regions (supplier datasheet style), for traction and for braking:

    constant torque     T = T_max                       n ≤ n_1 = P_max / T_max
    constant power      T = P_max / ω                   n_1 < n ≤ n_bd
    breakdown           T = P_max · n_bd / (ω · n)      n_bd < n ≤ n_max   (power ∝ 1/n, torque ∝ 1/n²)

ω is the shaft speed in rad/s. A datasheet table [[rpm, N·m], ...] replaces
the analytic envelope when it is given to ``Envelope`` (the project no longer
has datasheet tables, REQ-VEH-072). Boost modes use their own maximum torque,
power and start of the breakdown region (zero = no boost, same as normal;
empty start = that of the normal curve, REQ-VEH-073).

Wheel effort from the shaft torque, with gear ratio i, gearbox efficiency η_g
and wheel diameter D:
    traction  F = T · i · η_g / r
    braking   F = T · i / (η_g · r)        (power flows from the wheel to the motor)
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

RPM = 2 * math.pi / 60


@dataclass
class Envelope:
    T_max: float            # N·m
    P_max: float            # W
    n_bd: float             # rpm, start of breakdown region (≥ base speed)
    n_max: float            # rpm
    table: np.ndarray | None = None   # [[rpm, N·m]]

    def torque(self, n):
        n = np.asarray(n, float)
        if self.table is not None:
            return np.interp(n, self.table[:, 0], self.table[:, 1], right=0.0)
        w = np.maximum(n, 1e-9) * RPM
        T = np.minimum(self.T_max, self.P_max / w)
        nbd = max(self.n_bd, self.P_max / max(self.T_max, 1e-9) / RPM)
        T = np.where(n > nbd, self.P_max * nbd / (w * np.maximum(n, 1e-9)), T)
        return np.where(n <= self.n_max + 1e-9, T, 0.0)


def _table(v):  # kept for Envelope tables given in code
    if not v:
        return None
    rows = [r for r in v if isinstance(r, (list, tuple)) and len(r) >= 2]
    if len(rows) < 2:
        return None
    t = np.array([[float(r[0]), float(r[1])] for r in rows])
    return t[np.argsort(t[:, 0])]


def envelopes(p: dict) -> dict[str, Envelope]:
    """Envelopes 'traction', 'brake', 'traction_boost', 'brake_boost' from motor parameters."""
    f = lambda k, d=0.0: float(p.get(k) if p.get(k) not in (None, "") else d)
    n_max = f("n_max_rpm", 5000)
    tr = Envelope(f("T_max_Nm", 1000), f("P_max_kW", 150) * 1e3, f("n_bd_rpm", n_max), n_max, None)
    br = Envelope(f("T_brake_max_Nm", tr.T_max), f("P_brake_max_kW", tr.P_max / 1e3) * 1e3,
                  f("n_bd_brake_rpm", tr.n_bd), n_max, None)
    tb = Envelope(f("T_boost_Nm") or tr.T_max, (f("P_boost_kW") * 1e3) or tr.P_max, f("n_bd_boost_rpm", tr.n_bd), n_max, None) \
        if (f("T_boost_Nm") or f("P_boost_kW")) else tr
    bb = Envelope(f("T_brake_boost_Nm") or br.T_max, (f("P_brake_boost_kW") * 1e3) or br.P_max,
                  f("n_bd_brake_boost_rpm", br.n_bd), n_max, None) \
        if (f("T_brake_boost_Nm") or f("P_brake_boost_kW")) else br
    return {"traction": tr, "brake": br, "traction_boost": tb, "brake_boost": bb}


@dataclass
class Drive:
    """One motor with its gearbox and wheelset."""
    id: str
    name: str
    axle: str
    env: dict
    ratio: float
    eta_gear: float
    eta_motor: float
    D: float                # m
    inverter: str | None
    eta_inv: float

    @property
    def r(self) -> float:
        return self.D / 2

    def n_of_v(self, v):
        """Motor speed (rpm) at vehicle speed v (m/s)."""
        return np.asarray(v, float) / self.r * self.ratio / RPM

    @property
    def v_max(self) -> float:
        return self.env["traction"].n_max * RPM / self.ratio * self.r

    def force(self, v, kind: str = "traction"):
        T = self.env[kind].torque(self.n_of_v(v))
        if kind.startswith("traction"):
            return T * self.ratio * self.eta_gear / self.r
        return T * self.ratio / (self.eta_gear * self.r)

    @property
    def eta_traction(self) -> float:
        """DC link → wheel."""
        return self.eta_inv * self.eta_motor * self.eta_gear

    @property
    def eta_brake(self) -> float:
        """Wheel → DC link."""
        return self.eta_inv * self.eta_motor * self.eta_gear


def curves(motor: dict, gearbox: dict | None = None, wheelset: dict | None = None, points: int = 121) -> dict:
    """Torque–speed curves of a motor and, with its gearbox and wheelset, the effort at the wheel against vehicle
    speed (REQ-VEH-070), with the same model as the calculations. Boost curves only when they are defined."""
    p = motor.get("params") or {}
    env = envelopes(p)
    n_max = env["traction"].n_max
    n = np.linspace(0.0, n_max, points)
    kinds = ["traction", "brake"] + [k for k in ("traction_boost", "brake_boost") if env[k] is not env[k.split("_")[0]]]
    out = {"n_rpm": n.tolist(), "torque_Nm": {k: env[k].torque(n).tolist() for k in kinds}, "wheel": None}
    if gearbox and wheelset:
        f = lambda k, d: float(k.get("params", {}).get(d[0]) if k.get("params", {}).get(d[0]) not in (None, "") else d[1])
        d = Drive(id=motor.get("id", ""), name=motor.get("name", ""), axle="", env=env, ratio=f(gearbox, ("ratio", 6.5)),
                  eta_gear=f(gearbox, ("efficiency", 0.975)), eta_motor=1.0, D=f(wheelset, ("D_wheel_mm", 640)) / 1e3,
                  inverter=None, eta_inv=1.0)
        v = np.linspace(0.0, d.v_max, points)
        out["wheel"] = {"v_kmh": (v * 3.6).tolist(), "effort_kN": {k: (d.force(v, k) / 1e3).tolist() for k in kinds},
                        "ratio": d.ratio, "D_mm": d.D * 1e3, "v_max_kmh": d.v_max * 3.6}
    return out
