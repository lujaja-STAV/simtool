"""Solvers: harmonic analysis per frequency, impedance scans and DC load flow.

They all assemble the same nodal matrix from the stamps of sections and
elements, with remote earth as reference. A minimum conductance to earth
is added at every node (GMIN) so that floating parts of the network
(e.g. floating negative) do not make the matrix singular.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spla

from .components import EARTH, Component, Stamp
from .network import RailNetwork

GMIN = 1e-7  # S


def _solve(net: RailNetwork, stamps: list[Stamp], extra_b: dict[str, complex] | None = None) -> np.ndarray:
    n = len(net.nodes)
    rows, cols, vals = [np.arange(n)], [np.arange(n)], [np.full(n, GMIN, complex)]
    b = np.zeros(n, complex)
    index = net.index
    for st in stamps:
        idx = np.array([-1 if k == EARTH else index[k] for k in st.nodes])
        ok = idx >= 0
        ii = idx[ok]
        if st.I is not None:
            np.add.at(b, ii, st.I[ok])
        Y = st.Y[np.ix_(ok, ok)]
        rows.append(np.repeat(ii, ii.size))
        cols.append(np.tile(ii, ii.size))
        vals.append(Y.ravel())
    for k, v in (extra_b or {}).items():
        if k != EARTH:
            b[index[k]] += v
    A = sp.csc_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))), shape=(n, n))
    return spla.spsolve(A, b)


def _voltage_fn(net: RailNetwork, v: np.ndarray):
    def V(key: str) -> complex:
        return 0j if key == EARTH else complex(v[net.index[key]])
    return V


# ===========================================================================
@dataclass
class HarmonicSolution:
    net: RailNetwork
    freqs: np.ndarray
    V: np.ndarray                         # (n_f, n_nodos), fasores RMS
    _cache: dict = field(default_factory=dict, repr=False)

    def _V(self, i: int):
        return _voltage_fn(self.net, self.V[i])

    def voltage(self, ref: str) -> np.ndarray:
        key = ref if (ref in self.net.index or ref == EARTH) else self.net.resolve(ref, None)
        return np.zeros(len(self.freqs), complex) if key == EARTH else self.V[:, self.net.index[key]]

    def element(self, name: str) -> dict[str, np.ndarray]:
        """Quantities of the element (currents, voltages) at all frequencies."""
        if name not in self._cache:
            e = self.net.element(name)
            per_f = [e.results(f, self._V(i)) for i, f in enumerate(self.freqs)]
            keys = per_f[0].keys() if per_f else []
            self._cache[name] = {k: np.array([r[k] for r in per_f]) for k in keys}
        return self._cache[name]

    def profile(self, cond: str, f: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Voltage to earth and current (+x) along a conductor, at frequency f."""
        i = int(np.argmin(np.abs(self.freqs - f)))
        return _profile(self.net, cond, self.freqs[i], self._V(i))


def _profile(net: RailNetwork, cond: str, f: float, V):
    c = net.conductors.index(cond)
    xs, vs, cs = [], [], []
    for s in net.sections:
        il, ir = s.end_currents(f, V)
        xs += [s.x0, s.x1]
        vs += [V(s.left[c]), V(s.right[c])]
        cs += [il[c], ir[c]]
    return np.array(xs), np.array(vs), np.array(cs)


class HarmonicSolver:
    """Linear harmonic analysis: solves Y(f)·V = I at each frequency."""

    def __init__(self, net: RailNetwork):
        self.net = net

    def frequencies(self, f_max: float) -> np.ndarray:
        fs = [e.source_frequencies(f_max) for e in self.net.elements]
        fs = np.concatenate([f for f in fs if f.size] or [np.empty(0)])
        return np.unique(np.round(fs, 6))

    def stamps(self, f: float, sources: bool = True, omit_port: str | None = None) -> list[Stamp]:
        st = [x for s in self.net.sections for x in s.stamp(f)]
        for e in self.net.elements:
            st += e.stamp(f, sources=sources, omit_port=(e.name == omit_port))
        return st

    def solve(self, freqs=None, f_max: float | None = None) -> HarmonicSolution:
        if freqs is None:
            if f_max is None:
                raise ValueError("Give freqs or f_max")
            freqs = self.frequencies(f_max)
        freqs = np.asarray(freqs, float)
        V = np.array([_solve(self.net, self.stamps(f)) for f in freqs]) if freqs.size \
            else np.zeros((0, len(self.net.nodes)), complex)
        return HarmonicSolution(self.net, freqs, V)

    def impedance_scan(self, freqs, port: str | tuple[str, str]) -> np.ndarray:
        """Impedance seen at a port with all the sources switched off.

        `port` is the name of an element (its natural port is used and its own
        impedance is removed, e.g. the network seen by a vehicle) or a
        pair of node references (a, b).
        """
        if isinstance(port, str):
            e = self.net.element(port)
            if e.port() is None:
                raise ValueError(f"{port} has no port defined")
            a, b = e.port()
            omit = port
        else:
            a, b = (r if (r in self.net.index or r == EARTH) else self.net.resolve(r, None) for r in port)
            omit = None
        Z = []
        for f in np.asarray(freqs, float):
            v = _solve(self.net, self.stamps(f, sources=False, omit_port=omit), {a: 1.0, b: -1.0})
            V = _voltage_fn(self.net, v)
            Z.append(V(a) - V(b))
        return np.array(Z)


# ===========================================================================
@dataclass
class DCSolution:
    net: RailNetwork
    v: np.ndarray
    states: dict[str, dict]
    iterations: int
    converged: bool

    def V(self, key: str) -> float:
        return _voltage_fn(self.net, self.v)(key).real

    def element(self, name: str) -> dict[str, float]:
        e = self.net.element(name)
        return e.dc_results(_voltage_fn(self.net, self.v), self.states[name])

    def profile(self, cond: str):
        x, v, i = _profile(self.net, cond, 0.0, _voltage_fn(self.net, self.v))
        return x, v.real, i.real


class DCLoadFlow:
    """DC load flow: substations with diode and constant-power vehicles."""

    def __init__(self, net: RailNetwork):
        self.net = net

    def solve(self, max_iter: int = 200, tol: float = 1e-6) -> DCSolution:
        states = {e.name: e.dc_init() for e in self.net.elements}
        v = None
        converged = False
        it = 0
        for it in range(1, max_iter + 1):
            st = [x for s in self.net.sections for x in s.stamp(0.0)]
            for e in self.net.elements:
                st += e.dc_stamp(states[e.name])
            v = _solve(self.net, st)
            V = _voltage_fn(self.net, v)
            change = max([e.dc_update(V, states[e.name]) for e in self.net.elements] or [0.0])
            if change < tol:
                converged = True
                break
        return DCSolution(self.net, v, states, it, converged)
