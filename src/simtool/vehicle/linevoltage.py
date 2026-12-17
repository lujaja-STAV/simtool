"""Line voltage diagram (REQ-VEH-101) and traction against the line voltage (REQ-VEH-100).

REQ-VEH-101: the vehicle keeps in ``vehicle.line_voltage``::

    line_voltage:
      system: DC 750 V                                   # EN 50163 system that filled the thresholds, or Other
      U: {Umin2: 500, Umin1: 500, Un: 750, Umax1: 900, Umax2: 1000}
      reference_kW:                                      # empty = peak traction power at the wheel, calculated
      curves:                                            # [[U_V, % of the reference], ...] (traction: optional 3rd
        traction: [...]                                  #  value = effort factor of REQ-VEH-100)
        brake: [...]                                     # electric brake power that can go back to the line (wheel)
        chopper: [...]                                   # power in the brake resistors (electrical)
        aux: [...]                                       # share of the auxiliary power still fed

Between points the value is linear; outside the first and last point the nearest end is kept; two points at one
voltage make a step and at that voltage the higher value applies. An empty curve does not limit anything.

The older table of REQ-VEH-100 (``points`` = [[U, power factor, effort factor]]) is read as the traction curve.

Below the nominal line voltage the propulsion of many vehicles gives less: the speed up to which the full effort is
kept falls with the voltage (less power) and, at very low voltages, the maximum effort itself is reduced. The vehicle
keeps a table in ``vehicle.line_voltage``::

    line_voltage:
      points: [[U_V, power_factor, effort_factor], ...]

At a line voltage U the factors are interpolated linearly between the points (outside the table: those of the nearest
end). Every traction motor then pulls with its maximum power times the power factor and its maximum torque times the
effort factor (same three regions as ``motor.Envelope``; the start of the breakdown region does not move). An empty
table (the default) = no reduction, so projects without it give the same results. The electric brake is not changed.
"""
from __future__ import annotations

import math

#: what an empty table means
NONE = ((1.0, 1.0),)


#: curves of the diagram, in the order they are shown
CURVES = ("traction", "brake", "chopper", "aux")
CURVE_LABELS = {"traction": "Traction", "brake": "Electric brake to the line", "chopper": "Brake chopper",
                "aux": "Auxiliaries"}
#: thresholds of the line voltage (EN 50163)
THRESHOLDS = ("Umin2", "Umin1", "Un", "Umax1", "Umax2")
#: supply systems of the public standard EN 50163 (Umin2, Umin1, Un, Umax1, Umax2 in V)
SYSTEMS = {
    "DC 600 V": (400, 400, 600, 720, 800),
    "DC 750 V": (500, 500, 750, 900, 1000),
    "DC 1500 V": (1000, 1000, 1500, 1800, 1950),
    "DC 3000 V": (2000, 2000, 3000, 3600, 3900),
}


def _raw(veh: dict) -> dict:
    lv = (veh or {}).get("line_voltage")
    return lv if isinstance(lv, dict) else {}


def _blank(p) -> bool:
    return p in (None, "", []) or (isinstance(p, (list, tuple)) and all(x in (None, "") for x in p))


def curve(veh: dict, name: str) -> list[list[float]]:
    """Validated points of one curve of the diagram, sorted by voltage: [[U_V, pct(, effort factor)], ...]
    ([] = no limit). Raises ``ValueError`` naming the curve and the row."""
    lab = CURVE_LABELS[name]
    raw = ((_raw(veh).get("curves") or {}).get(name)) or []
    out = []
    for i, p in enumerate(raw, start=1):
        if _blank(p):
            continue
        if not isinstance(p, (list, tuple)) or len(p) < 2:
            raise ValueError(f"Line voltage diagram, {lab}, row {i}: give the voltage and the %")
        try:
            u, pct = float(p[0]), float(p[1])
            ke = None if name != "traction" or len(p) < 3 or p[2] in (None, "") else float(p[2])
        except (TypeError, ValueError):
            raise ValueError(f"Line voltage diagram, {lab}, row {i}: the values must be numbers") from None
        if not (math.isfinite(u) and u > 0):
            raise ValueError(f"Line voltage diagram, {lab}, row {i}: the voltage must be above 0 V")
        if not (math.isfinite(pct) and 0 <= pct <= 400):
            raise ValueError(f"Line voltage diagram, {lab}, row {i}: the % must be between 0 and 400")
        if ke is not None and not (math.isfinite(ke) and 0 <= ke <= 1.5):
            raise ValueError(f"Line voltage diagram, {lab}, row {i}: the effort factor must be between 0 and 1.5")
        out.append([u, pct] + ([ke] if ke is not None else []))
    out.sort(key=lambda r: r[0])                     # stable: the order of two points at one voltage is kept
    for a, b, c in zip(out, out[1:], out[2:]):
        if a[0] == b[0] == c[0]:
            raise ValueError(f"Line voltage diagram, {lab}: more than two points at {a[0]:g} V")
    return out


def at(pts, U: float, col: int = 1) -> float | None:
    """Value of column ``col`` of a curve at the voltage U: linear between points, the nearest end outside, the
    higher value at a step (two points at one voltage). None for an empty curve or no voltage."""
    if not pts or U in (None, "") or not math.isfinite(float(U)):
        return None
    U = float(U)
    val = lambda p: float(p[col]) if len(p) > col and p[col] not in (None, "") else 1.0
    same = [val(p) for p in pts if p[0] == U]
    if same:
        return max(same)
    if U < pts[0][0]:
        return val(pts[0])
    if U > pts[-1][0]:
        return val(pts[-1])
    for a, b in zip(pts, pts[1:]):
        if a[0] < U < b[0]:
            return val(a) + (val(b) - val(a)) * (U - a[0]) / (b[0] - a[0])
    return val(pts[-1])


def thresholds(veh: dict, U_line: float | None = None) -> dict:
    """Umin2…Umax2 (V) of the vehicle; missing ones from the EN 50163 system nearest to the nominal voltage."""
    raw = _raw(veh).get("U") or {}
    un = raw.get("Un") or U_line or 750
    try:
        un = float(un)
    except (TypeError, ValueError):
        un = 750.0
    sysname = _raw(veh).get("system")
    base = SYSTEMS.get(sysname) or min(SYSTEMS.values(), key=lambda t: abs(t[2] - un))
    out = {}
    for k, d in zip(THRESHOLDS, base):
        try:
            out[k] = float(raw[k]) if raw.get(k) not in (None, "") else float(d)
        except (TypeError, ValueError):
            out[k] = float(d)
    return out


def reference_W(veh: dict) -> float | None:
    """Reference (100 %) entered by hand (W), or None (calculated from the motors)."""
    r = _raw(veh).get("reference_kW")
    try:
        r = float(r) if r not in (None, "") else None
    except (TypeError, ValueError):
        raise ValueError("Line voltage diagram: the reference must be a number in kW") from None
    if r is not None and not (math.isfinite(r) and r > 0):
        raise ValueError("Line voltage diagram: the reference must be above 0 kW")
    return None if r is None else r * 1e3


def typical(U: dict, brake_pct: float = 100.0, chopper_pct: float = 100.0) -> dict:
    """Typical diagram for the thresholds U (REQ-VEH-101 (6)), in %. ``brake_pct``/``chopper_pct``: the level of the
    electric brake and of the chopper, so that the typical diagram does not cut what the vehicle can do."""
    lo2, lo1, un, hi1, hi2 = (float(U[k]) for k in THRESHOLDS)
    mid = (hi1 + hi2) / 2
    bp, cp = round(float(brake_pct)), round(float(chopper_pct))
    return {
        "traction": [[lo1, 0], [lo1, 25], [un, 100], [hi2, 100], [hi2, 0]],
        "brake": [[lo2, 0], [lo2, bp], [hi1, bp], [mid, 0]],
        "chopper": [[hi1, 0], [mid, cp], [hi2, cp], [hi2, 0]],
        "aux": [[lo2, 0], [lo2, 100], [hi2, 100], [hi2, 0]],
    }


def points(veh: dict) -> list[list[float]]:
    """The traction table as [[U_V, power factor, effort factor], ...] sorted by voltage ([] = no reduction): the
    traction curve of the diagram (REQ-VEH-101), else the older table of REQ-VEH-100. Raises ``ValueError`` with a
    clear message when a point is wrong."""
    if _raw(veh).get("curves") is not None:
        return [[p[0], p[1] / 100.0, p[2] if len(p) > 2 else 1.0] for p in curve(veh, "traction")]
    raw = _raw(veh).get("points") or []
    out = []
    for i, p in enumerate(raw, start=1):
        if p in (None, "", []) or (isinstance(p, (list, tuple)) and all(x in (None, "") for x in p)):
            continue
        if not isinstance(p, (list, tuple)) or len(p) < 2:
            raise ValueError(f"Traction against line voltage, row {i}: give the voltage and the power factor")
        try:
            u = float(p[0])
            kp = float(p[1])
            ke = 1.0 if len(p) < 3 or p[2] in (None, "") else float(p[2])
        except (TypeError, ValueError):
            raise ValueError(f"Traction against line voltage, row {i}: the values must be numbers") from None
        if not (math.isfinite(u) and u > 0):
            raise ValueError(f"Traction against line voltage, row {i}: the voltage must be above 0 V")
        for name, k in (("power", kp), ("effort", ke)):
            if not (math.isfinite(k) and 0 <= k <= 1.5):
                raise ValueError(f"Traction against line voltage, row {i}: the {name} factor must be between 0 and 1.5")
        out.append([u, kp, ke])
    out.sort(key=lambda r: r[0])
    for a, b in zip(out, out[1:]):
        if b[0] == a[0]:
            raise ValueError(f"Traction against line voltage: the voltage {a[0]:g} V is given twice")
    return out


def factors(table: list | tuple, U: float | None) -> tuple[float, float]:
    """(power factor, effort factor) at the line voltage ``U`` (V); (1, 1) without a table or without a voltage."""
    if not table or U in (None, "") or not math.isfinite(float(U)):
        return 1.0, 1.0
    return float(at(table, U, 1)), float(at(table, U, 2))


def fractions(veh: dict) -> dict:
    """The brake, chopper and auxiliary curves as ((U_V, fraction), ...) tuples; () = no limit."""
    return {k: tuple((p[0], p[1] / 100.0) for p in curve(veh, k)) for k in ("brake", "chopper", "aux")}
