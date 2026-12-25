"""Input circuit of the vehicle seen from the pantograph, derived from the power architecture (REQ-HARM-024).

The circuit between the pantograph and the return is built from the **actual connections** of the architecture
graph, not by adding parameters by type:

- every port of every component is a terminal; a connection without cable is ideal (the two ports are the same
  node), and so are the ports of an ideal component (battery distribution) and the three ports of a DC link;
- a **line filter** is a series R–L branch between its input and its output, with its filter capacitance C from the
  output to the return;
- a **DC link** is a capacitance C from its node to the return;
- a **power cable** (REQ-VEH-028) on a line-side or DC connection is a series R–L branch (loop values, REQ-VEH-031);
- the **traction inverters** are the harmonic current sources: they inject at the node where their DC port is
  connected (REQ-HARM-012);
- every other component is not part of the passive input circuit; what is not connected to the pantograph through
  these elements is left out, with a warning.

The network is solved by nodal analysis, so any drawn arrangement (series, parallel, mixed, several stages) gives the
right impedance and transfer function. :meth:`Circuit.reduce` also reduces it by series and parallel combinations
to the equivalent R, L and C and lists every step, so that the user can check them.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from ..core.impedance import INF, Capacitor, Impedance, Inductor, Resistor
from ..core.library import arch_type, defaults, port_kind
from . import cables as cab

#: Smallest series impedance kept as a branch (Ω); a smaller one is an ideal connection.
Z_MIN = 1e-12
#: Impedance used for a short-circuited pantograph (Ω).
Z_SHORT = 1e-6


def _num(params: dict, key: str) -> float:
    v = params.get(key)
    try:
        return float(v) if v not in (None, "") else 0.0
    except (TypeError, ValueError):
        raise ValueError(f"Parameter {key} = {v!r} is not a number") from None


class _Union:
    def __init__(self):
        self.p = {}

    def find(self, x):
        self.p.setdefault(x, x)
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[rb] = ra


@dataclass
class Circuit:
    """Passive network between the pantograph (node ``P``) and the return (ground)."""
    names: list                                   # label of every circuit node
    P: int
    branches: list                                # dicts: a, b, R (Ω), L (H), name, kind
    shunts: dict                                  # node → {"C": F, "names": [...]}
    sources: dict                                 # node → weight of the converters injecting there (sum 1)
    n_cables: int = 0
    warnings: list = field(default_factory=list)
    converters: list = field(default_factory=list)  # one per motor converter: id, name, node, params (REQ-HARM-026)

    # ------------------------------------------------------------------ nodal analysis
    def _matrices(self, f: np.ndarray, extra_P: np.ndarray | None = None) -> np.ndarray:
        n = len(self.names)
        w = 2 * np.pi * np.asarray(f, float)
        Y = np.zeros((len(w), n, n), complex)
        for b in self.branches:
            y = 1.0 / (b["R"] + 1j * w * b["L"])
            a, c = b["a"], b["b"]
            Y[:, a, a] += y
            Y[:, c, c] += y
            Y[:, a, c] -= y
            Y[:, c, a] -= y
        for k, s in self.shunts.items():
            Y[:, k, k] += shunt_admittance(w, s)
        if extra_P is not None:
            Y[:, self.P, self.P] += extra_P
        return Y

    def injection(self, f, R_term: float = 0.0, L_term: float = 0.0, extra: dict | None = None) -> dict:
        """One injection per converter (REQ-HARM-026): ``H[:, k]`` is the line current per ampere injected by
        converter k at its own node, and ``Zc[:, j, k]`` the voltage at the node of converter j per ampere injected by
        converter k (transfer impedances, for the converter–circuit interaction, REQ-HARM-032). ``extra``: node →
        admittance array added at that node (the converters as passive elements, REQ-HARM-033). The pantograph is
        closed on R_term + jωL_term (a short circuit when both are zero)."""
        f = np.atleast_1d(np.asarray(f, float))
        nc = len(self.converters)
        H = np.zeros((len(f), nc), complex)
        Zc = np.zeros((len(f), nc, nc), complex)
        if not nc:
            return {"H": H, "Zc": Zc}
        fe = np.where(f > 0, f, 1e-3)                         # DC: the capacitors are open, the resistances remain
        w = 2 * np.pi * fe
        zt = R_term + 1j * w * L_term
        yt = 1.0 / np.where(np.abs(zt) < Z_SHORT, Z_SHORT, zt)
        Y = self._matrices(fe, extra_P=yt)
        for node, y in (extra or {}).items():
            Y[:, node, node] += np.asarray(y)
        rhs = np.zeros((len(f), len(self.names), nc), complex)
        cols = [c["node"] for c in self.converters]
        for k, nd in enumerate(cols):
            rhs[:, nd, k] = 1.0
        v = np.linalg.solve(Y, rhs)
        H = yt[:, None] * v[:, self.P, :]
        Zc = v[:, cols, :]
        H[f <= 0] = 1.0
        return {"H": H, "Zc": Zc}

    def Z_array(self, f) -> np.ndarray:
        """Input impedance seen from the pantograph, Z(f); infinite at f = 0 and for a floating circuit."""
        f = np.atleast_1d(np.asarray(f, float))
        out = np.full(len(f), INF, complex)
        ok = f > 0
        if ok.any():
            Y = self._matrices(f[ok])
            rhs = np.zeros((int(ok.sum()), len(self.names), 1), complex)
            rhs[:, self.P, 0] = 1.0
            try:
                v = np.linalg.solve(Y, rhs)
                out[ok] = v[:, self.P, 0]
            except np.linalg.LinAlgError:
                pass
        return out

    def Z(self, f: float) -> complex:
        return complex(self.Z_array([f])[0])

    def transfer(self, f, R_term: float = 0.0, L_term: float = 0.0) -> np.ndarray:
        """Current transfer function H(f) = I_line / I_converters of the input circuit (REQ-HARM-012/018): the
        converters inject their current at their node of the DC bus and the pantograph is closed on R_term + jωL_term
        (a short circuit when both are zero)."""
        f = np.atleast_1d(np.asarray(f, float))
        H = np.ones(len(f), complex)                      # DC: the whole current goes to the line
        ok = f > 0
        if ok.any():
            w = 2 * np.pi * f[ok]
            zt = R_term + 1j * w * L_term
            yt = 1.0 / np.where(np.abs(zt) < Z_SHORT, Z_SHORT, zt)
            Y = self._matrices(f[ok], extra_P=yt)
            rhs = np.zeros((int(ok.sum()), len(self.names), 1), complex)
            for k, wt in self.sources.items():
                rhs[:, k, 0] += wt
            try:
                v = np.linalg.solve(Y, rhs)
                H[ok] = yt * v[:, self.P, 0]
            except np.linalg.LinAlgError:
                H[ok] = 1.0
        return H

    def resonance_Hz(self, f_min: float = 0.1, f_max: float = 1e5) -> float | None:
        """Lowest series resonance of the input circuit: the first frequency where the reactance changes from
        capacitive to inductive (for one L–C stage, 1/(2π√LC))."""
        f = np.logspace(math.log10(f_min), math.log10(f_max), 4000)
        x = self.Z_array(f).imag
        idx = np.where((x[:-1] < 0) & (x[1:] >= 0))[0]
        if not len(idx):
            return None
        lo, hi = f[idx[0]], f[idx[0] + 1]
        for _ in range(60):
            mid = math.sqrt(lo * hi)
            if self.Z(mid).imag < 0:
                lo = mid
            else:
                hi = mid
        return math.sqrt(lo * hi)

    def total_C(self) -> float:
        return sum(s["C"] for s in self.shunts.values())

    # ------------------------------------------------------------------ equivalent values
    def reduce(self) -> dict:
        """Series and parallel reductions down to the equivalent R, L and C, with every step listed.

        Parallel branches combine as R = 1/Σ(1/R) and L = 1/Σ(1/L) (exact for identical branches, and for the L and
        R limits of any branches); series branches add. When the circuit has a single stage (one series branch from
        the pantograph to one node that holds all the capacitance and the converters), the values are exact and
        ``reducible`` is true; otherwise the circuit is solved as it is and the values are indicative."""
        br = [dict(b) for b in self.branches]
        keep = {self.P, *self.sources}
        steps: list[str] = []

        def par(x, y):
            return 0.0 if (x == 0 or y == 0) else 1.0 / (1.0 / x + 1.0 / y)

        def fmt(b):
            return f"R = {b['R'] * 1e3:.3g} mΩ, L = {b['L'] * 1e3:.4g} mH"

        changed = True
        while changed:
            changed = False
            for i in range(len(br)):
                for j in range(i + 1, len(br)):
                    if {br[i]["a"], br[i]["b"]} == {br[j]["a"], br[j]["b"]}:
                        a, b = br[i], br[j]
                        new = {"a": a["a"], "b": a["b"], "R": par(a["R"], b["R"]), "L": par(a["L"], b["L"]),
                               "name": f"{a['name']} ∥ {b['name']}", "kind": "parallel"}
                        steps.append(f"{a['name']} and {b['name']} are in parallel between {self.names[a['a']]} and "
                                     f"{self.names[a['b']]}: {fmt(new)}")
                        br = [x for k, x in enumerate(br) if k not in (i, j)] + [new]
                        changed = True
                        break
                if changed:
                    break
            if changed:
                continue
            for node in range(len(self.names)):
                if node in keep or node in self.shunts:
                    continue
                inc = [k for k, x in enumerate(br) if node in (x["a"], x["b"])]
                if len(inc) == 2:
                    a, b = br[inc[0]], br[inc[1]]
                    ends = [e for x in (a, b) for e in (x["a"], x["b"]) if e != node]
                    if len(ends) == 2 and ends[0] != ends[1]:
                        new = {"a": ends[0], "b": ends[1], "R": a["R"] + b["R"], "L": a["L"] + b["L"],
                               "name": f"{a['name']} + {b['name']}", "kind": "series"}
                        steps.append(f"{a['name']} and {b['name']} are in series through {self.names[node]}: {fmt(new)}")
                        br = [x for k, x in enumerate(br) if k not in inc] + [new]
                        changed = True
                        break
        C = self.total_C()
        nodes_left = {e for x in br for e in (x["a"], x["b"])}
        shunt_nodes = set(self.shunts)
        reducible = (len(br) == 1 and nodes_left == {self.P, *shunt_nodes} and len(shunt_nodes) == 1
                     and set(self.sources) <= shunt_nodes)
        warnings = list(self.warnings)
        if reducible:
            b = br[0]
            R, L = b["R"], b["L"]
            steps.append(f"Equivalent between the pantograph and the DC bus: R = {R * 1e3:.4g} mΩ, L = {L * 1e3:.4g} mH; "
                         f"capacitance at the DC bus: C = {C * 1e3:.4g} mF "
                         f"({', '.join(n for s in self.shunts.values() for n in s['names'])}).")
        else:
            hi = 1e7
            L = float(self.Z(hi).imag / (2 * math.pi * hi))
            f_r = self.resonance_Hz()
            R = float(self.Z(f_r).real) if f_r else float(self.Z(hi).real)
            warnings.append("The input circuit has more than one stage or the capacitances are at different nodes: it "
                            "cannot be reduced to a single series R–L and a capacitance. The impedance and the transfer "
                            "function are solved on the circuit as drawn; the equivalent R, L and C below are "
                            "indicative (L at high frequency, R at the resonance, C the sum of all the capacitances).")
        return {"reducible": reducible, "R_ohm": R, "L_mH": L * 1e3, "C_mF": C * 1e3, "steps": steps,
                "warnings": warnings}

    def primitives(self) -> list[Impedance]:
        out: list[Impedance] = []
        for b in self.branches:
            if b["R"] > 0:
                out.append(Resistor(b["R"]))
            if b["L"] > 0:
                out.append(Inductor(b["L"]))
        out += [Capacitor(s["C"]) for s in self.shunts.values() if s["C"] > 0]
        return out


def shunt_admittance(w, s: dict) -> np.ndarray:
    """Admittance of a capacitor node to the return: C with its ESR and ESL in series (REQ-HARM-028), or pure C."""
    w = np.asarray(w, float)
    if s.get("parts"):
        return sum(shunt_admittance(w, p) for p in s["parts"])
    C, R, L = s["C"], s.get("R", 0.0), s.get("L", 0.0)
    if not R and not L:
        return 1j * w * C
    with np.errstate(divide="ignore"):
        z = R + 1j * w * L + 1.0 / (1j * np.where(w > 0, w, 1e-12) * C)
    return 1.0 / z


class NodalImpedance(Impedance):
    """The input circuit as an impedance of the harmonic network (REQ-HARM-024)."""

    def __init__(self, circuit: Circuit):
        self.circuit = circuit

    def Z(self, f):
        return self.circuit.Z(f)

    def primitives(self):
        return self.circuit.primitives()

    def describe(self):
        return f"vehicle input circuit ({len(self.circuit.branches)} series branches, {len(self.circuit.shunts)} capacitor nodes)"


def build(project: dict, ideal_cables: bool = False) -> Circuit:
    """Input circuit of the project vehicle from its architecture; ValueError when it cannot be built. With
    ``ideal_cables`` every power cable is an ideal connection (no R, L or C, REQ-HARM-039)."""
    arch = project.get("architecture") or {}
    nodes = {}
    for n in arch.get("nodes") or []:
        nodes[n["id"]] = {**n, "name": n.get("name") or n["id"],
                          "params": {**defaults(n.get("type")), **(n.get("params") or {})}}
        if n.get("type") == "traction_inverter":                     # with a converter model, its values win (REQ-HARM-040)
            from ..harmonics.convfile import effective
            nodes[n["id"]]["params"] = effective(nodes[n["id"]]["params"])
    if not any(n["type"] == "pantograph" for n in nodes.values()):
        raise ValueError("The architecture needs a pantograph to build the vehicle input circuit")
    uf = _Union()

    def port(nid, p):
        return (nid, p)

    for n in nodes.values():
        t = arch_type(n["type"])
        for p in (t or {}).get("ports", []):
            uf.find(port(n["id"], p["id"]))
        if (t or {}).get("effect") == "ideal":     # REQ-VEH-023/024
            uf.union(port(n["id"], "in"), port(n["id"], "out"))
        elif n["type"] == "dc_link":
            uf.union(port(n["id"], "a"), port(n["id"], "b"))
            uf.union(port(n["id"], "a"), port(n["id"], "c"))
    pants = [n for n in nodes.values() if n["type"] == "pantograph"]
    for p in pants[1:]:
        uf.union(port(pants[0]["id"], "out"), port(p["id"], "out"))

    lib = cab.library()
    raw: list[dict] = []                                     # series branches between ports
    for n in nodes.values():
        if n["type"] == "line_filter":
            R, L = _num(n["params"], "R_mohm") * 1e-3, _num(n["params"], "L_mH") * 1e-3
            if R <= Z_MIN and L <= 0:
                uf.union(port(n["id"], "in"), port(n["id"], "out"))
            else:
                raw.append({"pa": port(n["id"], "in"), "pb": port(n["id"], "out"), "R": R, "L": L, "name": n["name"],
                            "kind": "line_filter"})
    n_cables = 0
    cable_c: list = []
    for l in arch.get("links") or []:
        a, b = l["from"], l["to"]
        if a["node"] not in nodes or b["node"] not in nodes:
            continue
        pa, pb = port(a["node"], a["port"]), port(b["node"], b["port"])
        c = l.get("cable")
        kind = port_kind(nodes[a["node"]]["type"], a["port"])
        if c and not ideal_cables and kind in ("hv", "dc"):
            e = cab.equivalent(c, arch, lib)
            R, L = e["R_loop_ohm"], e["L_loop_uH"] * 1e-6
            if e["C_nF"] > 0:                     # shield capacitance (REQ-HARM-023): π model, half at each end
                cable_c.append((pa, pb, e["C_nF"] * 1e-9, c.get("name") or l.get("id")))
            if R > Z_MIN or L > 0:
                raw.append({"pa": pa, "pb": pb, "R": R, "L": L, "name": f"cable {c.get('name') or l.get('id')}",
                            "kind": "cable"})
                n_cables += 1
                continue
        uf.union(pa, pb)

    root = uf.find
    P = root(port(pants[0]["id"], "out"))
    # reachability from the pantograph through the passive elements
    adj: dict = {}
    shunt_el: dict = {}
    for n in nodes.values():
        if n["type"] == "dc_link":
            shunt_el.setdefault(root(port(n["id"], "a")), []).append(
                (n, _num(n["params"], "C_mF") * 1e-3, _num(n["params"], "ESR_mohm") * 1e-3,
                 _num(n["params"], "ESL_nH") * 1e-9))
        elif n["type"] == "line_filter":
            shunt_el.setdefault(root(port(n["id"], "out")), []).append(
                (n, _num(n["params"], "C_mF") * 1e-3, _num(n["params"], "ESR_mohm") * 1e-3,
                 _num(n["params"], "ESL_nH") * 1e-9))
        elif n["type"] == "traction_inverter" and _num(n["params"], "C_dc_mF") > 0:     # its own DC-link capacitor
            shunt_el.setdefault(root(port(n["id"], "dc")), []).append(
                (n, _num(n["params"], "C_dc_mF") * 1e-3, _num(n["params"], "ESR_mohm") * 1e-3,
                 _num(n["params"], "ESL_nH") * 1e-9))
    for pa, pb, Cc, name in cable_c:
        for end in (pa, pb):
            shunt_el.setdefault(root(end), []).append(({"name": f"cable {name} (half C)"}, Cc / 2, 0.0, 0.0))
    for r in raw:
        adj.setdefault(root(r["pa"]), set()).add(root(r["pb"]))
        adj.setdefault(root(r["pb"]), set()).add(root(r["pa"]))
    seen, stack = {P}, [P]
    while stack:
        for nb in adj.get(stack.pop(), ()):
            if nb not in seen:
                seen.add(nb)
                stack.append(nb)
    warnings = []
    for r in raw:
        if root(r["pa"]) not in seen:
            warnings.append(f"{r['name'][0].upper() + r['name'][1:]} is not connected to the pantograph through the "
                            f"drawn connections and is left out of the input circuit.")
    for k, lst in shunt_el.items():
        if k not in seen:
            for n, c, *_ in lst:
                if c > 0:
                    warnings.append(f"{n['name']} is not connected to the pantograph through the drawn connections and "
                                    f"is left out of the input circuit.")
    order = [P] + sorted(x for x in seen if x != P and x in seen)
    idx = {r: i for i, r in enumerate(order)}
    shunts = {}
    for k, lst in shunt_el.items():
        if k in idx:
            c = sum(x[1] for x in lst)
            if c > 0:
                sh = {"C": c, "names": [x[0]["name"] for x in lst if x[1] > 0]}
                withz = [x for x in lst if x[1] > 0 and (x[2] > 0 or x[3] > 0)]
                if withz:            # capacitors with ESR/ESL in parallel: one equivalent series R–L–C per node
                    if len([x for x in lst if x[1] > 0]) == 1:
                        sh["R"], sh["L"] = withz[0][2], withz[0][3]
                    else:
                        sh["parts"] = [{"C": x[1], "R": x[2], "L": x[3]} for x in lst if x[1] > 0]
                shunts[idx[k]] = sh
    branches = [{"a": idx[root(r["pa"])], "b": idx[root(r["pb"])], "R": r["R"], "L": r["L"], "name": r["name"],
                 "kind": r["kind"]} for r in raw if root(r["pa"]) in idx and root(r["pa"]) != root(r["pb"])]
    # converters: where the DC ports of the traction inverters are connected
    srcs: dict = {}
    convs: list = []
    for n in nodes.values():
        if n["type"] == "traction_inverter":
            k = root(port(n["id"], "dc"))
            if k in idx:
                srcs[idx[k]] = srcs.get(idx[k], 0) + 1
                convs.append({"id": n["id"], "name": n["name"], "node": idx[k], "params": n["params"]})
            else:
                warnings.append(f"{n['name']} is not connected to the pantograph through the drawn connections: its "
                                f"current does not enter the line current.")
    warnings = list(dict.fromkeys(warnings))
    if not shunts:
        raise ValueError("The vehicle input circuit has no capacitance: connect a DC link or a line filter with a "
                         "filter capacitance to the pantograph (through the line filter) in the power architecture")
    if not srcs:                                          # no inverter drawn: the bus with most capacitance
        k = max(shunts, key=lambda x: shunts[x]["C"])
        srcs = {k: 1}
    tot = sum(srcs.values())
    # node labels
    names = []
    for i, r in enumerate(order):
        if i == 0:
            names.append("the pantograph")
        elif i in shunts:
            names.append("the DC bus (" + ", ".join(shunts[i]["names"]) + ")")
        else:
            names.append(f"junction {i}")
    return Circuit(names=names, P=0, branches=branches, shunts=shunts, sources={k: v / tot for k, v in srcs.items()},
                   n_cables=n_cables, warnings=warnings, converters=convs)
