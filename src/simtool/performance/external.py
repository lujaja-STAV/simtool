"""Cycles of another software pasted from Excel and compared with a SimTool case (REQ-PERF-095).

``parse`` reads the text of the clipboard (columns copied from Excel: tab, semicolon, comma or space separated, decimal
point or comma, optional header rows) and proposes the role and unit of every column; ``build`` turns the columns into
a cycle in base units (time s, motor speed rpm and torque N·m, or vehicle speed km/h and effort kN); ``compare`` puts
it next to the run of a case: the same quantities on both sides and their key figures."""
from __future__ import annotations

import math
import re

import numpy as np

RPM = 2 * math.pi / 60
MAX_POINTS = 6000

ROLES = ("time", "speed", "torque", "effort", "power", "cell", "soc", "ignore")
UNITS = {
    "time": {"s": 1.0, "ms": 1e-3, "min": 60.0, "h": 3600.0},
    "speed_motor": {"rpm": 1.0, "rad/s": 1 / RPM},                   # → rpm
    "speed_vehicle": {"km/h": 1.0, "m/s": 3.6},                       # → km/h
    "torque": {"N·m": 1.0, "kN·m": 1e3},                              # → N·m
    "effort": {"kN": 1.0, "N": 1e-3},                                 # → kN
    "power": {"kW": 1.0, "W": 1e-3, "MW": 1e3},                       # → kW (REQ-PERF-102)
    "cell": {"°C": 1.0, "K": 1.0},                                    # → °C (K: minus 273.15)
    "soc": {"%": 1.0, "p.u.": 100.0},                                 # → %
}
KINDS = {"motor": "Motor cycle", "vehicle": "Vehicle level", "battery": "Traction battery"}
BATTERY_ROLES = ("power", "cell", "soc")

_WORDS = {
    "time": ("time", "tiempo", "zeit", "temps", "t", "tps", "seconds", "segundos"),
    "speed": ("speed", "velocidad", "vel", "drehzahl", "geschwindigkeit", "vitesse", "n", "v", "rpm", "nmot", "n_mot",
              "motor speed", "velocity"),
    "torque": ("torque", "par", "moment", "drehmoment", "couple", "m", "tq", "trq", "t_mot", "mmot", "m_mot"),
    "effort": ("effort", "esfuerzo", "force", "fuerza", "zugkraft", "kraft", "f", "tractive effort", "tractive",
               "traction force", "tf"),
}
_UNIT_WORDS = [  # (regex on the header, role, unit); speeds first: «km/h» and «m/s» hold a time unit
    (r"rpm|1/min|min-1|min\^-1|min⁻¹|u/min|r/min|tr/min", "speed", "rpm"), (r"rad/s", "speed", "rad/s"),
    (r"km/h|kmh|kph", "speed", "km/h"), (r"m/s(?!²|2)", "speed", "m/s"),
    (r"kn\s*[·.*]?\s*m\b|knm", "torque", "kN·m"), (r"\bn\s*[·.*]?\s*m\b|\bnm\b", "torque", "N·m"),
    (r"\bkn\b", "effort", "kN"), (r"\bn\b", "effort", "N"),
    (r"\bms\b", "time", "ms"), (r"\bmin\b", "time", "min"), (r"\bh\b", "time", "h"), (r"\bs\b|\bsec\b|\bseg\b", "time", "s"),
]


# ------------------------------------------------------------------ reading the clipboard
def _decimal(rows: list[list[str]]) -> str:
    """The decimal separator of the whole paste: «,» when a number is written with a decimal comma («0,5»,
    «1.234,5»), else «.» (then a comma separates thousands)."""
    for r in rows:
        for c in r:
            c = c.strip()
            if re.fullmatch(r"[-+−]?[\d.\s\u00a0]*\d,\d+([eE][-+]?\d+)?", c) and (c.count(",") == 1):
                if "." in c or not re.fullmatch(r"[-+−]?\d{1,3},\d{3}", c):
                    return ","
            if re.fullmatch(r"[-+−]?[\d,\s\u00a0]*\d\.\d+([eE][-+]?\d+)?", c) and "," in c:
                return "."
    cells = [c.strip() for r in rows for c in r]
    thousands = [c for c in cells if re.fullmatch(r"[-+−]?[1-9]\d{0,2}(\.\d{3})+", c)]
    clear_point = [c for c in cells if re.fullmatch(r"[-+−]?\d*\.\d+([eE][-+]?\d+)?", c) and c not in thousands]
    if thousands and not clear_point:             # «3.000» in a Spanish Excel: dots group thousands
        return ","
    for r in rows:                                # only «1,234»-like cells: a decimal comma too (Excel in Spanish)
        for c in r:
            if re.fullmatch(r"[-+−]?\d{1,3},\d{3}", c.strip()) and not any("." in x for rr in rows for x in rr):
                return ","
    return "."


def _num(cell: str, dec: str = "."):
    """A number written as in Excel with decimal separator ``dec`` («1234.5», «1.234,5», «1,234.5», «-1e3»,
    «−12», «1 234,5») → float; anything else → None. An empty cell → nan."""
    s = cell.strip().replace("\u00a0", "").replace("\u202f", "").replace(" ", "").replace("\u2212", "-")
    if not s:
        return math.nan
    s = s.replace(".", "").replace(",", ".") if dec == "," else s.replace(",", "")
    try:
        v = float(s)
    except ValueError:
        return None
    return v if math.isfinite(v) else None


def _split(lines: list[str]) -> list[list[str]]:
    if any("\t" in ln for ln in lines):
        return [ln.split("\t") for ln in lines]
    if any(";" in ln for ln in lines):
        return [ln.split(";") for ln in lines]
    # comma separated only when no cell would hold a decimal comma: every line has the same number of commas and
    # splitting on spaces does not give several columns
    ws = [ln.split() for ln in lines]
    if all(len(r) <= 1 for r in ws) and any("," in ln for ln in lines):
        return [ln.split(",") for ln in lines]
    return ws


def parse(text: str) -> dict:
    """Columns of the pasted text: header text of each column (rows above the numbers joined), the numbers, and the rows
    left out. Raises ``ValueError`` with a message for the user when there is nothing to compare."""
    lines = [ln.rstrip("\r") for ln in str(text or "").replace("\r\n", "\n").split("\n")]
    lines = [ln for ln in lines if ln.strip()]
    if not lines:
        raise ValueError("The clipboard is empty: copy the columns in Excel first, then press Ctrl+V here")
    rows = _split(lines)
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    dec = _decimal(rows)
    parsed = [[_num(c, dec) for c in r] for r in rows]
    # header rows: at the top, rows with a cell that is not a number
    h = 0
    while h < len(rows) and h < 6 and any(v is None for v in parsed[h]):
        h += 1
    head_rows, data = rows[:h], parsed[h:]
    skipped, good = 0, []
    for r in data:
        if any(v is None for v in r) or all(math.isnan(v) for v in r):
            skipped += 1
            continue
        good.append(r)
    if not good:
        raise ValueError("No numbers found in what was pasted: copy the columns of time, speed and torque (or effort)")
    a = np.array(good, float)
    keep = [j for j in range(width) if not np.all(np.isnan(a[:, j]))]
    a = a[:, keep]
    heads = [" ".join(r[j].strip() for r in head_rows if r[j].strip()) for j in keep]
    # a row with an empty cell in a kept column is left out
    full = ~np.any(np.isnan(a), axis=1)
    skipped += int((~full).sum())
    a = a[full]
    if len(a) < 2:
        raise ValueError("At least two rows of numbers are needed")
    return {"headers": heads, "data": a, "rows": int(len(a)), "skipped": skipped, "header_rows": h, "decimal": dec}


# ------------------------------------------------------------------ what each column is
def _words(head: str) -> set[str]:
    h = head.lower()
    h = re.sub(r"[\[\](){}]", " ", h)
    return set(re.split(r"[\s_:/,;]+", h)) | {h.strip()}


def _guess_head(head: str) -> tuple[str | None, str | None]:
    """Role and unit from a header text («Speed [rpm]», «Par (kNm)», «t / s»…)."""
    if not head:
        return None, None
    low = head.lower()
    unit_role, unit = None, None
    bracket = " ".join(re.findall(r"[\[(]([^\])]*)[\])]", low)) or low
    for rx, role, u in _UNIT_WORDS:
        if re.search(rx, bracket):
            unit_role, unit = role, u
            break
    w = _words(head)
    role = None
    for r in ("time", "torque", "effort", "speed"):
        if any(k in w for k in _WORDS[r]) or any(len(k) > 3 and k in low for k in _WORDS[r]):
            role = r
            break
    if role is None:
        role = unit_role
    if role and unit_role and role != unit_role and not (role in ("torque", "effort") and unit_role in ("torque", "effort")):
        unit = None
    if role in ("torque", "effort") and unit_role in ("torque", "effort"):
        role = unit_role               # «Effort [kN·m]» is a torque; the unit decides
    return role, unit


MOTOR_SPEED, VEHICLE_SPEED = ("rpm", "rad/s"), ("km/h", "m/s")


# ------------------------------------------------------------------ traction battery columns (REQ-PERF-102)
_BAT_WORDS = {
    "soc": ("soc", "state of charge", "estado de carga", "ladezustand", "carga"),
    "cell": ("cell", "celda", "zelle", "temperature", "temperatura", "temp", "t_cell", "tcell", "t cell", "°c", "degc"),
    "power": ("power", "potencia", "leistung", "puissance", "p", "p_bat", "pbat", "kw", "mw"),
}


def _guess_bat(head: str) -> tuple[str | None, str | None]:
    """Role and unit of a battery column from its header («SOC [%]», «T cell (°C)», «P [kW]»…)."""
    if not head:
        return None, None
    low = head.lower()
    bracket = " ".join(re.findall(r"[\[(]([^\])]*)[\])]", low)) or low
    w = _words(head)
    for r in ("soc", "cell", "power"):
        if any(k in w for k in _BAT_WORDS[r]) or any(len(k) > 3 and k in low for k in _BAT_WORDS[r]):
            unit = None
            if r == "soc":
                unit = "%" if "%" in low else ("p.u." if re.search(r"p\.?u\.?|0\s*[-…]\s*1", bracket) else None)
            elif r == "cell":
                unit = "K" if re.search(r"(?<![°º])\bk\b", bracket) and "°" not in bracket else "°C"
            else:
                unit = "MW" if re.search(r"\bmw\b", bracket) else "kW" if re.search(r"\bkw\b", bracket) else \
                    "W" if re.search(r"\bw\b", bracket) else None
            return r, unit
    if "%" in low:
        return "soc", "%"
    if "°" in low:
        return "cell", "°C"
    r, u = _guess_head(head)
    return ("time", u) if r == "time" else (None, None)


def _looks_battery(parsed: dict) -> bool:
    heads = parsed["headers"]
    motor = [_guess_head(h)[0] for h in heads]
    bat = [_guess_bat(h)[0] for h in heads]
    if any(r in ("soc", "cell") for r in bat):
        return True
    return "power" in bat and not any(r in ("speed", "torque", "effort") for r in motor)


def _guess_battery(parsed: dict) -> dict:
    heads, a = parsed["headers"], parsed["data"]
    n = a.shape[1]
    roles, units = ["ignore"] * n, {}
    for j, h in enumerate(heads):
        r, u = _guess_bat(h)
        if r and r not in roles:
            roles[j] = r
            if u:
                units[r] = u
    if "time" not in roles:
        for j in range(n):
            if roles[j] == "ignore" and np.all(np.diff(a[:, j]) >= 0) and a[-1, j] > a[0, j]:
                roles[j] = "time"
                break
    free = [j for j in range(n) if roles[j] == "ignore" and not heads[j]]
    for r in BATTERY_ROLES:                       # no headers: power, cell temperature, SOC in that order
        if r not in roles and free:
            roles[free.pop(0)] = r
    return {"kind": "battery", "roles": roles, "units": fill_units(a, roles, units, "battery")}


def guess(parsed: dict, kind: str | None = None) -> dict:
    """Proposed kind (motor cycle or vehicle level), role of every column and unit of each role. With several speed
    columns (motor rpm and vehicle km/h) or both a torque and an effort, the ones of the kind are taken: the motor
    speed and the torque for a motor cycle, the vehicle speed and the effort at vehicle level."""
    if kind == "battery" or (kind not in KINDS and _looks_battery(parsed)):
        return _guess_battery(parsed)
    heads, a = parsed["headers"], parsed["data"]
    n = a.shape[1]
    by_head = [_guess_head(h) for h in heads]
    cand: dict[str, list[tuple[int, str | None]]] = {"time": [], "speed": [], "torque": [], "effort": []}
    for j, (r, u) in enumerate(by_head):
        if r in cand:
            cand[r].append((j, u))
    if kind not in KINDS:
        motor = bool(cand["torque"]) or any(u in MOTOR_SPEED for _, u in cand["speed"])
        if cand["effort"] and not cand["torque"] and any(u in VEHICLE_SPEED for _, u in cand["speed"]):
            motor = False
        kind = "motor" if motor else ("vehicle" if (cand["effort"] or cand["speed"]) else None)
    roles: list[str] = ["ignore"] * n
    units: dict[str, str] = {}

    def take(role, j, u):
        roles[j] = role
        if u:
            units[role] = u

    if cand["time"]:
        take("time", *cand["time"][0])
    if cand["speed"]:
        want = MOTOR_SPEED if kind == "motor" else VEHICLE_SPEED if kind == "vehicle" else ()
        pick = (next((c for c in cand["speed"] if c[1] in want), None)
                or next((c for c in cand["speed"] if c[1] is None), None) or cand["speed"][0])
        take("speed", *pick)
    load = "torque" if kind == "motor" else "effort" if kind == "vehicle" else None
    if load and (cand[load] or cand["effort" if load == "torque" else "torque"]):
        take(load, *(cand[load] or cand["effort" if load == "torque" else "torque"])[0])
        if load not in units or (units.get(load) not in UNITS[load]):
            units.pop(load, None)
    if "time" not in roles:
        for j in range(n):
            if roles[j] == "ignore" and not by_head[j][0] and np.all(np.diff(a[:, j]) >= 0) and a[-1, j] > a[0, j]:
                roles[j] = "time"
                break
        else:                                      # no column grows: the first free one, so the user is told why
            free0 = [j for j in range(n) if roles[j] == "ignore" and not by_head[j][0]] or \
                    [j for j in range(n) if roles[j] == "ignore"]
            if free0:
                roles[free0[0]] = "time"
    free = [j for j in range(n) if roles[j] == "ignore" and not by_head[j][0]]
    if "speed" not in roles and free:
        roles[free.pop(0)] = "speed"
    if kind is None:
        kind = "motor" if _speed_is_rpm(a, roles, units) else "vehicle"
    load = "torque" if kind == "motor" else "effort"
    if load not in roles and free:
        roles[free.pop(0)] = load
    units = fill_units(a, roles, units, kind)
    return {"kind": kind, "roles": roles, "units": units}


def _speed_is_rpm(a, roles, units) -> bool:
    if units.get("speed"):
        return units["speed"] in ("rpm", "rad/s")
    if "speed" not in roles:
        return False
    return float(np.nanmax(np.abs(a[:, roles.index("speed")]))) > 400


def fill_units(a, roles, units: dict, kind: str) -> dict:
    """The unit of every role not given, from the size of the values; a unit that does not fit the kind is replaced."""
    out = dict(units)
    col = lambda r: a[:, roles.index(r)] if r in roles else None   # noqa: E731
    if out.get("time") not in UNITS["time"]:
        out["time"] = "s"
    if kind == "battery":
        for k in ("speed", "torque", "effort"):
            out.pop(k, None)
        for r, dflt in (("power", lambda v: "W" if np.nanmax(np.abs(v)) > 20000 else "kW"),
                        ("cell", lambda v: "K" if np.nanmin(v) > 200 else "°C"),
                        ("soc", lambda v: "p.u." if np.nanmax(np.abs(v)) <= 1.0 else "%")):
            v = col(r)
            if v is None:
                out.pop(r, None)
            elif out.get(r) not in UNITS[r]:
                out[r] = dflt(v)
        return out
    for k in BATTERY_ROLES:
        out.pop(k, None)
    sp = UNITS["speed_motor" if kind == "motor" else "speed_vehicle"]
    if out.get("speed") not in sp:
        out["speed"] = "rpm" if kind == "motor" else "km/h"
    if kind == "motor":
        if out.get("torque") not in UNITS["torque"]:
            v = col("torque")
            out["torque"] = "kN·m" if v is not None and np.nanmax(np.abs(v)) < 50 else "N·m"
        out.pop("effort", None)
    else:
        if out.get("effort") not in UNITS["effort"]:
            v = col("effort")
            out["effort"] = "N" if v is not None and np.nanmax(np.abs(v)) > 2000 else "kN"
        out.pop("torque", None)
    return out


# ------------------------------------------------------------------ the cycle in base units
def thin(t: np.ndarray, cols: list[np.ndarray], max_points: int = MAX_POINTS) -> np.ndarray:
    """Indices that keep at most about ``max_points`` points: the first and last point of each bucket and the minimum
    and maximum of every column in it (no peak is lost)."""
    n = len(t)
    if n <= max_points:
        return np.arange(n)
    per = max(1, int(math.ceil(n / (max_points / (2 + 2 * len(cols))))))
    keep = np.zeros(n, bool)
    keep[0] = keep[-1] = True
    for s in range(0, n, per):
        e = min(n, s + per)
        keep[s] = True
        for c in cols:
            seg = c[s:e]
            keep[s + int(np.argmin(seg))] = True
            keep[s + int(np.argmax(seg))] = True
    return np.flatnonzero(keep)


def build(parsed: dict, kind: str, roles: list[str], units: dict) -> dict:
    """The cycle in base units: ``t`` (s, from 0), ``speed`` (rpm for a motor cycle, km/h at vehicle level) and
    ``load`` (torque per motor in N·m, or tractive effort in kN). Raises ``ValueError`` for the user."""
    if kind not in KINDS:
        raise ValueError(f"Unknown kind of cycle «{kind}»")
    a = parsed["data"]
    if len(roles) != a.shape[1]:
        raise ValueError("Choose what every column is")
    if kind == "battery":
        return _build_battery(a, roles, units)
    load_role = "torque" if kind == "motor" else "effort"
    for r, lab in (("time", "time"), ("speed", "speed"), (load_role, load_role)):
        if roles.count(r) != 1:
            raise ValueError(f"Choose one column as {lab}" if r not in roles else f"Only one column can be the {lab}")
    units = fill_units(a, roles, units, kind)
    t = a[:, roles.index("time")] * UNITS["time"][units["time"]]
    if np.any(np.diff(t) < 0):
        k = int(np.flatnonzero(np.diff(t) < 0)[0]) + 2
        raise ValueError(f"The time decreases at row {k} of the numbers: check the time column")
    sp = a[:, roles.index("speed")] * UNITS["speed_motor" if kind == "motor" else "speed_vehicle"][units["speed"]]
    ld = a[:, roles.index(load_role)] * UNITS[load_role][units[load_role]]
    t = t - t[0]
    idx = thin(t, [sp, ld])
    return {"kind": kind, "units": units, "t": [round(float(x), 3) for x in t[idx]],
            "speed": [round(float(x), 3) for x in sp[idx]], "load": [round(float(x), 3) for x in ld[idx]],
            "rows": int(len(t))}


def _build_battery(a: np.ndarray, roles: list[str], units: dict) -> dict:
    """Battery columns in base units: ``t`` (s, from 0), ``power`` (kW, + discharge), ``cell`` (°C), ``soc`` (%)."""
    for r in ("time", *BATTERY_ROLES):
        if roles.count(r) > 1:
            raise ValueError(f"Only one column can be the {BATTERY_LABELS[r].lower()}")
    if "time" not in roles:
        raise ValueError("Choose one column as time")
    if not any(r in roles for r in BATTERY_ROLES):
        raise ValueError("Choose at least one column as power, cell temperature or SOC")
    units = fill_units(a, roles, units, "battery")
    t = a[:, roles.index("time")] * UNITS["time"][units["time"]]
    if np.any(np.diff(t) < 0):
        k = int(np.flatnonzero(np.diff(t) < 0)[0]) + 2
        raise ValueError(f"The time decreases at row {k} of the numbers: check the time column")
    cols = {}
    for r in BATTERY_ROLES:
        if r in roles:
            v = a[:, roles.index(r)] * UNITS[r][units[r]]
            cols[r] = v - 273.15 if r == "cell" and units[r] == "K" else v
    t = t - t[0]
    idx = thin(t, list(cols.values()))
    return {"kind": "battery", "units": units, "t": [round(float(x), 3) for x in t[idx]], "rows": int(len(t)),
            **{k: [round(float(x), 4) for x in v[idx]] for k, v in cols.items()}}


BATTERY_LABELS = {"time": "Time", "power": "Power", "cell": "Cell temperature", "soc": "SOC"}


def read(text: str, kind: str | None = None, roles: list | None = None, units: dict | None = None) -> dict:
    """Parse the pasted text and build the cycle with the choices given (the proposed ones where missing)."""
    p = parse(text)
    g = guess(p, kind if kind in KINDS else None)
    kind = g["kind"]
    given = roles is not None and len(roles) == p["data"].shape[1]
    roles = [r if r in ROLES else "ignore" for r in (roles if given else g["roles"])]
    u = dict(g["units"]) if not given else {}
    if given:                                      # units read from the headers of the columns chosen
        for j, r in enumerate(roles):
            hr, hu = (_guess_bat if kind == "battery" else _guess_head)(p["headers"][j])
            if r != "ignore" and hu and (r == hr or {r, hr} <= {"torque", "effort"}):
                u[r] = hu
    u.update({k: v for k, v in (units or {}).items() if v})
    a = p["data"]
    cols = [{"header": p["headers"][j], "min": round(float(a[:, j].min()), 4), "max": round(float(a[:, j].max()), 4),
             "first": [round(float(x), 4) for x in a[:5, j]]} for j in range(a.shape[1])]
    out = {"kind": kind, "roles": roles, "units": fill_units(a, roles, u, kind), "columns": cols, "rows": p["rows"],
           "skipped": p["skipped"], "header_rows": p["header_rows"], "guess": g}
    try:
        out["cycle"] = build(p, kind, roles, out["units"])
    except ValueError as exc:
        out["error"] = str(exc)
    return out


# ------------------------------------------------------------------ comparison with a case
def drive_params(drive: dict | None) -> dict:
    """Gear ratio, gear efficiency, wheel diameter (mm) and motors in traction of the vehicle of SimTool."""
    d = drive or {}
    return {"ratio": d.get("ratio"), "eta_gear": d.get("eta_gear"),
            "wheel_mm": round(float(d["D"]) * 1e3, 1) if d.get("D") else None, "motors": d.get("n_traction")}


def _params(p: dict, fallback: dict) -> tuple[float, float, float, float]:
    def val(k, lab, lo, hi):
        v = p.get(k) if p.get(k) not in (None, "") else fallback.get(k)
        try:
            v = float(v)
        except (TypeError, ValueError):
            raise ValueError(f"{lab}: give a number") from None
        if not (lo < v <= hi):
            raise ValueError(f"{lab}: {v:g} is out of range")
        return v
    return (val("ratio", "Gear ratio", 0, 100), val("eta_gear", "Gear efficiency", 0, 1),
            val("wheel_mm", "Wheel diameter (mm)", 100, 3000), val("motors", "Motors in traction", 0, 200))


def to_vehicle(cycle: dict, params: dict, fallback: dict | None = None) -> dict:
    """Vehicle speed (km/h) and effort of the motors at the wheel (kN) of a cycle; a motor cycle is converted with the
    gear and wheel of the other software (traction × efficiency, braking ÷ efficiency, as REQ-PERF-047)."""
    t = np.asarray(cycle["t"], float)
    sp, ld = np.asarray(cycle["speed"], float), np.asarray(cycle["load"], float)
    if cycle.get("kind") != "motor":
        return {"t": t, "v": sp, "F": ld}
    i, eta, D, N = _params(params or {}, fallback or {})
    r = D / 2e3
    v = sp * RPM / i * r * 3.6
    F = np.where(ld >= 0, ld * i * eta * N / r, ld * i * N / (eta * r)) / 1e3
    return {"t": t, "v": v, "F": F, "n": sp, "T": ld}


def from_run(res: dict) -> dict:
    """The same quantities from the run of a SimTool case: speed, effort of the motors at the wheel (traction −
    electric brake) and, when the case has motor data, the motor speed and torque per motor."""
    t = np.asarray(res["t"], float)
    order = np.argsort(t, kind="stable")
    out = {"t": t[order] - t[order][0], "v": np.asarray(res["v_kmh"], float)[order],
           "F": (np.asarray(res["F_trac"], float) - np.asarray(res["F_el"], float))[order] / 1e3}
    if res.get("drive"):
        from ..thermal.run import profile_from_run
        p = profile_from_run(res)
        out["n"], out["T"] = np.asarray(p["n"], float), np.asarray(p["T"], float)
    return out


def figures(s: dict) -> dict:
    """Key figures of a series: duration, distance, speeds, efforts, energies at the wheel and, for a motor cycle,
    the motor speed and torques."""
    t, v, F = s["t"], s["v"], s["F"]
    dt = np.diff(t)
    mid = lambda y: (y[1:] + y[:-1]) / 2                       # noqa: E731
    vm = mid(v) / 3.6
    P = mid(F) * 1e3 * vm
    dur = float(t[-1] - t[0]) if len(t) else 0.0
    out = {"duration_s": dur, "distance_km": float(np.sum(vm * dt) / 1e3), "v_max_kmh": float(np.max(v)),
           "F_max_kN": float(np.max(F)), "F_brake_kN": float(-np.min(F)) if np.min(F) < 0 else 0.0,
           "F_rms_kN": float(math.sqrt(np.sum(mid(F ** 2) * dt) / dur)) if dur > 0 else float(np.sqrt(np.mean(F ** 2))),
           "E_trac_kWh": float(np.sum(np.clip(P, 0, None) * dt) / 3.6e6),
           "E_brake_kWh": float(np.sum(np.clip(-P, 0, None) * dt) / 3.6e6)}
    if "n" in s:
        n, T = s["n"], s["T"]
        out.update({"n_max_rpm": float(np.max(n)), "T_max_Nm": float(np.max(T)), "T_min_Nm": float(np.min(T)),
                    "T_rms_Nm": float(math.sqrt(np.sum(mid(T ** 2) * dt) / dur)) if dur > 0 else float(np.sqrt(np.mean(T ** 2)))})
    return out


FIGURES = [("duration_s", "Duration", "s", 0), ("distance_km", "Distance", "km", 3), ("v_max_kmh", "Maximum speed", "km/h", 1),
           ("F_max_kN", "Maximum traction effort", "kN", 1), ("F_brake_kN", "Maximum electric braking effort", "kN", 1),
           ("F_rms_kN", "RMS effort", "kN", 1), ("E_trac_kWh", "Traction energy at the wheel", "kWh", 2),
           ("E_brake_kWh", "Braking energy at the wheel", "kWh", 2), ("n_max_rpm", "Maximum motor speed", "rpm", 0),
           ("T_max_Nm", "Maximum torque per motor", "N·m", 0), ("T_min_Nm", "Minimum torque per motor", "N·m", 0),
           ("T_rms_Nm", "RMS torque per motor", "N·m", 0)]


def _thin_series(s: dict, max_points: int = 4000) -> dict:
    keys = [k for k in ("v", "F", "n", "T") if k in s]
    idx = thin(s["t"], [s[k] for k in keys], max_points)
    return {k: [round(float(x), 3) for x in np.asarray(s[k], float)[idx]] for k in ["t", *keys]}


def compare(res: dict, cycle: dict) -> dict:
    """The pasted cycle next to the run of a case: both series (for the plots), the key figures of both and the
    difference (other − SimTool, and % of SimTool). The time shift of the cycle is added to its time."""
    sim = from_run(res)
    fb = drive_params(res.get("drive"))
    ext = to_vehicle(cycle, cycle.get("params") or {}, fb)
    shift = float(cycle.get("shift_s") or 0)
    a, b = figures(sim), figures(ext)
    rows = []
    for k, lab, unit, dec in FIGURES:
        if k not in a or k not in b:
            continue
        x, y = a.get(k), b.get(k)
        d = None if x is None or y is None else y - x
        rows.append({"key": k, "label": lab, "unit": unit, "dec": dec, "simtool": x, "other": y, "diff": d,
                     "pct": (100 * d / abs(x)) if d is not None and abs(x) > 1e-9 else None})
    ext_out = _thin_series(ext)
    ext_out["t"] = [round(x + shift, 3) for x in ext_out["t"]]
    return {"simtool": _thin_series(sim), "other": ext_out, "rows": rows, "params": fb,
            "motor": "n" in ext and "n" in sim}


# ------------------------------------------------------------------ traction battery against SimTool (REQ-PERF-102)
BATTERY_FIGURES = [("duration_s", "Duration", "s", 0), ("P_dis_kW", "Maximum discharge power", "kW", 1),
                   ("P_ch_kW", "Maximum charge power", "kW", 1), ("E_dis_kWh", "Energy discharged", "kWh", 2),
                   ("E_ch_kWh", "Energy charged", "kWh", 2), ("T_max_C", "Maximum cell temperature", "°C", 1),
                   ("T_end_C", "Cell temperature at the end", "°C", 1), ("soc_min_pct", "Minimum SOC", "%", 1),
                   ("soc_end_pct", "SOC at the end", "%", 1)]


def battery_figures(s: dict) -> dict:
    """Key figures of a battery series ``{t (s), P (kW), T (°C), soc (%)}``; only those of the quantities given."""
    t = np.asarray(s["t"], float)
    out = {"duration_s": float(t[-1] - t[0]) if len(t) else 0.0}
    if s.get("P") is not None:
        P = np.asarray(s["P"], float)
        dt, Pm = np.diff(t), (P[1:] + P[:-1]) / 2
        out.update({"P_dis_kW": float(max(0.0, np.max(P))), "P_ch_kW": float(max(0.0, -np.min(P))),
                    "E_dis_kWh": float(np.sum(np.clip(Pm, 0, None) * dt) / 3600),
                    "E_ch_kWh": float(np.sum(np.clip(-Pm, 0, None) * dt) / 3600)})
    if s.get("T") is not None:
        T = np.asarray(s["T"], float)
        out.update({"T_max_C": float(np.max(T)), "T_end_C": float(T[-1])})
    if s.get("soc") is not None:
        q = np.asarray(s["soc"], float)
        out.update({"soc_min_pct": float(np.min(q)), "soc_end_pct": float(q[-1])})
    return out


def compare_battery(project: dict, res: dict, cycle: dict) -> dict:
    """The pasted battery columns next to the battery thermal run of the case (REQ-PERF-102)."""
    from ..battery.run import nodes
    from ..thermal import battery as tbat
    bats = [n for n in nodes(project) if (n.get("params") or {}).get("model")]
    if not bats:
        raise ValueError("No traction battery with a model in the power architecture: load its model in its form")
    node = next((n for n in bats if n.get("id") == cycle.get("battery")), bats[0])
    run = tbat.run_case(project, res, node)
    t = np.asarray(run["time"], float)
    sim = {"t": t - t[0], "P": np.asarray(run["P"], float) / 1e3, "T": np.asarray(run["T"], float),
           "soc": np.asarray(run["soc"], float) * 100}
    ext = {"t": np.asarray(cycle["t"], float), "P": cycle.get("power"), "T": cycle.get("cell"), "soc": cycle.get("soc")}
    a, b = battery_figures(sim), battery_figures(ext)
    rows = []
    for k, lab, unit, dec in BATTERY_FIGURES:
        if k not in a or k not in b:
            continue
        x, y = a[k], b[k]
        d = y - x
        rows.append({"key": k, "label": lab, "unit": unit, "dec": dec, "simtool": x, "other": y, "diff": d,
                     "pct": (100 * d / abs(x)) if abs(x) > 1e-9 else None})
    shift = float(cycle.get("shift_s") or 0)

    def thin_s(s: dict) -> dict:
        keys = [k for k in ("P", "T", "soc") if s.get(k) is not None]
        tt = np.asarray(s["t"], float)
        idx = thin(tt, [np.asarray(s[k], float) for k in keys], 4000)
        return {k: [round(float(x), 3) for x in np.asarray(s[k], float)[idx]] for k in ["t", *keys]}
    other = thin_s(ext)
    other["t"] = [round(x + shift, 3) for x in other["t"]]
    return {"kind": "battery", "simtool": thin_s(sim), "other": other, "rows": rows,
            "battery": {"id": node.get("id"), "name": node.get("name") or node.get("id")},
            "batteries": [{"id": n.get("id"), "name": n.get("name") or n.get("id")} for n in bats],
            "repeat": run.get("repeat_label")}
