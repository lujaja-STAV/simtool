"""Pulse patterns as tables of switching angles against the modulation index (REQ-HARM-041).

A pattern is a dict ``{"origin": "supplier" | "calculated", "start": …, "rows": [[M, a1, …, aN], …]}`` with M the peak
phase voltage over half the DC voltage and the angles in degrees, in the first quarter of a period with quarter-wave
symmetry (sine reference). ``start`` is the level of the leg from 0° to the first angle:

* ``high`` / ``low`` (two-level): ±1, and every angle toggles it. V_n = ±4/(nπ)·[1 + 2·Σ(−1)^i·cos(n·a_i)];
* ``zero`` (three-level leg): 0, and the angles alternate +1 and 0. V_n = 4/(nπ)·Σ(−1)^(i+1)·cos(n·a_i).

Optimal angles jump at some modulation indices. The rows between two jumps are a *family*: the angles are interpolated
inside a family and never across a jump.
"""
from __future__ import annotations

import math

import numpy as np

STARTS = {"high": "High (two-level)", "low": "Low (two-level)", "zero": "Zero (three-level)"}
ORIGINS = ("supplier", "calculated")
M_MAX = 4 / math.pi
#: a change of an angle between two rows above this (degrees), or an interpolated fundamental off by more than
#: JUMP_M, is a jump to another family
JUMP_DEG, JUMP_M = 8.0, 0.02
#: largest difference accepted between the M of a row and the fundamental of its angles
TOL_M = 0.02
#: harmonics of a three-phase load without neutral, for the current distortion
ORDERS = np.array([n for n in range(5, 200, 2) if n % 3])
#: references of M found in supplier tables → V1/(U_dc/2) of M = 1
BASES = {"U_dc/2": 1.0, "six-step = 1": 4 / math.pi, "end of linear SVPWM = 1": 2 / math.sqrt(3), "U_dc": 2.0}


def _signs(N: int) -> np.ndarray:
    return (-1.0) ** np.arange(1, N + 1)


def harmonics(angles_rad, n, start: str = "high") -> np.ndarray:
    """Amplitude of the harmonics ``n`` (odd) of the leg voltage over U_dc/2, with their sign (sine reference)."""
    a = np.asarray(angles_rad, float)
    n = np.atleast_1d(np.asarray(n, float))
    S = (_signs(len(a))[None, :] * np.cos(np.outer(n, a))).sum(axis=1)
    if start == "zero":
        return -4 / (np.pi * n) * S
    return (1 if start == "high" else -1) * 4 / (np.pi * n) * (1 + 2 * S)


def _slopes(a: np.ndarray, n, start: str) -> np.ndarray:
    """d V_n / d a_i, one row per harmonic."""
    n = np.atleast_1d(np.asarray(n, float))
    g = 4 / np.pi * _signs(len(a))[None, :] * np.sin(np.outer(n, a))
    return g if start == "zero" else (-2 if start == "high" else 2) * g


def fundamental(angles_deg, start: str = "high") -> float:
    return float(harmonics(np.radians(np.asarray(angles_deg, float)), 1, start)[0])


def distortion(angles_deg, start: str = "high") -> float:
    """Weighted distortion √Σ(V_n/n)² / V_1: the current distortion of an inductive load, per unit of its V_1/X_1."""
    a = np.radians(np.asarray(angles_deg, float))
    v1 = abs(harmonics(a, 1, start)[0])
    return float(np.sqrt(np.sum((harmonics(a, ORDERS, start) / ORDERS) ** 2)) / max(v1, 1e-9))


def pulses(n_angles: int, start: str = "high") -> int:
    """Pulses per fundamental period of each switch."""
    return n_angles if start == "zero" else 2 * n_angles + 1


def edges(angles_deg, start: str = "high") -> tuple[np.ndarray, np.ndarray]:
    """Edges (rad, sine reference) of the upper switch over one period and whether each one rises. Two-level: the only
    switching function of the leg. ``zero``: the outer upper switch of a three-level leg (its lower one is the same
    half a period later)."""
    a = np.radians(np.array(sorted(angles_deg), float))
    q = np.r_[a, math.pi - a[::-1]]
    if start == "zero":
        return q, np.arange(len(q)) % 2 == 0
    half = np.r_[0.0, q]
    up = (np.arange(len(half)) % 2 == 0) == (start != "low")
    return np.r_[half, half + math.pi], np.r_[up, ~up]


def _ordered(a: np.ndarray) -> bool:
    return bool(a[0] > 0 and a[-1] < 90 and np.all(np.diff(a) > 0))


class Pattern:
    """A checked table, ready to give the angles of any modulation index."""

    def __init__(self, d: dict):
        rows = sorted([float(x) for x in r] for r in d["rows"])
        self.start = d.get("start") or "high"
        self.M = np.array([r[0] for r in rows])
        self.A = np.array([r[1:] for r in rows])
        self.pulses = pulses(self.A.shape[1], self.start)
        self.jumps = [k for k in range(len(rows) - 1) if self._jump(k)]          # jump between the rows k and k + 1

    @property
    def fixed(self) -> bool:
        return len(self.M) == 1

    def _jump(self, k: int) -> bool:
        mid = 0.5 * (self.A[k] + self.A[k + 1])
        return bool(np.max(np.abs(self.A[k + 1] - self.A[k])) > JUMP_DEG
                    or abs(fundamental(mid, self.start) - 0.5 * (self.M[k] + self.M[k + 1])) > JUMP_M)

    def angles(self, M: float) -> np.ndarray:
        """Angles (degrees) at the modulation index ``M``, kept inside the table. Interpolated in the family and then
        corrected by the smallest change that gives exactly ``M``."""
        if self.fixed:
            return self.A[0]
        M = float(np.clip(M, self.M[0], self.M[-1]))
        k = int(np.clip(np.searchsorted(self.M, M, side="right") - 1, 0, len(self.M) - 2))
        i, j = k, k + 1
        base = None
        if k in self.jumps:                                       # each side keeps its own family up to the middle
            low = M <= 0.5 * (self.M[k] + self.M[k + 1])
            base = self.A[k if low else k + 1]
            i, j = (k - 1, k) if low else (k + 1, k + 2)
            if i < 0 or j >= len(self.M) or i in self.jumps:       # a family of one row
                return self._correct(base, M)
        a = self.A[i] + (self.A[j] - self.A[i]) * (M - self.M[i]) / (self.M[j] - self.M[i])
        return self._correct(a if _ordered(a) else base if base is not None else self.A[i], M)

    def _correct(self, a: np.ndarray, M: float) -> np.ndarray:
        x = np.radians(a)
        for _ in range(4):
            e = M - float(harmonics(x, 1, self.start)[0])
            if abs(e) < 1e-10:
                break
            g = _slopes(x, 1, self.start)[0]
            x = x + g * e / max(float(g @ g), 1e-12)
        d = np.degrees(x)
        return d if _ordered(d) and np.max(np.abs(d - a)) < JUMP_DEG else a


def check(d, path: str, topology: str | None = None) -> list[str]:
    """Every problem of a pattern, as texts."""
    if not isinstance(d, dict):
        return [f"{path}: a section is expected, found «{d}»"]
    E = [f"{path}: unknown key «{k}»" for k in d if k not in ("origin", "start", "rows", "notes")]
    start = d.get("start", "high")
    if start not in STARTS:
        E.append(f"{path}.start = «{start}»: one of {', '.join(STARTS)} is expected")
    elif topology and (start == "zero") != (topology == "3L-NPC"):
        E.append(f"{path}.start = «{start}»: a converter of topology {topology} needs "
                 + ("zero" if topology == "3L-NPC" else "high or low"))
    if d.get("origin", "supplier") not in ORIGINS:
        E.append(f"{path}.origin = «{d.get('origin')}»: supplier or calculated is expected")
    if "notes" in d and not isinstance(d["notes"], str):
        E.append(f"{path}.notes: a text is expected")
    rows = d.get("rows")
    if not isinstance(rows, list) or not rows:
        return E + [f"{path}.rows: a list of rows [M, angle 1, angle 2, …] is expected"]
    n0, seen = len(rows[0]) if isinstance(rows[0], list) else 0, set()
    for k, r in enumerate(rows, 1):
        p = f"{path}.rows[{k}]"
        if not isinstance(r, list) or len(r) < 2 or any(isinstance(x, bool) or not isinstance(x, (int, float))
                                                        or not math.isfinite(x) for x in r):
            E.append(f"{p}: M and at least one angle are expected, all numbers")
            continue
        M, a = r[0], r[1:]
        if len(r) != n0:
            E.append(f"{p}: every row needs the same number of angles")
        if not 0 < M <= M_MAX + 1e-6:
            E.append(f"{p}: M = {M:g} must be above 0 and at most {M_MAX:.3f} (six-step)")
        elif round(M, 9) in seen:
            E.append(f"{p}: M = {M:g} is repeated")
        seen.add(round(M, 9))
        if not _ordered(np.array(a, float)):
            E.append(f"{p}: the angles must increase and be between 0° and 90°")
        elif start in STARTS:
            v = fundamental(a, start)
            if abs(v - M) > TOL_M:
                E.append(f"{p}: these angles give a fundamental of M = {v:.3f}, not {M:g} (M is the peak phase voltage "
                         f"over U_dc/2)")
    return E


def parse_table(text: str, topology: str = "2L") -> dict:
    """A table pasted from the supplier's data: one row per M, first column M and then the angles. The unit of the
    angles, the reference of M and the start of the pattern are found from the numbers: the fundamental of the angles
    must give M. Returns ``rows``, ``start`` and ``notes`` (what was converted)."""
    rows = []
    for line in str(text).replace("\r", "\n").split("\n"):
        line = line.strip()
        if not line:
            continue
        cells = [c for c in (line.split("\t") if "\t" in line else line.split(";") if ";" in line
                             else line.replace(",", " ").split()) if c.strip()]
        try:
            rows.append([float(c.strip().rstrip("°%").replace(",", ".")) for c in cells])
        except ValueError:
            if rows:
                raise ValueError(f"This row is not made of numbers: «{line[:60]}»") from None      # else: the heading
    if not rows:
        raise ValueError("No row of numbers found: paste one row per modulation index, first M and then the angles")
    if len({len(r) for r in rows}) > 1 or len(rows[0]) < 2:
        raise ValueError("Every row needs M and the same number of angles")
    X, notes = np.array(sorted(rows)), []
    M, A = X[:, 0], X[:, 1:]
    if A.max() <= math.pi / 2 + 1e-6:
        A = np.degrees(A)
        notes.append("Angles converted from radians to degrees")
    if M.max() > 2:
        M = M / 100
        notes.append("Modulation index converted from percent")
    if any(not _ordered(a) for a in A):
        raise ValueError("The angles of each row must increase and be between 0° and 90° (first quarter of the period)")
    if M.min() <= 0:
        raise ValueError("The modulation index must be above 0")
    best = None
    for start in (("zero",) if topology == "3L-NPC" else ("high", "low")):
        v = np.array([fundamental(a, start) for a in A])
        for name, b in BASES.items():
            err = float(np.max(np.abs(v - M * b)))
            if best is None or err < best[0] - 1e-9:
                best = (err, start, name, b)
    err, start, name, b = best
    if err > TOL_M:
        raise ValueError("The angles do not give the modulation index of their rows with any known reference of M "
                         f"(the closest one is off by {err:.2f}): check the columns, the symmetry of the pattern "
                         "(first quarter of the period) and the topology of the converter")
    if b != 1.0:
        notes.append(f"Modulation index converted: the table has {name}" if "=" in name else
                     f"Modulation index converted: the table refers it to {name}")
    if start == "low":
        notes.append("The pattern starts at the low level")
    return {"rows": [[round(float(m * b), 6), *(round(float(x), 6) for x in a)] for m, a in zip(M, A)], "start": start,
            "notes": notes}


def info(d: dict, M: float | None = None) -> dict:
    """What the form shows of a pattern: range of M, pulses, jumps and, at one M, its angles, spectrum and distortion."""
    p = Pattern(d)
    M = float(np.clip(M if M is not None else p.M[len(p.M) // 2], p.M[0], p.M[-1]))
    a = p.angles(M)
    n = np.array([k for k in range(5, 50, 2) if k % 3])
    v1 = fundamental(a, p.start)
    return {"M_min": float(p.M[0]), "M_max": float(p.M[-1]), "pulses": p.pulses, "jumps": [float(0.5 * (p.M[k] + p.M[k + 1]))
                                                                                         for k in p.jumps],
            "jump_rows": p.jumps, "M": v1, "angles": a.tolist(), "distortion_pct": 100 * distortion(a, p.start),
            "orders": n.tolist(), "pct": (100 * np.abs(harmonics(np.radians(a), n, p.start)) / abs(v1)).tolist()}


# =========================================================================== optimal patterns
def calculate(n_pulses: int, M_from: float = 0.8, M_to: float = 1.24, step: float = 0.02, topology: str = "2L",
              gap_deg: float = 1.0) -> dict:
    """Optimal pulse pattern: at each M, the angles with the least current distortion that give that fundamental, with
    at least ``gap_deg`` between two edges of a leg.

    The problem has many local minima. They are searched from random starts at a few M; each one found is followed
    along M in both directions and the best one is kept at each M. A family is only left for another that is 3 %
    better, so the pattern does not jump between two that are practically equal."""
    from scipy.optimize import minimize

    from ..core import progress
    three = topology == "3L-NPC"
    if three:
        N = int(n_pulses)
    else:
        if n_pulses % 2 == 0:
            raise ValueError("A two-level pattern has an odd number of pulses per period (3, 5, 7…)")
        N = (int(n_pulses) - 1) // 2
    if not 1 <= N <= 8:
        raise ValueError(f"Between {'1 and 8' if three else '3 and 17'} pulses per period can be calculated")
    if not (0 < M_from <= M_to < M_MAX) or step <= 0:
        raise ValueError(f"The range of M must be inside 0 … {M_MAX:.3f}, with a step above 0")
    n_rows = int(round((M_to - M_from) / step)) + 1
    if n_rows > 400:
        raise ValueError("More than 400 rows: take a larger step of M")
    Ms = np.round(M_from + step * np.arange(n_rows), 6)
    Ms = Ms[Ms <= M_to + 1e-9]
    g = math.radians(gap_deg)
    lo, hi = np.full(N, g / 2 if three else g), np.full(N, math.pi / 2 - g / 2)
    D = np.eye(N)[1:] - np.eye(N)[:-1]
    n = ORDERS.astype(float)

    def solve(start, M, a0):
        def cost(a):
            v = harmonics(a, n, start) / n
            return 1e3 * float(v @ v), 2e3 * (v / n) @ _slopes(a, n, start)
        cons = [{"type": "eq", "fun": lambda a: harmonics(a, 1, start) - M, "jac": lambda a: _slopes(a, 1, start)}]
        if N > 1:
            cons.append({"type": "ineq", "fun": lambda a: D @ a - g, "jac": lambda a: D})
        r = minimize(cost, np.clip(a0, lo, hi), jac=True, method="SLSQP", bounds=list(zip(lo, hi)), constraints=cons,
                     options={"maxiter": 150, "ftol": 1e-10})
        x = np.clip(r.x, lo, hi)
        ok = abs(harmonics(x, 1, start)[0] - M) < 1e-6 and (N == 1 or np.min(D @ x) > g - 1e-6)
        return (float(math.sqrt(max(cost(x)[0], 0) / 1e3) / M), x) if ok else None

    rng = np.random.default_rng(0)
    best = None
    starts = ("zero",) if three else ("high", "low")
    seeds = sorted({int(round(k)) for k in np.linspace(0, len(Ms) - 1, min(len(Ms), 7))})
    total, done = len(starts) * len(seeds), 0
    for start in starts:
        table: list[list] = [[] for _ in Ms]                      # local minima found at each M

        def known(k, x, table=table):
            return any(np.max(np.abs(x - y)) < math.radians(0.3) for _, y in table[k])

        for k0 in seeds:
            progress.step(done, total, f"Pulse pattern of {n_pulses} pulses")
            progress.check()
            done += 1
            for _ in range(12 + 8 * N):
                r = solve(start, Ms[k0], np.sort(rng.uniform(lo[0], hi[0], N)))
                if r is None or known(k0, r[1]):
                    continue
                table[k0].append(r)
                for way in (1, -1):
                    x, k = r[1], k0 + way
                    while 0 <= k < len(Ms):
                        q = solve(start, Ms[k], x)
                        if q is None or known(k, q[1]):
                            break
                        table[k].append(q)
                        x, k = q[1], k + way
        rows, prev = [], None
        for M, cand in zip(Ms, table):
            if not cand:
                prev = None
                continue
            c = min(cand, key=lambda r: r[0])
            if prev is not None:                                  # stay in the family unless another is clearly better
                near = min(cand, key=lambda r: np.max(np.abs(r[1] - prev)))
                if np.max(np.abs(near[1] - prev)) < math.radians(JUMP_DEG) and near[0] <= 1.03 * c[0]:
                    c = near
            prev = c[1]
            rows.append((c[0], [round(float(M), 6), *np.degrees(c[1]).round(4).tolist()]))
        if rows:
            score = (-len(rows), float(np.mean([r[0] for r in rows])))
            if best is None or score < best[0]:
                best = (score, start, [r[1] for r in rows])
    if best is None:
        raise ValueError("No pattern gives this modulation index with these pulses and this minimum angle")
    rows = best[2]
    notes = []
    if len(rows) < len(Ms):
        notes.append(f"The pattern reaches M from {rows[0][0]:.2f} to {rows[-1][0]:.2f}: the rest of the range is not "
                     f"possible with these pulses and this minimum angle")
    return {"origin": "calculated", "start": best[1], "rows": rows, "messages": notes}
