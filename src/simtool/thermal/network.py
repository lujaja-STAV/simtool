"""Thermal network of the traction motor (REQ-THERM-016), exactly the model of Appendix A.1, A.2 and A.4 of
``docs/requirements/thermal.md``.

Eight nodes with mass and two air nodes **without mass** (solved algebraically together with the others)::

    0 WS  stator copper in slots        4 TF  frame + end shields         8 AI  inner air
    1 WE  end windings                  5 RB  rotor bars                  9 AE  outer air
    2 TT  stator teeth                  6 RR  short-circuit rings
    3 TY  stator yoke                   7 RC  rotor core + shaft

Constant conduction and speed-dependent convection G = G0 + G1·u, u = (|n|/n_max)^U_EXP. The only link of the outer
air to the ambient is 2·W·(T_AE − T_a) with W = W0 + W1·|n|/n_max; the outlet air is 2·T_AE − T_a. Implicit Euler::

    (diag(C/dt) + G(u_i))·T_new = diag(C/dt)·T_old + P_i       (C = 0 for AI and AE)
"""
from __future__ import annotations

import numpy as np

NODES = ["WS", "WE", "TT", "TY", "TF", "RB", "RR", "RC", "AI", "AE"]
LABELS = {"WS": "Stator copper in slots", "WE": "End windings", "TT": "Stator teeth", "TY": "Stator yoke",
          "TF": "Frame and end shields", "RB": "Rotor bars", "RR": "Short-circuit rings",
          "RC": "Rotor core and shaft", "AI": "Inner air", "AE": "Outer air"}
IDX = {k: i for i, k in enumerate(NODES)}
MASS_NODES = NODES[:8]
CONDUCTION = [("WS", "WE", "G_WSE"), ("WS", "TT", "G_WST"), ("TT", "TY", "G_TTY"), ("TY", "TF", "G_TYF"),
              ("RB", "RR", "G_RBR"), ("RB", "RC", "G_RBC"), ("RC", "TF", "G_RCF")]
CONVECTION = [("TY", "AE", "G_YE"), ("TF", "AE", "G_FE"), ("TF", "AI", "G_FI"), ("WE", "AI", "G_WI"),
              ("RR", "AI", "G_RI"), ("RC", "AI", "G_CI"), ("RC", "TT", "G_AG"), ("AI", "AE", "G_IE")]
CAPACITIES = ["C_" + k for k in MASS_NODES]


class Network:
    def __init__(self, p: dict):
        self.p = p
        self.n_max = float(p["n_max"])
        if self.n_max <= 0:
            raise ValueError("Thermal network: n_max must be positive")
        self.C = np.array([p[k] for k in CAPACITIES] + [0.0, 0.0], float)
        if np.any(self.C[:8] <= 0):
            raise ValueError("Thermal network: every thermal capacity must be positive")
        # optional rotor node RX (REQ-THERM-034), appended as node 10
        self.rx = float(p.get("C_RX", 0.0) or 0.0) > 0
        if self.rx:
            if float(p.get("G_RBX", 0.0)) <= 0 and float(p.get("G_RXC", 0.0)) <= 0 and float(p.get("G_RXT", 0.0)) <= 0:
                raise ValueError("Thermal network: the rotor node RX (C_RX > 0) needs at least one of G_RBX, G_RXC, G_RXT")
            if not 0 <= float(p.get("K_RX", 0.0)) <= 1:
                raise ValueError("Thermal network: K_RX must be between 0 and 1")
            self.C = np.append(self.C, float(p["C_RX"]))
        self.N = len(self.C)

    def matrix(self, x: float) -> tuple[np.ndarray, float]:
        """(conductance matrix W/K, ventilation conductance W of the outer air to the ambient) at the speed ratio
        x = |n|/n_max (averaged over the step)."""
        p = self.p
        u = x ** p["U_EXP"]
        G = np.zeros((self.N, self.N))

        def link(a, b, g):
            i, j = IDX[a], IDX[b]
            G[i, i] += g
            G[j, j] += g
            G[i, j] -= g
            G[j, i] -= g
        for a, b, k in CONDUCTION:
            link(a, b, p[k])
        for a, b, k in CONVECTION:
            link(a, b, p[k + "0"] + p[k + "1"] * u)
        if self.rx:
            rx = self.N - 1
            for j, k in ((IDX["RB"], "G_RBX"), (IDX["RC"], "G_RXC"), (IDX["TT"], "G_RXT")):
                g = float(p.get(k, 0.0))
                G[rx, rx] += g
                G[j, j] += g
                G[rx, j] -= g
                G[j, rx] -= g
        return G, p["W0"] + p["W1"] * x

    def split(self, Is2, Ir2, motor, P_fe, P_h, P_add, P_fric, T_prev) -> tuple[np.ndarray, dict]:
        """Node losses of one step (A.3): the copper losses with the temperature of their node at the start of the
        step. Returns (vector of 10 powers, losses by type)."""
        p = self.p
        T = T_prev
        cs_ws, cr_rb = motor.copper(Is2, Ir2, T[IDX["WS"]], T[IDX["RB"]])
        cs_we, cr_rr = motor.copper(Is2, Ir2, T[IDX["WE"]], T[IDX["RR"]])
        P = np.zeros(self.N)
        P[IDX["WS"]] = p["PHI"] * cs_ws + (1 - p["K_HR"]) * P_h
        P[IDX["WE"]] = (1 - p["PHI"]) * cs_we
        P[IDX["RB"]] = p["KB"] * cr_rb + p["K_HR"] * P_h
        if self.rx:                                    # REQ-THERM-034: share K_RX of the bar losses to RX
            kx = float(p.get("K_RX", 0.0))
            P[self.N - 1] = kx * P[IDX["RB"]]
            P[IDX["RB"]] *= 1 - kx
        P[IDX["RR"]] = (1 - p["KB"]) * cr_rr
        P[IDX["TT"]] = p["K_FT"] * P_fe
        P[IDX["TY"]] = (1 - p["K_FT"]) * P_fe
        P[IDX["RC"]] = P_add
        P[IDX["AI"]] = p["K_FI"] * P_fric
        P[IDX["AE"]] = (1 - p["K_FI"]) * P_fric
        by = {"P_cu1": p["PHI"] * cs_ws + (1 - p["PHI"]) * cs_we, "P_cu2": p["KB"] * cr_rb + (1 - p["KB"]) * cr_rr}
        return P, by

    def results(self, T: np.ndarray, T_amb) -> dict:
        """Result temperatures (A.4) from node temperatures (rows: time)."""
        p = self.p
        T = np.atleast_2d(T)
        T_amb = np.broadcast_to(np.asarray(T_amb, float), T.shape[:1])
        return {"winding": p["PHI"] * T[:, IDX["WS"]] + (1 - p["PHI"]) * T[:, IDX["WE"]],
                "rotor_avg": p["KB"] * T[:, IDX["RB"]] + (1 - p["KB"]) * T[:, IDX["RR"]],
                "yoke_avg": T[:, IDX["TY"]],
                "outlet_air": 2 * T[:, IDX["AE"]] - T_amb}

    def initial(self, T_amb: float, given: dict | None = None, nodes: dict | None = None) -> np.ndarray:
        """Start temperatures (A.4): cold (all at the ambient); the given winding Ts, yoke Ty and rotor Tr with the
        other nodes derived from them; or the eight nodes given directly. The two air nodes start at the ambient
        (they have no mass: they are solved at every step)."""
        Ta = float(T_amb)
        T0 = np.full(self.N, Ta)
        if nodes and any(nodes.get(k) not in (None, "") for k in MASS_NODES):
            for k in MASS_NODES:
                if nodes.get(k) not in (None, ""):
                    T0[IDX[k]] = float(nodes[k])
            if self.rx:
                T0[self.N - 1] = 0.5 * (T0[IDX["RB"]] + T0[IDX["RC"]])
            return T0
        g = {k: float(v) for k, v in (given or {}).items() if v not in (None, "")}
        if not g:
            return T0
        Ts = g.get("winding", Ta)
        Ty = g.get("yoke", Ta)
        Tr = g.get("rotor", Ta)
        p = self.p
        Tc = Ty + p["L_C"] * (Tr - Ty)
        T0[IDX["WS"]] = Ts
        T0[IDX["WE"]] = Ty + p["L_E"] * (Ts - Ty)
        T0[IDX["TT"]] = Ty + p["L_T"] * (Ts - Ty)
        T0[IDX["TY"]] = Ty
        T0[IDX["TF"]] = Ty - p["L_F"] * (Ty - Ta)
        T0[IDX["RB"]] = Tr
        T0[IDX["RR"]] = Tc + p["L_R"] * (Tr - Tc)
        T0[IDX["RC"]] = Tc
        if self.rx:
            T0[self.N - 1] = 0.5 * (Tr + Tc)
        return T0

    def integrate(self, dt: float, x: np.ndarray, T_amb: np.ndarray, node_losses, T0: np.ndarray) -> np.ndarray:
        """Node temperatures at the end of every step (A.2 point 3). ``x``: |n|/n_max averaged over each step;
        ``node_losses(i, T_old)`` gives the powers (10) of step i."""
        N = len(x)
        out = np.empty((N + 1, self.N))
        out[0] = T0
        T = T0.copy()
        Cdt = self.C / dt
        cache: dict = {}
        for i in range(N):
            key = round(float(x[i]), 6)
            hit = cache.get(key)
            if hit is None:
                G, W = self.matrix(float(x[i]))
                A = G + np.diag(Cdt)
                A[IDX["AE"], IDX["AE"]] += 2 * W
                hit = (A, W)
                if len(cache) > 6000:
                    cache.clear()
                cache[key] = hit
            A, W = hit
            b = Cdt * T + node_losses(i, T)
            b[IDX["AE"]] += 2 * W * T_amb[i]
            T = np.linalg.solve(A, b)
            out[i + 1] = T
        return out
