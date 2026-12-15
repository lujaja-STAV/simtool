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

A motor model may declare its own network instead (REQ-THERM-051, A.7): :class:`TopologyNetwork`, with the same
integration and the nodes, links and loss allocation of its model file; :func:`build` chooses.
"""
from __future__ import annotations

import numpy as np

from . import topology as topo_mod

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
    """The base network of A.1 (with the optional rotor node RX of REQ-THERM-034)."""
    #: nodes listed in the results, their labels, the number of nodes with mass among them and the outer air index
    names = NODES
    labels = LABELS
    idx = IDX
    n_mass = len(MASS_NODES)
    ae = IDX["AE"]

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

    def split(self, Is2, Ir2, motor, P_fe, P_hs, P_hr, P_add, P_fric, T_prev) -> tuple[np.ndarray, dict]:
        """Node losses of one step (A.3): the copper losses with the temperature of their node at the start of the
        step; harmonic losses already split into stator ``P_hs`` and rotor ``P_hr`` (K_HR or the curve of
        REQ-THERM-052). Returns (vector of node powers, losses by type)."""
        p = self.p
        T = T_prev
        cs_ws, cr_rb = motor.copper(Is2, Ir2, T[IDX["WS"]], T[IDX["RB"]])
        cs_we, cr_rr = motor.copper(Is2, Ir2, T[IDX["WE"]], T[IDX["RR"]])
        P = np.zeros(self.N)
        P[IDX["WS"]] = p["PHI"] * cs_ws + P_hs
        P[IDX["WE"]] = (1 - p["PHI"]) * cs_we
        P[IDX["RB"]] = p["KB"] * cr_rb + P_hr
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
        other nodes derived from them; or the nodes with mass given directly. The two air nodes start at the ambient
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
        ``node_losses(i, T_old)`` gives the node powers of step i."""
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
                A[self.ae, self.ae] += 2 * W
                hit = (A, W)
                if len(cache) > 6000:
                    cache.clear()
                cache[key] = hit
            A, W = hit
            b = Cdt * T + node_losses(i, T)
            b[self.ae] += 2 * W * T_amb[i]
            T = np.linalg.solve(A, b)
            out[i + 1] = T
        return out


class TopologyNetwork(Network):
    """Network declared in the motor model file (REQ-THERM-051, A.7): nodes with mass, air nodes without mass,
    conduction and convection links, allocation of every loss type, result temperatures and initial state. The outer
    air AE keeps the ventilation link to the ambient of A.1; integration as A.2."""

    def __init__(self, p: dict, topology: dict):
        problems, t = topo_mod.check(topology)
        if not problems:
            problems = topo_mod.validate(t, p)
        if problems:
            raise ValueError("Thermal network of the model: " + "; ".join(problems))
        self.p, self.t = p, t
        self.n_max = float(p["n_max"])
        if self.n_max <= 0:
            raise ValueError("Thermal network: n_max must be positive")
        self.names = list(t["nodes"]) + list(t["air"])
        self.labels = dict(t["labels"])
        self.n_mass = len(t["nodes"])
        self.idx = {k: i for i, k in enumerate(self.names)}
        self.ae = self.idx[topo_mod.OUTER_AIR]
        self.N = len(self.names)
        self.C = np.array([float(p["C_" + k]) for k in t["nodes"]] + [0.0] * len(t["air"]))
        if np.any(self.C[:self.n_mass] <= 0):
            raise ValueError("Thermal network: every thermal capacity must be positive")
        bad = [k for _, _, k in t["conduction"] if float(p[k]) < 0] + \
            [k + s for _, _, k in t["convection"] for s in "01" if float(p[k + s]) < 0]
        if bad:
            raise ValueError(f"Thermal network: conductances must not be negative ({', '.join(bad)})")
        self.cond = [(self.idx[a], self.idx[b], float(p[k])) for a, b, k in t["conduction"]]
        self.conv = [(self.idx[a], self.idx[b], float(p[k + "0"]), float(p[k + "1"])) for a, b, k in t["convection"]]
        # shares of each loss type: arrays of (node index, share)
        self.alloc = {lt: [(self.idx[k], e(p)) for k, e in sec.items()] for lt, sec in t["losses"].items()}
        self.weights = {r: [(self.idx[k], e(p)) for k, e in sec.items()] for r, sec in t["results"].items()}

    def matrix(self, x: float) -> tuple[np.ndarray, float]:
        p = self.p
        u = x ** p["U_EXP"]
        G = np.zeros((self.N, self.N))
        for i, j, g in self.cond:
            G[i, i] += g
            G[j, j] += g
            G[i, j] -= g
            G[j, i] -= g
        for i, j, g0, g1 in self.conv:
            g = g0 + g1 * u
            G[i, i] += g
            G[j, j] += g
            G[i, j] -= g
            G[j, i] -= g
        return G, p["W0"] + p["W1"] * x

    def split(self, Is2, Ir2, motor, P_fe, P_hs, P_hr, P_add, P_fric, T_prev) -> tuple[np.ndarray, dict]:
        P = np.zeros(self.N)
        cu1 = cu2 = 0.0
        for i, s in self.alloc["stator_copper"]:
            c = s * float(motor.copper(Is2, 0.0, T_prev[i], 20.0)[0])
            P[i] += c
            cu1 += c
        for i, s in self.alloc["rotor_copper"]:
            c = s * float(motor.copper(0.0, Ir2, 20.0, T_prev[i])[1])
            P[i] += c
            cu2 += c
        for lt, val in (("iron", P_fe), ("harmonic_stator", P_hs), ("harmonic_rotor", P_hr),
                        ("additional", P_add), ("friction", P_fric)):
            for i, s in self.alloc[lt]:
                P[i] += s * val
        return P, {"P_cu1": cu1, "P_cu2": cu2}

    def results(self, T: np.ndarray, T_amb) -> dict:
        T = np.atleast_2d(T)
        T_amb = np.broadcast_to(np.asarray(T_amb, float), T.shape[:1])
        out = {key: sum(w * T[:, i] for i, w in self.weights[r]) for key, r in
               (("winding", "winding"), ("rotor_avg", "rotor"), ("yoke_avg", "yoke"))}
        out["outlet_air"] = 2 * T[:, self.ae] - T_amb
        return out

    def initial(self, T_amb: float, given: dict | None = None, nodes: dict | None = None) -> np.ndarray:
        """Start temperatures: cold; the given Ts, Ty, Tr with every node from its expression (A.7); or the nodes
        with mass given directly (those not given at the ambient). Air nodes start at the ambient."""
        Ta = float(T_amb)
        T0 = np.full(self.N, Ta)
        mass = self.t["nodes"]
        if nodes and any(nodes.get(k) not in (None, "") for k in mass):
            for k in mass:
                if nodes.get(k) not in (None, ""):
                    T0[self.idx[k]] = float(nodes[k])
            return T0
        g = {k: float(v) for k, v in (given or {}).items() if v not in (None, "")}
        if not g:
            return T0
        env = {**self.p, "Ts": g.get("winding", Ta), "Ty": g.get("yoke", Ta), "Tr": g.get("rotor", Ta), "Ta": Ta}
        for k, e in self.t["initial"].items():
            T0[self.idx[k]] = e(env)
        return T0


def build(p: dict, topology: dict | None = None) -> Network:
    """The network of a motor model: its own (``topology`` section of the model file) or the base one."""
    return TopologyNetwork(p, topology) if topology else Network(p)
