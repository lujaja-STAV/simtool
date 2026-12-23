"""Network case of the project: the harmonics section plus the project vehicle.

REQ-HARM-007/009: every vehicle on the network has the architecture of the
project vehicle; in the harmonics section only its position and the power it
draws (+) or regenerates (−) are given::

    vehicles: [{name: V1, x_m: 2300, P_kW: 650}, ...]

Its input impedance between pantograph and return comes from the
architecture, solved on the **connections actually drawn** (REQ-HARM-024): line filters (series R–L, optional filter
capacitor), DC links and line-side power cables, in series, in parallel or in any arrangement; see
``vehicle.input_circuit``.

REQ-HARM-008: simple line fields override the conductor matrices::

    line:
      catenary: {R_ohm_per_km: 0.025, L_mH_per_km: 1.6, C_nF_per_km: 12}
      rails:    {R_ohm_per_km: 0.03,  L_mH_per_km: 1.6}       # optional, applied to every rail

The mutual inductances and leakages stay as defined in ``conductors``.

REQ-HARM-014: ``C_nF_per_km`` is the catenary capacitance **to earth** per km, as it is usually quoted. It is
distributed along the line (shunt admittance G' + jωC' of the line sections, never lumped at the ends) and shared
equally by the catenary conductors (``ocl*``); the path back to the rails closes through the rail-to-earth
admittance.
"""
from __future__ import annotations

import copy

import numpy as np

from ..vehicle.input_circuit import NodalImpedance, build
from ..vehicle.powertrain import Graph


def vehicle_input(project: dict, ideal_cables: bool = False) -> dict:
    """Input circuit of the project vehicle, derived from the connections of the architecture (REQ-HARM-024):
    the impedance object for the network, the equivalent R, L, C (``reducible`` says whether they are exact), the
    resonance, and the steps and warnings to show to the user. Power cables on the line side and on the DC
    connections are in series with the elements they join (REQ-VEH-033)."""
    g = Graph.from_architecture(project.get("architecture"))
    pt = g.of_type("pantograph")
    U = float(pt[0]["params"].get("U_line_V") or 750) if pt else 750.0
    circuit = build(project, ideal_cables)
    eq = circuit.reduce()
    return {"impedance": NodalImpedance(circuit), "circuit": circuit, "U_nom_V": U, "R_ohm": eq["R_ohm"],
            "L_mH": eq["L_mH"], "C_mF": eq["C_mF"], "cables": circuit.n_cables, "resonance_Hz": circuit.resonance_Hz(),
            "reducible": eq["reducible"], "steps": eq["steps"], "warnings": eq["warnings"]}


def _apply_line(case: dict):
    line = case.get("line") or {}
    cond = case.get("conductors")
    if not cond or not line:
        return
    names = list(cond["names"])
    L = [list(map(float, r)) for r in cond["L_mH_per_km"]]
    R = dict(cond.get("R_dc_ohm_per_km") or {})
    ocl = [n for n in names if n.startswith("ocl")]
    rails = [n for n in names if not n.startswith("ocl")]
    for group, key in ((ocl, "catenary"), (rails, "rails")):
        d = line.get(key) or {}
        for n in group:
            i = names.index(n)
            if d.get("R_ohm_per_km") not in (None, ""):
                R[n] = float(d["R_ohm_per_km"])
            if d.get("L_mH_per_km") not in (None, ""):
                L[i][i] = float(d["L_mH_per_km"])
    cond["R_dc_ohm_per_km"] = R
    cond["L_mH_per_km"] = L
    c_ocl = (line.get("catenary") or {}).get("C_nF_per_km")
    if c_ocl not in (None, "") and ocl:
        c = dict(cond.get("C_to_earth_nF_per_km") or {})
        for n in ocl:
            c[n] = float(c_ocl) / len(ocl)
        cond["C_to_earth_nF_per_km"] = c


def network_case(project: dict) -> dict:
    h = project.get("harmonics")
    if not h:
        raise ValueError("The project has no network (harmonics module)")
    case = copy.deepcopy(h)
    _apply_line(case)
    vehs = case.pop("vehicles", None) or []
    emission = None
    if any(v.get("emission") for v in vehs):
        emission = vehicle_emission(project)
    if vehs:
        vi = vehicle_input(project)
        names = [e.get("name") for e in case.get("elements") or []]
        for v in vehs:
            if v.get("name") in names:
                raise ValueError(f"Vehicle name {v.get('name')} is also used by another network element")
            case.setdefault("elements", []).append({
                "type": "vehicle", "name": v["name"], "x_m": v["x_m"], "P_W": float(v.get("P_kW") or 0) * 1e3,
                "input_impedance": vi["impedance"], "U_nom_V": vi["U_nom_V"]})
            if v.get("emission") and emission:
                case["elements"][-1]["harmonic_current"] = emission
    return case


def vehicle_emission(project: dict, f_max: float | None = None) -> list[dict]:
    """Norton current of the project vehicle for the network analysis (REQ-HARM-025): the line current with the
    pantograph short-circuited, from every motor converter through its own path, at the operating point of the Line
    Harmonics Report; with the vehicle input admittance in parallel it is the exact linear equivalent. Lines whose
    converters add their powers have no phase of their own: the phase of the strongest contribution is kept."""
    from . import hifi, linereport
    s = {**linereport.settings(project), "termination": "short"}
    if f_max:
        s["f_max_Hz"] = f_max
    if s["method"] == "manual":
        s["method"] = "hifi"
    r = hifi.compute_point(project, s)
    ph: dict[float, complex] = {}
    for c in r["converters"]:
        if c["contrib"] is None:
            continue
        for f, x in zip(c["contrib"]["f"], c["contrib"]["line"]):
            k = round(float(f), 3)
            if abs(x) > abs(ph.get(k, 0)):
                ph[k] = x
    out = []
    for f, a in zip(r["f"], r["line"]):
        if f <= 0 or a <= 0:
            continue
        ang = float(np.degrees(np.angle(ph.get(round(float(f), 3), 1.0))))
        out.append({"f_Hz": float(f), "I_A": float(a), "phase_deg": ang})
    return out
