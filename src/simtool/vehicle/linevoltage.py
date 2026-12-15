"""Traction against the line voltage (REQ-VEH-100).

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

import numpy as np

#: what an empty table means
NONE = ((1.0, 1.0),)


def points(veh: dict) -> list[list[float]]:
    """The validated points of the table, sorted by voltage ([] = no reduction). Raises ``ValueError`` with a clear
    message when a point is wrong."""
    raw = ((veh or {}).get("line_voltage") or {}).get("points") or []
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
    us = [r[0] for r in table]
    return (float(np.interp(float(U), us, [r[1] for r in table])),
            float(np.interp(float(U), us, [r[2] for r in table])))
