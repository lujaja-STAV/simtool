"""Multiconductor line section between two positions.

'exact' model: solution of the distributed line (telegrapher's equations
in matrix form), exact at any frequency and length:

    M = Z'·Y' = T Λ T⁻¹,   s = √Λ
    Y11 = Z'⁻¹ T diag(s·coth(s·l)) T⁻¹
    Y12 = −Z'⁻¹ T diag(s·csch(s·l)) T⁻¹

'pi' model: cascade of π cells (Z'·dx in series, Y'·dx/2 in parallel),
reduced to the ends. It is the model the time-domain solver will use and it
checks the exact one.
"""
from __future__ import annotations

import numpy as np

from ..conductors import ConductorSet
from .base import Stamp, Volt


def _g_functions(s: np.ndarray, length: float) -> tuple[np.ndarray, np.ndarray]:
    """s·coth(s·l) and s·csch(s·l) evaluated in a stable way (including s → 0)."""
    x = s * length
    g1 = np.empty_like(x)
    g2 = np.empty_like(x)
    small = np.abs(x) < 1e-4
    xs = x[small]
    g1[small] = (1 + xs ** 2 / 3) / length
    g2[small] = (1 - xs ** 2 / 6) / length
    xb, sb = x[~small], s[~small]
    e2 = np.exp(-2 * xb)
    g1[~small] = sb * (1 + e2) / (1 - e2)
    g2[~small] = sb * 2 * np.exp(-xb) / (1 - e2)
    return g1, g2


_CACHE: dict = {}   # blocks by (conductors, length, f, model): equal sections repeat


class LineSection:
    def __init__(self, conductors: ConductorSet, x0: float, x1: float,
                 left: list[str], right: list[str], model: str = "exact",
                 pi_cells_per_km: float = 20.0):
        if x1 <= x0:
            raise ValueError("Line section of zero or negative length")
        self.cs = conductors
        self.x0, self.x1 = x0, x1
        self.left, self.right = list(left), list(right)
        self.model = model
        self.pi_cells = max(1, int(np.ceil((x1 - x0) / 1000.0 * pi_cells_per_km)))
        self.name = f"section {x0:.0f}–{x1:.0f} m"

    @property
    def length(self) -> float:
        return self.x1 - self.x0

    # ------------------------------------------------------------- matrices
    def blocks(self, f: float) -> tuple[np.ndarray, np.ndarray]:
        """Blocks Y11 (= Y22) and Y12 (= Y21) of the nodal admittance of the section."""
        key = (self.cs, round(self.length, 6), float(f), self.model, self.pi_cells)
        hit = _CACHE.get(key)
        if hit is None:
            if len(_CACHE) > 20000:
                _CACHE.clear()
            hit = _CACHE[key] = self._compute_blocks(f)
        return hit

    def _compute_blocks(self, f: float) -> tuple[np.ndarray, np.ndarray]:
        if self.model == "pi":
            return self._pi_blocks(f, self.pi_cells)
        Z = self.cs.Zp(f)
        Yp = self.cs.Yp(f)
        lam, T = np.linalg.eig(Z @ Yp)
        if np.linalg.cond(T) > 1e8:  # autovalores casi repetidos: celdas π finas
            return self._pi_blocks(f, max(self.pi_cells, 200))
        s = np.sqrt(lam.astype(complex))
        g1, g2 = _g_functions(s, self.length)
        Tinv = np.linalg.inv(T)
        Zinv = np.linalg.inv(Z)
        Y11 = Zinv @ (T * g1) @ Tinv
        Y12 = -Zinv @ (T * g2) @ Tinv
        return Y11, Y12

    def stamp(self, f: float, sources: bool = True, omit_port: bool = False) -> list[Stamp]:
        Y11, Y12 = self.blocks(f)
        Y = np.block([[Y11, Y12], [Y12, Y11]])
        return [Stamp(self.left + self.right, Y)]

    def end_currents(self, f: float, V: Volt) -> tuple[np.ndarray, np.ndarray]:
        """Currents flowing in the +x direction at the left and right ends."""
        Y11, Y12 = self.blocks(f)
        v1 = np.array([V(k) for k in self.left])
        v2 = np.array([V(k) for k in self.right])
        i_left_in = Y11 @ v1 + Y12 @ v2        # enters the section from the left
        i_right_in = Y12 @ v1 + Y11 @ v2       # enters the section from the right
        return i_left_in, -i_right_in

    # ------------------------------------------------------------- privados
    def _pi_blocks(self, f: float, cells: int) -> tuple[np.ndarray, np.ndarray]:
        n = self.cs.n
        dx = self.length / cells
        ys = np.linalg.inv(self.cs.Zp(f) * dx)
        yp = self.cs.Yp(f) * dx / 2
        N = (cells + 1) * n
        Yfull = np.zeros((N, N), complex)
        for c in range(cells):
            a = slice(c * n, (c + 1) * n)
            b = slice((c + 1) * n, (c + 2) * n)
            Yfull[a, a] += ys + yp
            Yfull[b, b] += ys + yp
            Yfull[a, b] -= ys
            Yfull[b, a] -= ys
        ends = np.r_[np.arange(n), np.arange(N - n, N)]
        inner = np.arange(n, N - n)
        if inner.size:
            Yee = Yfull[np.ix_(ends, ends)]
            Yei = Yfull[np.ix_(ends, inner)]
            Yii = Yfull[np.ix_(inner, inner)]
            Yred = Yee - Yei @ np.linalg.solve(Yii, Yei.T)
        else:
            Yred = Yfull
        return Yred[:n, :n], Yred[:n, n:]
