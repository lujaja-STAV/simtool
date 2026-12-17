"""Battery model file (``format: simtool-battery-1``): reading, checking and writing (REQ-VEH-040, REQ-VEH-041).

One format for cells and packs (Appendix A.1 of ``docs/requirements/vehicle.md``). The file holds what belongs to the
product; what changes per project (number of packs, state, temperatures, cooling power…) is entered by the user.

    format: simtool-battery-1
    kind: cell | pack
    name: …
    cell:    {capacity_Ah, nominal_V, mass_kg, ocv, dcir_10s_mohm, ecm, thermal, limits, [r_soc], [name], [life_data]}
    pack:    {ns, np, [soc_min, soc_max, c_peak_30s, c_cont, R_conn_mohm, mass_kg, dimensions_mm]}   # pack only
    cooling: {G_W_per_K_cell, C_coolant_J_per_K_pack}                                              # pack only
    states:  {<name>: {soh_c, ecm, ocv, r_soc}}                                                    # optional

The file is checked completely before anything is used: :func:`parse` raises one ``ValueError`` that lists every
problem found. Values are never corrected, completed or replaced.
"""
from __future__ import annotations

import copy
import math

import yaml

from ..core import strictyaml

FORMAT = "simtool-battery-1"
BOL = "BOL"

#: pulse durations (s) and temperatures (°C) at which a state is compared with the new cell (REQ-VEH-041)
_PULSES_S = (0.1, 1.0, 10.0, 30.0, 100.0, 1000.0)
_TEMPS_C = (0.0, 25.0, 45.0)
_SOC_GRID = tuple(i / 20 for i in range(21))


_POS = (lambda x: x > 0, "greater than 0")
_NN = (lambda x: x >= 0, "0 or more")
_01 = (lambda x: 0 <= x <= 1, "between 0 and 1")
_PCT = (lambda x: 0 <= x <= 100, "between 0 and 100")
_ECM = {**{k: _POS for k in ("R0_mohm", "R1_mohm", "R2_mohm", "tau1_s", "tau2_s")},
        **{k: _NN for k in ("E0_K", "E1_K", "E2_K", "low_soc_charge_factor")}}
_ECM_MANDATORY = ("R0_mohm", "R1_mohm", "R2_mohm", "tau1_s", "tau2_s", "E0_K", "E1_K", "E2_K")
_CELL_NEED = ("capacity_Ah", "nominal_V", "mass_kg", "ocv", "dcir_10s_mohm", "ecm", "thermal", "limits")
_CELL_KEYS = {*_CELL_NEED, "name", "r_soc", "life_data"}
_PACK_NUM = {"soc_min": _01, "soc_max": _01, "c_peak_30s": _POS, "c_cont": _POS, "R_conn_mohm": _NN, "mass_kg": _POS}
_COOLING = ("G_W_per_K_cell", "C_coolant_J_per_K_pack")


def check(m) -> list[str]:
    """Every problem of a model, as texts (empty list: the model is correct). Appendix A.1."""
    E: list[str] = []

    def sec(d, path, allowed, needed=()):
        if not isinstance(d, dict):
            E.append(f"{path}: a section is expected, found «{d}»")
            return {}
        E.extend(f"{path}: unknown key «{k}»" for k in d if k not in allowed)
        E.extend(f"{path}.{k}: missing" for k in needed if k not in d)
        return d

    def num(v, path, rule=None, whole=False):
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            hint = ""
            if isinstance(v, bool):
                hint = " (yes/no values are not numbers)"
            elif isinstance(v, str):
                hint = " (use a decimal point)" if "," in v else " (write it as a plain number, e.g. 1000 or 1.0e+3)"
            E.append(f"{path} = «{v}»: a number is expected{hint}")
            return None
        if not math.isfinite(v):
            E.append(f"{path} = «{v}»: a finite number is expected")
            return None
        if whole and (not isinstance(v, int) or v < 1):
            E.append(f"{path} = «{v}»: a whole number of 1 or more is expected")
            return None
        if rule and not rule[0](v):
            E.append(f"{path} = «{v}»: it must be {rule[1]}")
            return None
        return v

    def series(v, path, rule=None, increasing=False):
        if not isinstance(v, list) or len(v) < 2:
            E.append(f"{path}: a list of two values or more is expected")
            return None
        x = [num(a, f"{path}[{i + 1}]", rule) for i, a in enumerate(v)]
        if None in x:
            return None
        if increasing and any(b <= a for a, b in zip(x, x[1:])):
            E.append(f"{path}: the values must increase")
        return x

    def same(d, path, keys):
        if len({len(d[k]) for k in keys if isinstance(d.get(k), list)}) > 1:
            E.append(f"{path}: the lists {', '.join(keys)} must have the same length")

    def pair(d, path, lo, hi):
        a, b = d.get(lo), d.get(hi)
        if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) \
                and not isinstance(b, bool) and a >= b:
            E.append(f"{path}: {lo} must be below {hi}")

    def ocv(v, path):
        if not isinstance(v, list) or len(v) < 2 or any(not isinstance(p, list) or len(p) != 2 for p in v):
            E.append(f"{path}: a list of two or more [SOC %, V] pairs is expected")
            return
        series([p[0] for p in v], path + " SOC", _PCT, True)
        series([p[1] for p in v], path + " V", _POS)

    def r_soc(v, path):
        k3 = ("soc", "dis", "ch")
        d = sec(v, path, k3, k3)
        for k in k3:
            if k in d:
                series(d[k], f"{path}.{k}", _01 if k == "soc" else _POS, k == "soc")
        same(d, path, k3)

    def ecm(v, path, full):
        for k, x in sec(v, path, _ECM, _ECM_MANDATORY if full else ()).items():
            if k in _ECM:
                num(x, f"{path}.{k}", _ECM[k])

    if not isinstance(m, dict):
        return ["the file is not a battery model (sections expected)"]
    if m.get("format") != FORMAT:
        f = str(m.get("format", ""))
        newer = f.startswith("simtool-battery-")
        return [f"format = «{f}»: {FORMAT} is expected" + ("; the file may be newer: update the application" if newer else "")]
    kind = m.get("kind")
    if kind not in ("cell", "pack"):
        return [f"kind = «{kind}»: cell or pack is expected"]
    pack = kind == "pack"
    for k in (("pack", "cooling") if not pack else ()):
        if k in m:
            E.append(f"{k}: not allowed in a cell file (it is entered in the application)")
    sec({k: v for k, v in m.items() if not (not pack and k in ("pack", "cooling"))}, "file",
        {"format", "kind", "name", "supplier", "cell", "states"} | ({"pack", "cooling"} if pack else set()),
        ("name", "cell") + (("pack",) if pack else ()))
    if "name" in m and (not isinstance(m["name"], str) or not m["name"].strip()):
        E.append(f"name = «{m['name']}»: a text that is not empty is expected")
    if "supplier" in m and (not isinstance(m["supplier"], str) or not m["supplier"].strip()):     # REQ-VEH-102
        E.append(f"supplier = «{m['supplier']}»: a text that is not empty is expected (or leave the key out)")
    c = sec(m.get("cell", {}), "cell", _CELL_KEYS, _CELL_NEED if "cell" in m else ())
    for k in ("capacity_Ah", "nominal_V", "mass_kg"):
        if k in c:
            num(c[k], f"cell.{k}", _POS)
    if "name" in c and not isinstance(c["name"], str):
        E.append(f"cell.name = «{c['name']}»: a text is expected")
    if "ocv" in c:
        ocv(c["ocv"], "cell.ocv")
    if "dcir_10s_mohm" in c:
        k3 = ("soc", "T0", "T25")
        d = sec(c["dcir_10s_mohm"], "cell.dcir_10s_mohm", k3, k3)
        for k in k3:
            if k in d:
                series(d[k], f"cell.dcir_10s_mohm.{k}", _POS if k != "soc" else _PCT, k == "soc")
        same(d, "cell.dcir_10s_mohm", k3)
    if "ecm" in c:
        ecm(c["ecm"], "cell.ecm", True)
    if "thermal" in c:
        t = {"C_J_per_K": _POS, "G_W_per_K": _NN}
        for k, v in sec(c["thermal"], "cell.thermal", t, t).items():
            if k in t:
                num(v, f"cell.thermal.{k}", t[k])
    if "limits" in c:
        r = {"soc_min": _01, "soc_max": _01, "U_min_V": _POS, "U_max_V": _POS, "P_validated_W": _POS}
        d = sec(c["limits"], "cell.limits", {*r, "I_max_A", "T_validated_C"}, (*r, "T_validated_C"))
        for k in r:
            if k in d:
                num(d[k], f"cell.limits.{k}", r[k])
        if d.get("I_max_A") is not None:
            num(d["I_max_A"], "cell.limits.I_max_A", _POS)
        if "T_validated_C" in d:
            v = series(d["T_validated_C"], "cell.limits.T_validated_C", None, True)
            if v and len(v) != 2:
                E.append("cell.limits.T_validated_C: [minimum, maximum] is expected")
        pair(d, "cell.limits", "soc_min", "soc_max")
        pair(d, "cell.limits", "U_min_V", "U_max_V")
    if "r_soc" in c:
        r_soc(c["r_soc"], "cell.r_soc")
    if pack and "pack" in m:
        d = sec(m["pack"], "pack", {"ns", "np", "dimensions_mm", *_PACK_NUM}, ("ns", "np"))
        for k in ("ns", "np"):
            if k in d:
                num(d[k], f"pack.{k}", None, True)
        for k, rule in _PACK_NUM.items():
            if k in d:
                num(d[k], f"pack.{k}", rule)
        if "dimensions_mm" in d:
            v = d["dimensions_mm"]
            if not isinstance(v, list) or len(v) != 3:
                E.append("pack.dimensions_mm: three values [length, width, height] are expected")
            else:
                for i, a in enumerate(v):
                    num(a, f"pack.dimensions_mm[{i + 1}]", _POS)
        lim = c.get("limits") if isinstance(c.get("limits"), dict) else {}
        pair({k: d.get(k, lim.get(k)) for k in ("soc_min", "soc_max")}, "pack", "soc_min", "soc_max")
    if pack and "cooling" in m:
        for k, v in sec(m["cooling"], "cooling", _COOLING).items():
            if k in _COOLING:
                num(v, f"cooling.{k}", _POS)
    if "states" in m:
        states = m["states"]
        if not isinstance(states, dict):
            E.append(f"states: a section is expected, found «{states}»")
        else:
            for n, st in states.items():
                p = f"states.{n}"
                if not isinstance(n, str) or not n.strip() or n == BOL:
                    E.append(f"{p}: the name of a state is a text, not empty and other than {BOL}")
                st = sec(st, p, ("soh_c", "ecm", "ocv", "r_soc"))
                if "soh_c" in st:
                    num(st["soh_c"], p + ".soh_c", (lambda x: 0 < x <= 1, "above 0, up to 1"))
                if "ocv" in st:
                    ocv(st["ocv"], p + ".ocv")
                if "ecm" in st:
                    ecm(st["ecm"], p + ".ecm", False)
                if "r_soc" in st:
                    r_soc(st["r_soc"], p + ".r_soc")
    if not E:                                                         # needs a model that is correct in every number
        E.extend(_state_problems(m))
    return E


def _resistance(cell: dict, state: dict | None, soc: float, T: float, charge: bool, seconds: float) -> float:
    """Cell resistance (ohm) for a pulse of ``seconds`` at SOC and T (Appendix A.2), of the new cell or of a state."""
    import numpy as np
    e = {**cell["ecm"], **((state or {}).get("ecm") or {})}
    d = cell["dcir_10s_mohm"]
    h0 = np.interp(soc * 100, d["soc"], d["T0"]) / np.interp(50, d["soc"], d["T0"])
    h25 = np.interp(soc * 100, d["soc"], d["T25"]) / np.interp(50, d["soc"], d["T25"])
    w = min(max(T / 25.0, 0.0), 1.0)
    h = float((1 - w) * h0 + w * h25)
    if charge and h > 1:
        h = 1 + (h - 1) * e.get("low_soc_charge_factor", 1.0)
    rs = (state or {}).get("r_soc") or cell.get("r_soc")
    f = float(np.interp(soc, rs["soc"], rs["ch" if charge else "dis"])) if rs else 1.0
    x = 1 / (T + 273.15) - 1 / 298.15
    r = [e[f"R{k}_mohm"] / 1e3 * h * math.exp(e[f"E{k}_K"] * x) * f for k in range(3)]
    return r[0] + r[1] * (1 - math.exp(-seconds / e["tau1_s"])) + r[2] * (1 - math.exp(-seconds / e["tau2_s"]))


def _state_problems(m: dict) -> list[str]:
    """A state with less resistance than the new cell for any pulse, SOC, temperature or direction is rejected."""
    out = []
    cell = m["cell"]
    for name, st in (m.get("states") or {}).items():
        if not any(k in st for k in ("ecm", "r_soc")):
            continue
        worst = None
        for charge in (False, True):
            for T in _TEMPS_C:
                for s in _SOC_GRID:
                    for sec in _PULSES_S:
                        r0, r1 = _resistance(cell, None, s, T, charge, sec), _resistance(cell, st, s, T, charge, sec)
                        if r1 < r0 * (1 - 1e-9) and (worst is None or r1 / r0 < worst[0]):
                            worst = (r1 / r0, "charge" if charge else "discharge", s, T, sec)
        if worst:
            out.append(f"states.{name}: less resistance than the new cell ({BOL}) in {worst[1]} at SOC {worst[2]:.0%}, "
                       f"{worst[3]:g} °C, {worst[4]:g} s pulse (ratio {worst[0]:.3f}); an ageing state cannot be better "
                       "than the new cell")
    return out


def parse(data: bytes | str, filename: str = "model.yaml") -> dict:
    """The model of a file, checked completely; one ``ValueError`` listing every problem found."""
    m = strictyaml.load(data, filename)
    from ..core.filetypes import refuse_other
    refuse_other(m, "battery", filename)               # REQ-GEN-044: a motor or strategy file says so
    problems = check(m)
    if problems:
        raise ValueError(f"«{filename}» cannot be loaded:\n- " + "\n- ".join(problems))
    return m


def to_yaml(model: dict) -> str:
    return yaml.safe_dump(copy.deepcopy(model), sort_keys=False, allow_unicode=True)
