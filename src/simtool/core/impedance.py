"""Frequency-dependent two-terminal impedances.

Everything in SI (ohm, H, F, Hz). Impedances are built as a tree of
primitives (R, L, C) combined in series or in parallel, or as a measured
table. The tree of primitives is what will make it possible to generate the
time-domain model in the future without changing the network files.
"""
from __future__ import annotations

import csv
import math
import re
from pathlib import Path

import numpy as np

#: Minimum impedance used to represent a short circuit (ohm).
Z_SHORT = 1e-5
INF = complex(math.inf, 0.0)

_PREFIX = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "m": 1e-3, "": 1.0,
           "k": 1e3, "M": 1e6, "G": 1e9}
_UNITS = sorted(["Ohm", "ohm", "Ω", "H", "F", "S", "V", "A", "W", "Hz", "m", "deg", "s"],
                key=len, reverse=True)
_NUM = re.compile(r"^\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*([A-Za-zµΩ]*)\s*$")


def q(value, default=None) -> float | None:
    """Converts a value with units ("4 mH", "1.2 kV", "70 uF") to SI.

    Numbers without a unit are taken as they are (SI). "m" alone is metre, not milli.
    """
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return float(value)
    m = _NUM.match(str(value))
    if not m:
        raise ValueError(f"Cannot understand the quantity '{value}'")
    num, suffix = float(m.group(1)), m.group(2)
    if not suffix:
        return num
    for unit in _UNITS:
        if suffix.endswith(unit):
            prefix = suffix[: -len(unit)]
            if prefix in _PREFIX:
                return num * _PREFIX[prefix]
    raise ValueError(f"Unknown unit in '{value}'")


def unit_of(value) -> str:
    """Returns the base unit of a quantity written as text ('' if it has none)."""
    if not isinstance(value, str):
        return ""
    m = _NUM.match(value)
    if not m or not m.group(2):
        return ""
    for unit in _UNITS:
        if m.group(2).endswith(unit):
            return unit
    return ""


def inv(z: complex) -> complex:
    """Admittance of an impedance, with numerical open circuit and short circuit."""
    if math.isinf(z.real) or math.isinf(z.imag) or math.isnan(z.real):
        return 0j
    if abs(z) < Z_SHORT:
        return 1.0 / Z_SHORT
    return 1.0 / z


class Impedance:
    """Two-terminal impedance. Subclasses implement Z(f)."""

    def Z(self, f: float) -> complex:  # pragma: no cover - interface
        raise NotImplementedError

    def Y(self, f: float) -> complex:
        return inv(self.Z(f))

    def primitives(self) -> list["Impedance"]:
        """R/L/C primitives that make up the impedance (for the time domain)."""
        return [self]

    def __repr__(self) -> str:
        return self.describe()

    def describe(self) -> str:
        return type(self).__name__


class Resistor(Impedance):
    def __init__(self, R: float):
        self.R = float(R)

    def Z(self, f):
        return complex(self.R, 0.0)

    def describe(self):
        return f"R={self.R:g} Ω"


class Inductor(Impedance):
    def __init__(self, L: float):
        self.L = float(L)

    def Z(self, f):
        return complex(0.0, 2 * math.pi * f * self.L)

    def describe(self):
        return f"L={self.L * 1e3:g} mH"


class Capacitor(Impedance):
    def __init__(self, C: float):
        self.C = float(C)

    def Z(self, f):
        if f == 0 or self.C == 0:
            return INF
        return complex(0.0, -1.0 / (2 * math.pi * f * self.C))

    def describe(self):
        return f"C={self.C * 1e6:g} µF"


class Open(Impedance):
    def Z(self, f):
        return INF

    def describe(self):
        return "abierto"


class Short(Impedance):
    def Z(self, f):
        return 0j

    def describe(self):
        return "corto"


class Series(Impedance):
    def __init__(self, items: list[Impedance]):
        self.items = list(items)

    def Z(self, f):
        z = 0j
        for it in self.items:
            zi = it.Z(f)
            if math.isinf(zi.real) or math.isinf(zi.imag):
                return INF
            z += zi
        return z

    def primitives(self):
        return [p for it in self.items for p in it.primitives()]

    def describe(self):
        return "(" + " + ".join(i.describe() for i in self.items) + ")"


class Parallel(Impedance):
    def __init__(self, items: list[Impedance]):
        self.items = list(items)

    def Y(self, f):
        return sum((it.Y(f) for it in self.items), 0j)

    def Z(self, f):
        y = self.Y(f)
        return INF if y == 0 else 1.0 / y

    def primitives(self):
        return [p for it in self.items for p in it.primitives()]

    def describe(self):
        return "(" + " ∥ ".join(i.describe() for i in self.items) + ")"


class Table(Impedance):
    """Measured impedance or admittance, interpolated in logarithmic frequency.

    CSV with header. Accepted columns (in this order of preference):
      f, re, im            -> parte real e imaginaria
      f, mag, phase_deg    -> magnitude and phase in degrees
    `kind` says whether the table is an impedance ("Z") or an admittance ("Y").
    Outside the range the end value is kept.
    """

    def __init__(self, f: np.ndarray, values: np.ndarray, kind: str = "Z", source: str = ""):
        order = np.argsort(f)
        self.f = np.asarray(f, float)[order]
        self.v = np.asarray(values, complex)[order]
        self.kind = kind.upper()
        self.source = source
        if self.kind not in ("Z", "Y"):
            raise ValueError("kind must be 'Z' or 'Y'")

    @classmethod
    def from_csv(cls, path: Path, kind: str = "Z") -> "Table":
        with open(path, newline="", encoding="utf-8-sig") as fh:
            rows = list(csv.DictReader(fh))
        if not rows:
            raise ValueError(f"Empty table: {path}")
        cols = {c.strip().lower(): c for c in rows[0].keys()}
        f = np.array([float(r[cols["f"]]) for r in rows])
        if "re" in cols and "im" in cols:
            v = np.array([complex(float(r[cols["re"]]), float(r[cols["im"]])) for r in rows])
        elif "mag" in cols and "phase_deg" in cols:
            v = np.array([float(r[cols["mag"]]) * np.exp(1j * math.radians(float(r[cols["phase_deg"]])))
                          for r in rows])
        else:
            raise ValueError(f"{path}: expected columns f,re,im or f,mag,phase_deg")
        return cls(f, v, kind, source=str(path))

    def _interp(self, f):
        if f <= self.f[0]:
            return self.v[0]
        if f >= self.f[-1]:
            return self.v[-1]
        lf = np.log(self.f)
        x = math.log(f)
        return complex(np.interp(x, lf, self.v.real), np.interp(x, lf, self.v.imag))

    def Z(self, f):
        v = self._interp(f)
        return v if self.kind == "Z" else (INF if v == 0 else 1.0 / v)

    def Y(self, f):
        v = self._interp(f)
        return inv(v) if self.kind == "Z" else v

    def describe(self):
        return f"table {self.kind} ({Path(self.source).name})"


def parse_impedance(spec, base_dir: Path | None = None) -> Impedance | None:
    """Creates an impedance from its description in the network file.

    Formas admitidas:
      0.1 / "0.1 Ohm"          resistencia
      "4 mH" / "70 uF"         inductance / capacitance (by the unit)
      "open" / "short"
      {R: .., L: .., C: ..}    R, L and C in series (those given)
      {series: [...]}          impedances in series
      {parallel: [...]}        impedances in parallel
      {table: file.csv, kind: Z|Y}
      [a, b, c]                list = series
    """
    if spec is None:
        return None
    if isinstance(spec, Impedance):
        return spec
    if isinstance(spec, (int, float)):
        return Resistor(spec)
    if isinstance(spec, str):
        s = spec.strip().lower()
        if s in ("open", "abierto"):
            return Open()
        if s in ("short", "corto"):
            return Short()
        unit = unit_of(spec)
        val = q(spec)
        if unit == "H":
            return Inductor(val)
        if unit == "F":
            return Capacitor(val)
        if unit in ("", "Ohm", "ohm", "Ω"):
            return Resistor(val)
        raise ValueError(f"'{spec}' is not an impedance")
    if isinstance(spec, list):
        return Series([parse_impedance(s, base_dir) for s in spec])
    if isinstance(spec, dict):
        if "series" in spec:
            return Series([parse_impedance(s, base_dir) for s in spec["series"]])
        if "parallel" in spec:
            return Parallel([parse_impedance(s, base_dir) for s in spec["parallel"]])
        if "table" in spec:
            path = Path(spec["table"])
            if base_dir is not None and not path.is_absolute():
                path = base_dir / path
            return Table.from_csv(path, spec.get("kind", "Z"))
        keys = set(spec) - {"R", "L", "C"}
        if keys:
            raise ValueError(f"Unknown keys in impedance: {sorted(keys)}")
        items = []
        if "R" in spec:
            items.append(Resistor(q(spec["R"])))
        if "L" in spec:
            items.append(Inductor(q(spec["L"])))
        if "C" in spec:
            items.append(Capacitor(q(spec["C"])))
        return items[0] if len(items) == 1 else Series(items)
    raise ValueError(f"Cannot understand the impedance {spec!r}")
