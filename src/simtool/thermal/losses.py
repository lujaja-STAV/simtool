"""Traction motor losses (REQ-THERM-017), literally as written in Appendix A.3 of ``docs/requirements/thermal.md``.

Field-oriented formulation of the induction motor (n in rpm, M in N·m, + traction, − braking)::

    LR = LH + LSIG_R ;  KT = 3·ZP·LH/LR ;  exc = (|n| > 1) or (|M| > 1)
    flux ψ chosen among 71 candidates for minimum losses (copper at 150 °C resistance + iron), with field
    weakening by the frequency ratio; then currents, iron, harmonic, friction and additional losses.

The copper losses are not computed here: they depend on the temperature of their node at the start of every
integration step (:func:`copper`).
"""
from __future__ import annotations

import math

import numpy as np

from .defaults import MOTOR, OPTIONAL_MOTOR

N_FLUX = 71


def _curve(v) -> np.ndarray | None:
    rows = [r for r in (v or []) if isinstance(r, (list, tuple)) and len(r) >= 2]
    if len(rows) < 2:
        return None
    a = np.array([[float(r[0]), float(r[1])] for r in rows])
    return a[np.argsort(a[:, 0])]


def check(data: dict) -> list[str]:
    """Problems that stop the loss calculation (empty list when the data are usable)."""
    if not data or not data.get("motor"):
        return ["no loss data: import the motor loss data first"]
    out = []
    m = data["motor"]
    for k in MOTOR:
        v = m.get(k)
        try:
            ok = v is not None and math.isfinite(float(v))
        except (TypeError, ValueError):
            ok = False
        if not ok:
            out.append(f"motor data: {k} is missing or not a number")
    if out:
        return out
    for k in OPTIONAL_MOTOR:
        if m.get(k) not in (None, ""):
            try:
                ok = math.isfinite(float(m[k])) and float(m[k]) > 0
            except (TypeError, ValueError):
                ok = False
            if not ok:
                out.append(f"motor data: {k} must be a positive number (or left out)")
    for k in ("ZP", "RS_150", "RR_150", "LH", "LSIG_R", "PSIH_REF", "PSIH_WP", "F_REF", "N_REF", "I_WP", "U_TRAC"):
        if float(m[k]) <= 0:
            out.append(f"motor data: {k} must be positive")
    if not 0 < float(m["PSI_MIN_PU"]) <= 1:
        out.append("motor data: PSI_MIN_PU must be in (0, 1]")
    h = data.get("harmonic") or {}
    if not h:
        out.append("harmonic losses: at least one pulse pattern with its traction and braking curves")
    for pat, cur in h.items():
        for mode in ("traction", "braking"):
            if _curve((cur or {}).get(mode)) is None:
                out.append(f"harmonic losses: «{pat}» needs a {mode} curve with at least two points")
        rs = (cur or {}).get("rotor_share")
        if rs not in (None, []):                       # REQ-THERM-052: optional share of the rotor
            c = _curve(rs)
            if c is None or np.any(c[:, 1] < 0) or np.any(c[:, 1] > 1):
                out.append(f"harmonic losses: the rotor share of «{pat}» needs two or more [f1, share] points "
                           "with shares between 0 and 1")
    return out


class Motor:
    def __init__(self, data: dict):
        problems = check(data)
        if problems:
            raise ValueError("; ".join(problems))
        self.m = {k: float(data["motor"][k]) for k in MOTOR}
        self.m.update({k: float(data["motor"][k]) for k in OPTIONAL_MOTOR if data["motor"].get(k) not in (None, "")})
        self.h = {p: {k: _curve(c[k]) for k in ("traction", "braking")} for p, c in data["harmonic"].items()}
        # REQ-THERM-052: share of the harmonic losses in the rotor versus f1, per pattern (None: K_HR of the network)
        self.share = {p: _curve(c.get("rotor_share")) for p, c in data["harmonic"].items()}

    @property
    def patterns(self) -> list[str]:
        return list(self.h)

    def points(self, M, n, u_brake: float | None = None, pattern: str | None = None, ksat: float = 0.0) -> dict:
        """Losses that do not depend on the winding temperatures, at each point (arrays M, n).

        Returns ``Is2``, ``Ir2`` (squared currents, A²), ``P_fe``, ``P_h`` (with the overload factor), ``P_add``,
        ``P_fric`` (W), the flux ``psi`` chosen, the stator frequency ``f1`` and, when the pattern has its curve
        (REQ-THERM-052), the share ``rotor_share`` of the harmonic losses in the rotor.
        """
        p = self.m
        M = np.asarray(M, float)
        n = np.abs(np.asarray(n, float))
        M, n = np.broadcast_arrays(M, n)
        LR = p["LH"] + p["LSIG_R"]
        KT = 3 * p["ZP"] * p["LH"] / LR
        exc = ((n > 1) | (np.abs(M) > 1)).astype(float)
        fmec = p["ZP"] * n / 60
        psi0 = p["PSIH_WP"] * np.minimum(1.0, p["F_REF"] / np.maximum(fmec, 1e-6))
        iq0 = M / (KT * psi0)
        fsl = p["RR_150"] * p["LH"] * np.abs(iq0) / (LR * psi0) / (2 * math.pi)
        f1 = np.maximum(fmec + fsl * np.sign(M) * (n > 0), 0.0)
        # braking AC voltage: of the simulation, else U_BRAKE of the motor, else U_TRAC (REQ-THERM-031)
        ub = float(u_brake) if u_brake not in (None, "") else p.get("U_BRAKE", p["U_TRAC"])
        fbase = np.where(M < 0, p["F_REF"] * ub / p["U_TRAC"], p["F_REF"])
        psimax = p["PSIH_WP"] * np.minimum(1.0, fbase / np.maximum(f1, 1e-6))
        fr = f1 / p["F_REF"]

        def p_fe(g):
            return (p["P_FEC"] + p["P_FEE"] * g ** p["MEXP_FE"]) * (p["ALPHA_FE"] + (1 - p["ALPHA_FE"]) * fr[..., None]) \
                * fr[..., None] * g ** 2 * exc[..., None]

        r = np.linspace(p["PSI_MIN_PU"], 1.0, N_FLUX)
        psi = psimax[..., None] * r
        g = psi / p["PSIH_REF"]
        iq = M[..., None] / (KT * psi)
        idd = p["IM_LIN"] * g + p["IM_SAT"] * g ** p["MEXP_IM"]
        cost = 3 * p["RS_150"] * (idd ** 2 + iq ** 2) + 3 * p["RR_150"] * (p["LH"] / LR * iq) ** 2 + p_fe(g)
        best = np.argmin(cost, axis=-1)
        psi_b = np.take_along_axis(psi, best[..., None], axis=-1)[..., 0]
        g_b = psi_b / p["PSIH_REF"]
        iq_b = M / (KT * psi_b)
        id_b = (p["IM_LIN"] * g_b + p["IM_SAT"] * g_b ** p["MEXP_IM"]) * exc
        Pfe = (p["P_FEC"] + p["P_FEE"] * g_b ** p["MEXP_FE"]) * (p["ALPHA_FE"] + (1 - p["ALPHA_FE"]) * fr) * fr \
            * g_b ** 2 * exc
        pat = pattern or (self.patterns[0] if self.patterns else None)
        if pat not in self.h:
            raise ValueError(f"Pulse pattern «{pat}» is not in the motor data ({', '.join(self.patterns)})")
        out_h = np.zeros_like(M)
        for mode, mask in (("traction", M >= 0), ("braking", M < 0)):
            c = self.h[pat][mode]
            fc = np.clip(f1, c[0, 0], c[-1, 0])
            out_h = np.where(mask, np.interp(fc, c[:, 0], c[:, 1]), out_h)
        Ph = out_h * exc
        Is2 = id_b ** 2 + iq_b ** 2
        Ph = Ph * (1 + ksat * np.maximum(0.0, Is2 / p["I_WP"] ** 2 - 1))
        Pfric = p["P_FRIC0"] * (n / p["N_REF"]) ** p["MEXP_FR"]
        Padd = p["P_ADD"] * np.abs(M * n * 2 * math.pi / 60)
        Ir2 = (p["LH"] / LR * iq_b) ** 2
        out = {"Is2": Is2, "Ir2": Ir2, "P_fe": Pfe, "P_h": Ph, "P_add": Padd, "P_fric": Pfric, "psi": psi_b,
               "f1": f1}
        sc = self.share.get(pat)
        if sc is not None:                             # linear in f1, constant outside the curve
            out["rotor_share"] = np.interp(f1, sc[:, 0], sc[:, 1])
        return out

    def copper(self, Is2, Ir2, T_s, T_r):
        """Copper losses at the temperature of their node (W): stator at T_s, rotor at T_r (arrays or numbers)."""
        p = self.m
        k20 = 1 / (1 + p["TC_CU"] * 130)
        cs = 3 * p["RS_150"] * Is2 * k20 * (1 + p["TC_CU"] * (np.asarray(T_s, float) - 20))
        cr = 3 * p["RR_150"] * Ir2 * k20 * (1 + p["TC_CU"] * (np.asarray(T_r, float) - 20))
        return cs, cr

    def total_losses(self, M, n, u_brake=None, pattern=None, temp=150.0, ksat=0.0) -> dict:
        """All the losses with the copper at one temperature: for the efficiency map (check of the data)."""
        pts = self.points(M, n, u_brake, pattern, ksat)
        cs, cr = self.copper(pts["Is2"], pts["Ir2"], temp, temp)
        tot = cs + cr + pts["P_fe"] + pts["P_h"] + pts["P_add"] + pts["P_fric"]
        return {**pts, "P_cu_s": cs, "P_cu_r": cr, "P_total": tot, "M": np.asarray(M, float)}
