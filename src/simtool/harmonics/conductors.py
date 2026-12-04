"""Set of longitudinal conductors of the track (catenary, rails...).

Multiconductor line model with remote earth as reference:
  Z'(f) = R'(f) + jω L'      (ohm/m, n×n matrix)
  Y'(f) = G' + jω C'         (S/m,   n×n matrix)

R'(f) = R_dc + kR·√f on the diagonal (skin effect in the steel rail);
the internal reactance kX·√f is added to the imaginary part. L' is the matrix of
self and mutual inductances with earth return (constant with frequency in
this version). G' holds the rail–earth and rail–rail leakage (ballast).

The conductors are a named list: a single track is [ocl, rail1, rail2]
and a double track is simply [ocl1, r1a, r1b, ocl2, r2a, r2b] with their mutuals.
"""
from __future__ import annotations

import math

import numpy as np

KM = 1000.0


class ConductorSet:
    def __init__(self, names, R_dc, kR, kX, L, G, C):
        self.names = list(names)
        n = len(self.names)
        self.R_dc = np.asarray(R_dc, float).reshape(n)
        self.kR = np.asarray(kR, float).reshape(n)
        self.kX = np.asarray(kX, float).reshape(n)
        self.L = np.asarray(L, float).reshape(n, n)
        self.G = np.asarray(G, float).reshape(n, n)
        self.C = np.asarray(C, float).reshape(n, n)
        self._check()

    # ------------------------------------------------------------------ API
    @property
    def n(self) -> int:
        return len(self.names)

    def index(self, name: str) -> int:
        try:
            return self.names.index(name)
        except ValueError:
            raise KeyError(f"Conductor '{name}' not defined ({self.names})") from None

    def Zp(self, f: float) -> np.ndarray:
        """Series impedance per unit length (ohm/m)."""
        sf = math.sqrt(f)
        R = np.diag(self.R_dc + self.kR * sf)
        X = np.diag(self.kX * sf) + 2 * math.pi * f * self.L
        return R + 1j * X

    def Yp(self, f: float) -> np.ndarray:
        """Shunt admittance per unit length (S/m)."""
        return self.G + 1j * 2 * math.pi * f * self.C

    # ------------------------------------------------------------ file
    @classmethod
    def from_dict(cls, d: dict) -> "ConductorSet":
        names = list(d["names"])
        n = len(names)
        idx = {nm: i for i, nm in enumerate(names)}

        def per_cond(key, default=0.0):
            out = np.full(n, default)
            for nm, v in (d.get(key) or {}).items():
                out[idx[nm]] = float(v)
            return out

        R_dc = per_cond("R_dc_ohm_per_km") / KM
        kR = np.zeros(n)
        kX = np.zeros(n)
        for nm, v in (d.get("skin_ohm_per_km_sqrtHz") or {}).items():
            if isinstance(v, dict):
                kR[idx[nm]] = float(v.get("kR", 0.0))
                kX[idx[nm]] = float(v.get("kX", v.get("kR", 0.0)))
            else:
                kR[idx[nm]] = kX[idx[nm]] = float(v)
        kR /= KM
        kX /= KM

        L = np.asarray(d["L_mH_per_km"], float) * 1e-3 / KM
        if L.shape != (n, n):
            raise ValueError(f"L_mH_per_km must be {n}×{n}")

        G = np.zeros((n, n))
        for nm, r in (d.get("to_earth_resistance_ohm_km") or {}).items():
            G[idx[nm], idx[nm]] += 1.0 / (float(r) * KM)
        for a, b, r in d.get("between_resistance_ohm_km") or []:
            g = 1.0 / (float(r) * KM)
            i, j = idx[a], idx[b]
            G[i, i] += g
            G[j, j] += g
            G[i, j] -= g
            G[j, i] -= g

        C = np.zeros((n, n))
        for nm, c in (d.get("C_to_earth_nF_per_km") or {}).items():
            C[idx[nm], idx[nm]] += float(c) * 1e-9 / KM

        return cls(names, R_dc, kR, kX, L, G, C)

    # ------------------------------------------------------------ privados
    def _check(self):
        if len(set(self.names)) != len(self.names):
            raise ValueError("Repeated conductor names")
        if "earth" in self.names:
            raise ValueError("'earth' is the reference and cannot be a conductor")
        if not np.allclose(self.L, self.L.T):
            raise ValueError("The L matrix must be symmetric")
        if np.any(np.linalg.eigvalsh(self.L) <= 0):
            raise ValueError("The L matrix must be positive definite")
        if np.any(self.R_dc <= 0):
            raise ValueError("Every conductor needs R_dc > 0")
