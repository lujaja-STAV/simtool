"""Running resistance formulas (REQ-VEH-098).

Every formula is one entry of ``FORMULAS``: its name, the formula written out (HTML for the form, text for reports),
its fields (key with unit suffix, label, unit, default) and two functions:

* ``abc(p, w_kN)`` gives the equivalent Davis coefficients ``A + B·v + C·v²`` (kN, kN/(km/h), kN/(km/h)²) for a vehicle
  of weight ``w_kN`` (static mass · g). Every formula of the catalogue is a polynomial of degree 2 in v, so the
  simulation keeps working with A, B and C and never needs to know the formula.
* ``curve_k(p)`` gives Kb in m when the formula carries its own curve term (Kb/r)·m·g, which then **replaces** the
  Röckl curve resistance (no double counting), or ``None`` to keep Röckl.

Adding a formula = one more entry here; the vehicle form, the report and the simulation read the catalogue.
The parameters of the Davis formula stay in ``vehicle.davis`` (as always); those of the others are in
``vehicle.running_resistance.<formula id>``, and ``vehicle.running_resistance.formula`` names the one in use.
"""
from __future__ import annotations

from .layout import G


def _num(p: dict, key: str, label: str) -> float:
    v = p.get(key)
    if v in (None, ""):
        return 0.0
    try:
        return float(v)
    except (TypeError, ValueError):
        raise ValueError(f"Running resistance: {label} must be a number (it is «{v}»)") from None


def _davis_abc(p: dict, w: float) -> tuple[float, float, float]:
    return _num(p, "A_kN", "A"), _num(p, "B_kN_per_kmh", "B"), _num(p, "C_kN_per_kmh2", "C")


def _extended_abc(p: dict, w: float) -> tuple[float, float, float]:
    """R = C + C0·w + C1·w·v + C2·(v+v0)² + C3·w·(v+v0)², expanded in powers of v."""
    c, c0, c1 = _num(p, "C_kN", "C"), _num(p, "C0", "C0"), _num(p, "C1_per_kmh", "C1")
    c2, c3, v0 = _num(p, "C2_kN_per_kmh2", "C2"), _num(p, "C3_per_kmh2", "C3"), _num(p, "vo_kmh", "v0")
    q = c2 + c3 * w                                   # coefficient of (v+v0)², kN/(km/h)²
    return c + c0 * w + q * v0 ** 2, c1 * w + 2 * q * v0, q


def _extended_curve(p: dict) -> float | None:
    if str(p.get("curve") or "kb") == "rockl":
        return None
    return _num(p, "Kb_m", "Kb")


FORMULAS: dict[str, dict] = {
    "davis": {
        "label": "Davis",
        "text": "R = A + B·v + C·v²",
        "html": "R = A + B·v + C·v<sup>2</sup>",
        "where": "v in km/h.",
        "store": "davis",                              # kept where it always was
        "fields": [("A_kN", "A", "kN", 1.2), ("B_kN_per_kmh", "B", "kN/(km/h)", 0.01),
                   ("C_kN_per_kmh2", "C", "kN/(km/h)²", 0.00045)],
        "scaled": ["A_kN", "B_kN_per_kmh", "C_kN_per_kmh2"],
        "abc": _davis_abc,
        "curve_k": lambda p: None,
    },
    "extended": {
        "label": "Extended",
        "text": "R = C + C₀·m·g + C₁·m·g·v + C₂·(v+v₀)² + C₃·m·g·(v+v₀)² + (Kb/r)·m·g",
        "html": ("R = C + C<sub>0</sub>·m·g + C<sub>1</sub>·m·g·v + C<sub>2</sub>·(v+v<sub>0</sub>)<sup>2</sup> + "
                 "C<sub>3</sub>·m·g·(v+v<sub>0</sub>)<sup>2</sup> + "
                 "<span class=\"frac\"><span>K<sub>b</sub></span><span>r</span></span>·m·g"),
        "where": "v in km/h; m·g: weight of the vehicle in kN (static mass of the load case); v₀: head wind speed; "
                 "r: radius of the curve in m.",
        "fields": [("C_kN", "C", "kN", 0.0), ("C0", "C₀", "–", 0.0015), ("C1_per_kmh", "C₁", "1/(km/h)", 2.5e-6),
                   ("C2_kN_per_kmh2", "C₂", "kN/(km/h)²", 0.0004), ("C3_per_kmh2", "C₃", "1/(km/h)²", 0.0),
                   ("vo_kmh", "v₀ (head wind)", "km/h", 0.0), ("Kb_m", "Kb (curves)", "m", 0.0)],
        "choices": {"curve": [("kb", "Kb/r term"), ("rockl", "Röckl (Kb unused)")]},
        "scaled": ["C_kN", "C0", "C1_per_kmh", "C2_kN_per_kmh2", "C3_per_kmh2"],
        "abc": _extended_abc,
        "curve_k": _extended_curve,
    },
}
DEFAULT = "davis"
_ASCII_SUB = str.maketrans("₀₁₂₃", "0123")           # reports: plain digits, whatever the font of the PDF


def formula_id(veh: dict) -> str:
    f = str(((veh.get("running_resistance") or {}).get("formula")) or DEFAULT)
    if f not in FORMULAS:
        raise ValueError(f"Unknown running resistance formula «{f}»")
    return f


def params(veh: dict, fid: str | None = None) -> dict:
    """Parameters of a formula (the one in use by default), defaults filled in for missing keys."""
    fid = fid or formula_id(veh)
    f = FORMULAS[fid]
    stored = veh.get(f["store"]) if f.get("store") else (veh.get("running_resistance") or {}).get(fid)
    if f.get("store"):                                 # Davis: as always, a missing value is 0
        return dict(stored) if isinstance(stored, dict) else {}
    p = {k: d for k, _, _, d in f["fields"]}
    p.update({k: c[0][0] for k, c in (f.get("choices") or {}).items()})
    if isinstance(stored, dict):
        p.update({k: v for k, v in stored.items() if v not in (None, "")})
    return p


def coefficients(veh: dict, m_static_kg: float) -> tuple[float, float, float, float | None]:
    """A, B, C in N, N/(km/h), N/(km/h)² of the vehicle, and Kb (m) when the formula replaces Röckl."""
    fid = formula_id(veh)
    f, p = FORMULAS[fid], params(veh, fid)
    w = m_static_kg * G / 1e3
    a, b, c = f["abc"](p, w)
    return a * 1e3, b * 1e3, c * 1e3, f["curve_k"](p)


def scale(veh: dict, k: float) -> None:
    """Multiply the force coefficients of the formula in use by k (sweeps, REQ-PERF-074)."""
    fid = formula_id(veh)
    f = FORMULAS[fid]
    p = params(veh, fid)
    for key in f["scaled"]:
        try:
            p[key] = float(p[key]) * k
        except (KeyError, TypeError, ValueError):
            pass
    if f.get("store"):
        veh[f["store"]] = p
    else:
        veh.setdefault("running_resistance", {"formula": fid})[fid] = p


def describe(veh: dict) -> str:
    """The formula in use and its values, one line (reports, split view)."""
    fid = formula_id(veh)
    f, p = FORMULAS[fid], params(veh, fid)
    def one(k, lab, u):
        v = p.get(k)
        txt = f"{v:g}" if isinstance(v, (int, float)) and not isinstance(v, bool) else ("—" if v in (None, "") else str(v))
        return f"{lab.split(' ')[0]} = {txt}" + (f" {u}" if u != "–" else "")
    vals = ", ".join(one(k, lab, u) for k, lab, u, _ in f["fields"])
    curve = ""
    if "curve" in p:
        curve = "; curves: Kb/r" if f["curve_k"](p) is not None else "; curves: Röckl"
    return f"{f['label']}: {f['text']} ({vals}{curve})".translate(_ASCII_SUB)


def equivalents(veh: dict, loads: dict[str, float], v_ref_kmh: float = 100.0) -> dict:
    """Per load case (static mass in t): equivalent A, B, C (kN…) and R at v_ref (kN), for the form (REQ-VEH-098 (2))."""
    out = {}
    for L, m_t in loads.items():
        A, B, C, _ = coefficients(veh, m_t * 1e3)
        out[L] = {"A_kN": A / 1e3, "B_kN_per_kmh": B / 1e3, "C_kN_per_kmh2": C / 1e3,
                  "R_ref_kN": (A + B * v_ref_kmh + C * v_ref_kmh ** 2) / 1e3}
    kb = coefficients(veh, 0.0)[3]
    return {"formula": formula_id(veh), "v_ref_kmh": v_ref_kmh, "loads": out, "curve": "rockl" if kb is None else "kb",
            "Kb_m": kb}


def catalogue() -> list[dict]:
    """The formulas for the form: id, label, html, where, fields [{key, label, unit, default}], choices."""
    return [{"id": i, "label": f["label"], "html": f["html"], "text": f["text"], "where": f["where"],
             "store": f.get("store"),
             "fields": [{"key": k, "label": lab, "unit": u, "default": d} for k, lab, u, d in f["fields"]],
             "choices": {k: [list(o) for o in c] for k, c in (f.get("choices") or {}).items()}}
            for i, f in FORMULAS.items()]
