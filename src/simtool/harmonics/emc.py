"""EMC requirements by frequency band and their evaluation.

A requirement sets a quantity (e.g. the current in the track-circuit
receivers or the pantograph current), the elements it applies to, the unit of
the limit and a list of bands. Each band has a centre frequency, width, filter type and
limit. The value evaluated in a band is the RMS value at the filter output:

    X_band = √( Σ |X(f)|² · |H(f)|² )            (model lines)
    X_band = √( Σ |X_k|² · |H(f_k)|² / ENBW )    (FFT of a measurement)

with |X| as RMS value and ENBW the equivalent noise bandwidth of the
window in bins (1 rectangular, 1.5 Hann), so that the energy that the window
spreads over neighbouring bins is not counted twice.

Filters: rectangular (|H| = 1 inside the band) or Butterworth band-pass
of order n: |H|² = 1 / (1 + ((f² − fc²) / (f·BW))^(2n)).
"""
from __future__ import annotations

import math

import numpy as np

QUANTITIES = {
    "rx_current": {"label": "Track-circuit receiver current", "element": "track_circuit_rx",
                   "key": "I_receiver", "base": "A"},
    "line_current": {"label": "Pantograph current of the vehicle", "element": "vehicle",
                     "key": "I_pantograph", "base": "A"},
    "line_voltage": {"label": "Pantograph voltage", "element": "vehicle", "key": "U_pantograph", "base": "V"},
    "ss_current": {"label": "Substation output current", "element": "substation",
                   "key": "I_out", "base": "A"},
}
UNITS = {"A": ("A", 1.0), "mA": ("A", 1e3), "V": ("V", 1.0), "mV": ("V", 1e3), "dBuA": ("A", None)}
FILTERS = {"rect": "Rectangular", "butterworth": "Butterworth"}


def default_requirements() -> list[dict]:
    """Example requirements (generic and illustrative, not from any standard)."""
    return [
        {"id": "EMC-01", "name": "Current in track-circuit receivers", "reference": "Illustrative example",
         "quantity": "rx_current", "target": "*", "unit": "mA", "integration_ms": 500, "notes": "",
         "bands": [{"f_c_Hz": 100, "bw_Hz": 20, "filter": "butterworth", "order": 4, "limit": 10},
                   {"f_c_Hz": 600, "bw_Hz": 60, "filter": "butterworth", "order": 4, "limit": 5},
                   {"f_c_Hz": 1200, "bw_Hz": 100, "filter": "rect", "order": 1, "limit": 2}]},
        {"id": "EMC-02", "name": "Pantograph current of the vehicle", "reference": "Illustrative example",
         "quantity": "line_current", "target": "*", "unit": "A", "integration_ms": 500, "notes": "",
         "bands": [{"f_c_Hz": 300, "bw_Hz": 40, "filter": "rect", "order": 1, "limit": 3},
                   {"f_c_Hz": 600, "bw_Hz": 60, "filter": "rect", "order": 1, "limit": 3},
                   {"f_c_Hz": 1200, "bw_Hz": 100, "filter": "rect", "order": 1, "limit": 1}]},
    ]


def response(f, band: dict):
    f = np.asarray(f, float)
    fc, bw = float(band["f_c_Hz"]), float(band["bw_Hz"])
    if band.get("filter", "rect") == "butterworth":
        n = int(band.get("order") or 2)
        with np.errstate(divide="ignore", invalid="ignore"):
            r = (f ** 2 - fc ** 2) / (np.maximum(f, 1e-9) * bw)
        return 1 / np.sqrt(1 + r ** (2 * n))
    return ((f >= fc - bw / 2) & (f <= fc + bw / 2)).astype(float)


def to_unit(x_base: float, unit: str) -> float:
    if unit == "dBuA":
        return 20 * math.log10(max(x_base, 1e-12) / 1e-6)
    return x_base * UNITS.get(unit, ("", 1.0))[1]


def band_value(freqs, mags_rms, band: dict, enbw: float = 1.0) -> float:
    h = response(freqs, band)
    return float(np.sqrt(np.sum((np.asarray(mags_rms) * h) ** 2) / enbw))


def evaluate_spectrum(freqs, mags_rms, req: dict, enbw: float = 1.0) -> list[dict]:
    unit = req.get("unit", "A")
    out = []
    for b in req.get("bands") or []:
        v = to_unit(band_value(freqs, mags_rms, b, enbw), unit)
        lim = float(b["limit"])
        if unit == "dBuA":
            margin = lim - v
        else:
            margin = 20 * math.log10(lim / v) if v > 0 and lim > 0 else float("inf")
        out.append({"f_c_Hz": float(b["f_c_Hz"]), "bw_Hz": float(b["bw_Hz"]), "filter": b.get("filter", "rect"),
                    "order": int(b.get("order") or 1), "limit": lim, "value": v, "unit": unit,
                    "margin_dB": margin if math.isfinite(margin) else None, "pass": v <= lim})
    return out


def targets(net, req: dict, missing: list | None = None) -> list[str]:
    """Elements a requirement is evaluated on. Names that are not in the network any more (deleted or renamed)
    are skipped and returned in ``missing`` (REQ-HARM-010); without ``missing`` they raise."""
    q = QUANTITIES.get(req.get("quantity"))
    if q is None:
        raise ValueError(f"{req.get('id')}: unknown quantity {req.get('quantity')}")
    names = [e.name for e in net.elements if e.type_name == q["element"]]
    t = req.get("target") or "*"
    if t != "*":
        want = [s.strip() for s in str(t).split(",") if s.strip()]
        gone = [w for w in want if w not in names]
        if gone and missing is None:
            raise ValueError(f"{req.get('id')}: elements not found {gone}")
        if missing is not None:
            missing.extend(gone)
        names = [w for w in want if w in names]
    return names


def evaluate_model(net, sol, reqs: list[dict]) -> list[dict]:
    rows = []
    for req in reqs:
        q = QUANTITIES.get(req.get("quantity"), {})
        gone: list[str] = []
        try:
            names = targets(net, req, gone)
        except ValueError as exc:
            rows.append({"id": req.get("id"), "name": req.get("name"), "error": str(exc), "targets": []})
            continue
        warn = [f"{req.get('id')}: element «{g}» is not in the network (deleted or renamed); it was skipped. "
                f"Fix the target of the requirement in EMC requirements." for g in gone]
        if not names:
            rows.append({"id": req.get("id"), "name": req.get("name"), "targets": [], "warnings": warn,
                         "error": warn[0] if warn else f"{req.get('id')}: no element of this kind in the network"})
            continue
        per = []
        for n in names:
            x = np.abs(sol.element(n)[q["key"]])
            per.append({"target": n, "bands": evaluate_spectrum(sol.freqs, x, req)})
        ok = all(b["pass"] for t in per for b in t["bands"])
        worst = min((b["margin_dB"] for t in per for b in t["bands"] if b["margin_dB"] is not None), default=None)
        rows.append({"id": req.get("id"), "name": req.get("name"), "quantity": req.get("quantity"),
                     "unit": req.get("unit"), "targets": per, "pass": ok, "worst_margin_dB": worst, "warnings": warn})
    return rows
