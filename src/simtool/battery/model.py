"""Traction battery model (Appendix A.2 of the vehicle requirements, REQ-VEH-044).

One cell (OCV + R0 + two RC branches + thermal node) scaled to ``ns`` cells in series and ``np × packs`` strings in
parallel. Sign: power and current > 0 leave the battery (traction), < 0 charge it (the sign of ``P_line``).

    bat = build(model, {"n_packs": 3, "state": "EOL", "cooling": "liquid", "P_cool_kW": 3, "T_set_C": 25, ...})
    out = bat.simulate(t_s, P_W, soc0=0.9, T0=25, T_amb=25)       # any power profile at the DC terminals
    out = bat.from_run(run_result, share=1.0, soc0=0.9)           # one result of simtool.performance (P_line)

Between two samples the power is interpolated linearly. A power the battery cannot give or take (SOC window, voltage
or current limit) is cut and reported as ``P_unserved`` (discharge) or ``P_rejected`` (charge): it never fails silently.
"""
from __future__ import annotations

import copy
import math

import numpy as np

from .file import BOL

KELVIN = 273.15
T_REF_K = 298.15
COOLING = ("none", "ambient", "liquid")
LIMIT_TEXT = {1: "current", 2: "voltage", 3: "SOC window"}


def states_of(model: dict) -> list[str]:
    return [BOL, *(model.get("states") or {})]


class Cell:
    """Parameters of one cell, of the new cell or of an ageing state, at (SOC, T)."""

    def __init__(self, c: dict, state: dict | None = None):
        st = state or {}
        self.c = c
        self.soh_c = float(st.get("soh_c", 1.0))
        self.Q = c["capacity_Ah"] * 3600.0 * self.soh_c
        ocv = st.get("ocv", c["ocv"])
        s, u = np.array(ocv, float).T
        self.s = np.concatenate([[0.0], s, [100.0]]) / 100
        self.u = np.concatenate([[u[0] - (u[1] - u[0]) / (s[1] - s[0]) * s[0]], u,
                                 [u[-1] + (u[-1] - u[-2]) / (s[-1] - s[-2]) * (100 - s[-1])]])
        d = c["dcir_10s_mohm"]
        self.rs = np.array(d["soc"], float) / 100
        self.h0 = np.array(d["T0"], float) / np.interp(50, d["soc"], d["T0"])        # SOC shape, 1 at 50 %
        self.h25 = np.array(d["T25"], float) / np.interp(50, d["soc"], d["T25"])
        e = {**c["ecm"], **(st.get("ecm") or {})}
        self.R = [e["R0_mohm"] / 1e3, e["R1_mohm"] / 1e3, e["R2_mohm"] / 1e3]
        self.E = [e["E0_K"], e["E1_K"], e["E2_K"]]
        self.tau = (e["tau1_s"], e["tau2_s"])
        self.kc = e.get("low_soc_charge_factor", 1.0)
        self.r_soc = st.get("r_soc") or c.get("r_soc")          # factor of the resistances by SOC and direction
        th = c["thermal"]
        self.Cth, self.G = th["C_J_per_K"], th["G_W_per_K"]

    def ocv(self, soc):
        return np.interp(soc, self.s, self.u)

    def shape(self, soc, T, charge=False):
        w = min(max(T / 25.0, 0.0), 1.0)
        h = float((1 - w) * np.interp(soc, self.rs, self.h0) + w * np.interp(soc, self.rs, self.h25))
        return 1 + (h - 1) * self.kc if charge and h > 1 else h

    def params(self, soc, T, charge=False):
        """R0, R1, R2 (ohm) of one cell at SOC and T, in the direction of the current."""
        h = self.shape(soc, T, charge)
        f = float(np.interp(soc, self.r_soc["soc"], self.r_soc["ch" if charge else "dis"])) if self.r_soc else 1.0
        x = 1 / (T + KELVIN) - 1 / T_REF_K
        return [r * h * f * math.exp(e * x) for r, e in zip(self.R, self.E)]


class Battery:
    """``ns`` cells in series, ``np`` strings in parallel (all the packs together). Identical cells: no spread, no balancing."""

    def __init__(self, cell: Cell, ns: int, np_: int, R_conn_ohm: float = 0.0, eta_dcdc: float = 1.0,
                 soc_min=None, soc_max=None, c_peak=None, c_cont=None, cooling: dict | None = None,
                 G_amb_W_per_K: float = 0.0):
        """cooling (liquid): ``P_W`` extracted from the whole battery, ``T_set_C``, ``G_W_per_K`` per cell and
        ``C_J_per_K`` of the whole coolant; it replaces the ambient. ``G_amb_W_per_K`` per cell (ambient cooling)."""
        L = cell.c["limits"]
        if ns < 1 or np_ < 1 or not 0 < eta_dcdc <= 1 or R_conn_ohm < 0:
            raise ValueError("ns and np must be 1 or more, the DC/DC efficiency in (0, 1] and the resistance 0 or more")
        self.cell, self.ns, self.np, self.R_conn, self.eta = cell, int(ns), int(np_), float(R_conn_ohm), float(eta_dcdc)
        self.soc_min = L["soc_min"] if soc_min is None else soc_min
        self.soc_max = L["soc_max"] if soc_max is None else soc_max
        self.u_min, self.u_max = L["U_min_V"], L["U_max_V"]
        self.i_max = L.get("I_max_A") or math.inf
        self.P_val = L["P_validated_W"]
        self.T_val = L["T_validated_C"]
        self.c_peak, self.c_cont = c_peak, c_cont
        self.cooling, self.G_amb = cooling, float(G_amb_W_per_K)
        if self.soc_min >= self.soc_max:
            raise ValueError("the SOC window must not be empty")

    @property
    def n_cells(self) -> int:
        return self.ns * self.np

    def summary(self) -> dict:
        """Size of the whole battery (what the form shows)."""
        s = np.linspace(0.0, 1.0, 1001)
        u = self.cell.ocv(s)

        def energy(a, b):
            x = np.linspace(a, b, 501)
            return float(np.trapezoid(np.interp(x, s, u), dx=(b - a) / 500) * self.cell.Q / 3.6e6 * self.n_cells)
        return {"cells": self.n_cells, "U_nom_V": self.ns * self.cell.c["nominal_V"],
                "capacity_Ah": self.np * self.cell.Q / 3600, "E_total_kWh": energy(0, 1),
                "E_window_kWh": energy(self.soc_min, self.soc_max),
                "U_min_V": self.ns * self.u_min, "U_max_V": self.ns * self.u_max,
                "cell_mass_kg": self.n_cells * self.cell.c["mass_kg"]}

    def max_power(self, soc: float, T: float, charge: bool = False) -> float:
        """Sustained power (W, at the DC bus, ≥ 0) the battery can give (``charge=False``) or take at (SOC, T): the cell
        voltage stays inside its window with the whole resistance of the cell (R0 + R1 + R2, the RC branches charged)
        and the connections, the current within the limit of the cells, and nothing beyond the edge of the SOC window
        (REQ-PERF-065: the power of the ESS that limits the traction)."""
        c = self.cell
        R = sum(c.params(soc, T, charge)) + self.R_conn * self.np / self.ns
        e = float(c.ocv(soc))
        if charge:
            if soc >= self.soc_max:
                return 0.0
            i = min(max(self.u_max - e, 0.0) / R, self.i_max)
            return (e + R * i) * i * self.n_cells / self.eta
        if soc <= self.soc_min:
            return 0.0
        i = min(e / (2 * R), max(e - self.u_min, 0.0) / R, self.i_max)
        return max((e - R * i) * i, 0.0) * self.n_cells * self.eta

    # ----------------------------------------------------------------------------------------------------------
    def simulate(self, t, P, soc0=0.5, T0=25.0, T_amb=None, dt=0.5, T_coolant0=None, control=None, rc0=(0.0, 0.0)) -> dict:
        """``control(k, t_k, soc, T)``: when given, the power of step ``k`` (W) is asked to it with the SOC (0-1) and the
        cell temperature at the start of the step, instead of being read from ``P`` (state machine, REQ-VEH-052).
        ``T_amb`` may be a series over ``t`` (ambient of an external profile, REQ-THERM-039); ``rc0`` are the voltages of
        the two RC branches at the start. ``out["state_end"]`` is the state at the end (to chain load cycles, REQ-THERM-040)."""
        g = self.steps(t, P, soc0, T0, T_amb, dt, T_coolant0, control is not None, rc0)
        try:
            ask = next(g)
            while True:
                ask = g.send(control(*ask))
        except StopIteration as stop:
            return stop.value

    def steps(self, t, P, soc0=0.5, T0=25.0, T_amb=None, dt=0.5, T_coolant0=None, controlled=False, rc0=(0.0, 0.0)):
        """:meth:`simulate` as a generator: with ``controlled`` it yields ``(k, t_k, soc, T)`` at every step and takes the
        power of the step (W) by ``send``, so that several batteries run together step by step (one state machine for the
        vehicle, REQ-VEH-085). The result is the value of ``StopIteration``."""
        t, P = np.asarray(t, float), np.asarray(P, float)
        if t.ndim != 1 or t.shape != P.shape or len(t) < 2 or not (np.all(np.isfinite(t)) and np.all(np.isfinite(P))):
            raise ValueError("t and P must be two finite series of the same length (2 points or more)")
        if np.any(np.diff(t) < 0) or t[-1] <= t[0]:
            raise ValueError("the times must not decrease")
        if not 0 <= soc0 <= 1 or dt <= 0:
            raise ValueError("soc0 in 0-1 and dt > 0")
        T_amb = T0 if T_amb is None else T_amb
        c, N = self.cell, self.n_cells
        amb_series = np.ndim(T_amb) > 0
        n = max(int(math.ceil((t[-1] - t[0]) / dt - 1e-9)), 1)
        h = (t[-1] - t[0]) / n
        tm = t[0] + (np.arange(n) + 0.5) * h
        Pm = np.interp(tm, t, P)
        if amb_series:
            Ta = np.asarray(T_amb, float)
            if Ta.shape != t.shape or not np.all(np.isfinite(Ta)):
                raise ValueError("the ambient series must be finite and as long as t")
            Ta = np.interp(tm, t, Ta)
            T_amb = float(Ta[0])
        a1, a2 = math.exp(-h / c.tau[0]), math.exp(-h / c.tau[1])
        Rw = self.R_conn * self.np / self.ns                      # connections, seen by one cell
        soc, T, v1, v2 = float(soc0), float(T0), float(rc0[0]), float(rc0[1])
        cl = self.cooling
        Tc = (cl["T_set_C"] if T_coolant0 is None else float(T_coolant0)) if cl else T_amb
        Gcc = cl["G_W_per_K"] if cl else self.G_amb              # None: 0 (adiabatic)
        out = {k: np.empty(n) for k in ("soc", "T", "Tc", "u", "i", "p", "loss")}
        cut = np.zeros(n, int)
        for k in range(n):
            if controlled:
                Pm[k] = yield (k, float(tm[k]), soc, T)
            pt = Pm[k] / N
            pc = pt / self.eta if pt > 0 else pt * self.eta       # demand at the cell terminals
            r0, r1, r2 = c.params(soc, T, pc < 0)
            e = float(c.ocv(soc))
            R = r0 + Rw
            i, w1, w2 = 0.0, v1, v2
            for _ in range(3):        # midpoint of the step: the RC voltages are refined with the current
                vv = e - w1 - w2
                disc = vv * vv - 4 * R * pc
                i = (vv - math.sqrt(disc)) / (2 * R) if disc >= 0 else vv / (2 * R)
                free = i
                i = min(max(i, -self.i_max), self.i_max)
                reason = 1 if i != free else 0
                lo, hi = (vv - self.u_max) / r0, (vv - self.u_min) / r0
                j = min(i, max(hi, 0.0)) if i > 0 else max(i, min(lo, 0.0))
                reason, i = (2, j) if j != i else (reason, i)
                # at the edge of the SOC window only the charge left to it can flow
                j = min(i, max(soc - self.soc_min, 0) * c.Q / h) if i > 0 else max(i, -max(self.soc_max - soc, 0) * c.Q / h)
                reason, i = (3, j) if j != i else (reason, i)
                w1 = (v1 + v1 * a1 + r1 * i * (1 - a1)) / 2
                w2 = (v2 + v2 * a2 + r2 * i * (1 - a2)) / 2
            cut[k] = reason
            u = e - w1 - w2 - r0 * i
            q = i * (e - u)
            out["soc"][k], out["T"][k], out["u"][k], out["i"][k] = soc - i * h / c.Q / 2, T, u, i
            out["p"][k], out["loss"][k] = (u - Rw * i) * i, q + Rw * i * i
            v1, v2 = v1 * a1 + r1 * i * (1 - a1), v2 * a2 + r2 * i * (1 - a2)
            soc -= i * h / c.Q
            if amb_series and not cl:
                Tc = float(Ta[k])
            out["Tc"][k] = Tc
            qc = Gcc * (T - Tc)
            T += h / c.Cth * (q - qc)
            if cl:                                                # the unit removes P_W and holds T_set at least
                Tc += h / cl["C_J_per_K"] * (N * qc - cl["P_W"])
                Tc = max(Tc, cl["T_set_C"])
        p = out["p"] * N
        pt = np.where(p > 0, p * self.eta, p / self.eta)          # at the DC bus
        scale = max(float(np.abs(Pm).max()), 1.0)
        un = np.where(Pm > 0, np.maximum(Pm - pt, 0), 0.0)
        rj = np.where(Pm < 0, np.maximum(pt - Pm, 0), 0.0)
        un[un < 1e-3 * scale] = 0
        rj[rj < 1e-3 * scale] = 0

        def kwh(x):
            return float(np.sum(x) * h / 3.6e6)

        Ed, Ec = kwh(np.clip(p, 0, None)), kwh(np.clip(-p, 0, None))
        ah = float(np.sum(np.abs(out["i"])) * h / 3600)
        notes = []
        if kwh(un) > 0:
            notes.append("The battery cannot give all the power demanded (power not served)")
        if kwh(rj) > 0:
            notes.append("The battery cannot take all the braking power (power rejected)")
        short = (un > 0) | (rj > 0)
        for r in sorted({int(x) for x in cut[short]} - {0}):
            notes.append(f"Power cut by the {LIMIT_TEXT[r]} limit of the cells")
        if np.abs(out["p"]).max() > self.P_val * 1.001:
            notes.append(f"Cell power above the validated range (±{self.P_val:g} W)")
        ia = np.abs(out["i"]) / (c.c["capacity_Ah"])                  # C rate on the rated capacity
        w = max(int(round(30 / h)), 1)
        cs = np.cumsum(np.concatenate([[0.0], ia]))
        c30 = float(((cs[w:] - cs[:-w]) / w).max()) if n >= w else float(ia.mean())
        crms = float(np.sqrt(np.mean(ia ** 2)))
        if self.c_peak and c30 > self.c_peak:
            notes.append(f"Peak rate {c30:.2f}C (30 s) above the {self.c_peak:g}C of the model")
        if self.c_cont and crms > self.c_cont:
            notes.append(f"RMS rate {crms:.2f}C above the continuous {self.c_cont:g}C of the model")
        lo, hi = self.T_val
        if out["T"].min() < lo - 0.5 or out["T"].max() > hi + 0.5:
            notes.append(f"Cell temperature outside the validated range of the model ({lo:g} to {hi:g} °C)")
        if out["soc"].min() < 0.0999 or out["soc"].max() > 0.9001:
            notes.append("SOC outside the validated range of the model (10 to 90 %)")
        return {"t": tm, "P_demand": Pm, "P": pt, "P_unserved": un, "P_rejected": rj,
                "U": out["u"] * self.ns - self.R_conn * out["i"] * self.np, "I": out["i"] * self.np,
                "soc": out["soc"], "T": out["T"], "T_coolant": out["Tc"], "P_loss": out["loss"] * N,
                "summary": {"E_discharged_kWh": Ed, "E_charged_kWh": Ec, "E_loss_kWh": kwh(out["loss"] * N),
                            "E_unserved_kWh": kwh(un), "E_rejected_kWh": kwh(rj), "soc_start": float(soc0),
                            "soc_end": float(soc), "soc_min": float(out["soc"].min()), "soc_max": float(out["soc"].max()),
                            "T_end_C": float(T), "T_max_C": float(out["T"].max()),
                            "T_coolant_end_C": float(out["Tc"][-1]),
                            "I_max_A": float(out["i"].max() * self.np), "I_min_A": float(out["i"].min() * self.np),
                            "I_rms_A": float(np.sqrt(np.mean(out["i"] ** 2)) * self.np),
                            "U_min_V": float(out["u"].min() * self.ns), "U_max_V": float(out["u"].max() * self.ns),
                            "C_peak_30s": c30, "C_rms": crms, "equivalent_full_cycles": ah / (2 * c.Q / 3600)},
                "notes": notes, "state_end": {"soc": float(soc), "T": float(T), "Tc": float(Tc), "v1": float(v1),
                                              "v2": float(v2)}}

    def from_run(self, r: dict, share: float = 1.0, P_limit_W: float | None = None, strategy: dict | None = None,
                 gaps=(), gensets=(), **kw) -> dict:
        """Battery under the power of one Performance result (``P_line`` of the train in W), or a share of it.
        ``P_limit_W``: rated power of the converter (ESC chopper): the power above it never reaches the battery and is
        reported as not served (discharge) or rejected (charge) (REQ-VEH-048).
        ``strategy``: energy management state machine (REQ-VEH-052): it decides at every step what the battery gives of
        the demand (the share of the train power) and what the line gives; ``gaps`` are the sections without catenary
        (km). Its result is under ``out["strategy"]``."""
        t, P = np.asarray(r["t"], float), np.asarray(r.get("P_sources", r["P_line"]), float)   # REQ-PERF-065
        o = np.argsort(t, kind="stable")
        t, P = t[o] - t[o][0], P[o] * share
        ctrl = None
        asked: list[float] = []
        if strategy is not None:
            from ..strategy.engine import Controller
            n0 = len(t)
            v = np.asarray(r.get("v_kmh", np.zeros(n0)), float)[o]
            x = np.asarray(r.get("x", np.zeros(n0)), float)[o]
            ctrl = Controller(strategy, t, P, v, x, gaps, gensets)

            def control(k, tk, soc, T):
                p = ctrl(k, tk, soc, T)
                asked.append(p)
                return p if P_limit_W is None else min(max(p, -P_limit_W), P_limit_W)
            out = self.simulate(t, np.zeros_like(t), control=control, **kw)
            Pm = np.asarray(asked, float)
        else:
            Pb = P if P_limit_W is None else np.clip(P, -P_limit_W, P_limit_W)
            out = self.simulate(t, Pb, **kw)
            Pm = np.interp(out["t"], t, P)
        esc_cut(out, t, Pm, P_limit_W)
        if ctrl is not None:
            h = (t[-1] - t[0]) / len(out["t"])
            out["strategy"] = ctrl.result(h)
            out["notes"] += out["strategy"]["notes"]
        return out


# --------------------------------------------------------------------------------------------------------------
#  What the user enters on top of the file (REQ-VEH-042, REQ-VEH-043)

#: defaults of the parameters of the traction battery component; the cooling data have none on purpose (REQ-VEH-043)
DEFAULTS = {"n_packs": 1, "n_series": 1, "ns": None, "np": None, "state": BOL, "soc0_pct": 90.0, "T0_C": 25.0, "T_amb_C": 25.0,
            "R_cable_mohm": 0.0, "share_pct": 100.0, "cooling": "none",
            "G_amb_W_per_K_cell": None, "P_cool_kW": None, "T_set_C": None, "eta_extract_pct": 100.0,
            "G_cool_W_per_K_cell": None, "C_coolant_kJ_per_K": None}


def settings(model: dict, params: dict) -> tuple[dict, list[str]]:
    """The inputs of the user completed with the model, and every problem found (empty list: ready to simulate)."""
    p = {**DEFAULTS, **{k: v for k, v in (params or {}).items() if k in DEFAULTS}}
    E: list[str] = []

    def number(key, label, lo=None, hi=None, whole=False, needed=True):
        v = p[key]
        if v is None or v == "":
            if needed:
                E.append(f"{label} is empty")
            return None
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            E.append(f"{label} = «{v}» is not a number")
            return None
        if whole and int(v) != v:
            E.append(f"{label} = «{v}» must be a whole number")
            return None
        if (lo is not None and v < lo) or (hi is not None and v > hi):
            E.append(f"{label} = «{v}» must be {'from ' + format(lo, 'g') if lo is not None else ''}"
                     f"{' ' if lo is not None and hi is not None else ''}{'up to ' + format(hi, 'g') if hi is not None else ''}")
            return None
        return v

    kind = model["kind"]
    n_packs = number("n_packs", "Batteries in parallel", 1, whole=True)
    n_series = number("n_series", "Batteries in series", 1, whole=True)
    if kind == "cell":
        ns, np_ = number("ns", "Cells in series", 1, whole=True), number("np", "Strings in parallel", 1, whole=True)
    else:
        pk = model["pack"]
        ns, np_ = pk["ns"], pk["np"]
        for k, v in (("ns", ns), ("np", np_)):
            if p[k] not in (None, v):
                E.append(f"{k} is fixed by the pack ({v}); change the number of packs or use the cell model")
    if p["state"] not in states_of(model):
        E.append(f"State «{p['state']}» is not in the model ({', '.join(states_of(model))})")
    soc0 = number("soc0_pct", "Initial SOC (%)", 0, 100)
    T0, Tamb = number("T0_C", "Initial cell temperature (°C)", -60, 100), number("T_amb_C", "Ambient temperature (°C)", -60, 100)
    Rc = number("R_cable_mohm", "Cable resistance (mΩ)", 0)
    share = number("share_pct", "Share of the train power (%)", 0.001, 100)
    cooling = p["cooling"]
    cl, G_amb = None, 0.0
    if cooling not in COOLING:
        E.append(f"Cooling «{cooling}» is not one of: {', '.join(COOLING)}")
    file_cool = model.get("cooling") or {}
    if cooling == "ambient":
        g = number("G_amb_W_per_K_cell", "Conductance cell–ambient (W/K per cell)", 0)
        G_amb = 0.0 if g is None else g
    elif cooling == "liquid":
        P = number("P_cool_kW", "Cooling power extracted from the battery (kW)", 0)
        Ts = number("T_set_C", "Coolant set temperature (°C)", -60, 100)
        ee = number("eta_extract_pct", "Extraction efficiency (%)", 0.001, 100)
        G = p["G_cool_W_per_K_cell"] if p["G_cool_W_per_K_cell"] not in (None, "") else file_cool.get("G_W_per_K_cell")
        if p["G_cool_W_per_K_cell"] not in (None, ""):
            G = number("G_cool_W_per_K_cell", "Conductance cell–coolant (W/K per cell)", 1e-9)
        C = p["C_coolant_kJ_per_K"]
        if C in (None, ""):
            C = file_cool.get("C_coolant_J_per_K_pack", None)
            C = None if C is None or None in (n_packs, n_series) else C * n_packs * n_series
        else:
            C = number("C_coolant_kJ_per_K", "Heat capacity of the coolant (kJ/K)", 1e-9)
            C = None if C is None else C * 1e3
        if G is None:
            E.append("Conductance cell–coolant is not in the model: enter it")
        if C is None:
            E.append("Heat capacity of the coolant is not in the model: enter it")
        if None not in (P, Ts, ee, G, C):
            cl = {"P_W": P * 1e3 * ee / 100, "T_set_C": Ts, "G_W_per_K": G, "C_J_per_K": C}
    out = {"model": model, "cell": copy.deepcopy(model["cell"]), "state": p["state"], "ns": ns, "np": np_,
           "n_packs": n_packs, "n_series": n_series, "soc0": None if soc0 is None else soc0 / 100, "T0": T0, "T_amb": Tamb,
           "R_cable_mohm": Rc, "share": None if share is None else share / 100,
           "cooling": cooling, "cooling_data": cl, "G_amb": G_amb}
    return out, E


def describe_cooling(s: dict) -> str:
    """The cooling used, in words (shown in the results and in the report, REQ-VEH-043)."""
    if s["cooling"] == "none":
        return "None (adiabatic)"
    if s["cooling"] == "ambient":
        return f"Ambient, {s['G_amb']:g} W/K per cell, {s['T_amb']:g} °C"
    c = s["cooling_data"]
    return (f"Liquid, {c['P_W'] / 1e3:g} kW extracted, set {c['T_set_C']:g} °C, {c['G_W_per_K']:g} W/K per cell, "
            f"coolant {c['C_J_per_K'] / 1e3:g} kJ/K")


def build(model: dict, params: dict, esc: dict | None = None) -> tuple[Battery, dict]:
    """The battery of a model and the inputs of the user; one ``ValueError`` with every problem found. ``esc``: the
    converter of the battery (REQ-VEH-048): ``efficiency`` of an ESC chopper, ``R_mohm`` of a connection box."""
    s, problems = settings(model, params)
    if problems:
        raise ValueError("Traction battery: " + "; ".join(problems))
    st = None if s["state"] == BOL else model["states"][s["state"]]
    pk = model.get("pack") or {}
    esc = esc or {}
    # series batteries add their connection resistances, parallel ones divide them (REQ-VEH-049)
    R_conn = (pk.get("R_conn_mohm", 0.0) / 1e3) * s["n_series"] / s["n_packs"] + (s["R_cable_mohm"] + esc.get("R_mohm", 0.0)) / 1e3
    bat = Battery(Cell(s["cell"], st), s["ns"] * s["n_series"], s["np"] * s["n_packs"], R_conn_ohm=R_conn,
                  eta_dcdc=esc.get("efficiency", 1.0),
                  soc_min=pk.get("soc_min"), soc_max=pk.get("soc_max"), c_peak=pk.get("c_peak_30s"),
                  c_cont=pk.get("c_cont"), cooling=s["cooling_data"], G_amb_W_per_K=s["G_amb"])
    return bat, s


def pack_info(model: dict, params: dict | None = None) -> dict:
    """What the component form shows after loading a model (REQ-VEH-040): name, kind, states and the size of one pack
    (a cell: of the strings entered, if any)."""
    info = {"name": model["name"], "kind": model["kind"], "states": states_of(model),
            "cell_name": model["cell"].get("name"), "has_cooling_data": bool(model.get("cooling"))}
    pk = model.get("pack") or {}
    ns, np_ = pk.get("ns"), pk.get("np")
    if model["kind"] == "cell":
        ns, np_ = (params or {}).get("ns"), (params or {}).get("np")
    if ns and np_:
        one = Battery(Cell(model["cell"]), int(ns), int(np_))
        info.update({"ns": int(ns), "np": int(np_), **{k: v for k, v in one.summary().items() if k != "cells"},
                     "cells": one.n_cells})
        if pk.get("mass_kg"):
            info["mass_kg"] = pk["mass_kg"]
    return info


def esc_cut(out: dict, t, Pm, P_limit_W: float | None) -> None:
    """What the rated power of the ESC chopper cut from the power asked ``Pm`` (W, one value per step of ``out``) is
    added to the power not served or rejected (REQ-VEH-048)."""
    if P_limit_W is None:
        return
    Pm = np.asarray(Pm, float)
    cut_dis, cut_ch = np.maximum(Pm - P_limit_W, 0), np.maximum(-Pm - P_limit_W, 0)
    h = (t[-1] - t[0]) / len(out["t"])
    out["P_demand"] = Pm
    out["P_unserved"] = out["P_unserved"] + cut_dis
    out["P_rejected"] = out["P_rejected"] + cut_ch
    s = out["summary"]
    s["E_esc_cut_kWh"] = float(np.sum(cut_dis + cut_ch) * h / 3.6e6)
    s["E_unserved_kWh"] += float(np.sum(cut_dis) * h / 3.6e6)
    s["E_rejected_kWh"] += float(np.sum(cut_ch) * h / 3.6e6)
    if s["E_esc_cut_kWh"] > 0:
        out["notes"].append(f"Power cut by the rated power of the ESC chopper ({P_limit_W / 1e3:g} kW)")
