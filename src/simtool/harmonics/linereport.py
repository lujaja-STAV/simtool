"""Line Harmonics Report (REQ-HARM-003, HARM-012, HARM-014…021).

Harmonics that the project vehicle itself injects into the line, without a network model:

* **Source.** Each propulsion inverter (two-level, three-phase, asynchronous carrier-based SVPWM) is a current source
  on the DC bus. Its DC-side current is ``i_dc = Σ_k S_k · i_k``: the switching function of each leg times the motor
  phase current (sinusoidal, ripple neglected). The switching function is expanded in a double Fourier series

      S(x, y) = Σ_m Σ_n C_mn · e^{j(m·x + n·y)},   x = ω_c·t (carrier),  y = ω_0·t (fundamental)

  whose coefficients C_mn are analytic in the carrier phase and computed by FFT in the fundamental phase
  (natural sampling, see ``switching_coefficients``). Summing the three legs, only the components with p = n ± 1 multiple of
  3 survive:

      D_mp = 3·Î/2 · (C_{m,p−1}·e^{−jφ} + C_{m,p+1}·e^{+jφ}),   f = m·f_c + p·f_0

  which gives the DC current I_dc = ¾·M·Î·cos φ and its carrier and sideband harmonics.
* **Several inverters** on the same DC link have non-synchronised carriers: their harmonics add with random phase
  (RMS sum, √N); a coherent worst case (N) can be chosen (REQ-HARM-017).
* **Propagation** through the input circuit of the vehicle (line filter R, L and DC-link C from the architecture):

      I_line(f) = H(f) · I_conv(f),   H = Z_C / (Z_C + Z_RL + Z_term)

  with the pantograph short-circuited (ideal network) or terminated on a reference line impedance R + jωL.
"""
from __future__ import annotations

import math
from functools import lru_cache

import numpy as np

from .emc import UNITS, evaluate_spectrum
from .project_net import vehicle_input

# ----------------------------------------------------------------------------- switching function
@lru_cache(maxsize=32)
def switching_coefficients(M: float, m_max: int, svpwm: bool = True, Ny: int = 4096) -> np.ndarray:
    """Double Fourier coefficients of the switching function of one leg: ``C[m + m_max, n % Ny]`` multiplies
    e^{j(m·x + n·y)}.

    With a symmetric triangular carrier (1 at x = 0, 0 at x = π) and natural sampling, the leg is on while the
    carrier is below the duty cycle d(y), i.e. for |x − π| < π·d(y). The integral over the carrier phase is analytic,

        c_0(y) = d(y),   c_m(y) = (−1)^m · sin(m·π·d(y)) / (m·π),

    and the integral over the fundamental phase is a 1-D FFT of a continuous function (no Gibbs error).
    SVPWM adds the common-mode term v0 = −(max + min)/2 of the three references (min-max injection)."""
    y = np.arange(Ny) * 2 * np.pi / Ny
    ref = [M * np.cos(y - k * 2 * np.pi / 3) for k in range(3)]
    v0 = -(np.maximum.reduce(ref) + np.minimum.reduce(ref)) / 2 if svpwm else 0.0
    d = np.clip(0.5 * (1 + ref[0] + v0), 0.0, 1.0)                  # duty cycle of leg a, 0…1
    m = np.arange(-m_max, m_max + 1)[:, None]
    with np.errstate(invalid="ignore", divide="ignore"):
        c = np.where(m == 0, d[None, :], (-1.0) ** m * np.sin(m * np.pi * d[None, :]) / (m * np.pi))
    return np.fft.fft(c, axis=1) / Ny


def dc_current_lines(M: float, I_peak: float, phi: float, f_c: float, f0: float, f_max: float,
                     svpwm: bool = True) -> tuple[np.ndarray, np.ndarray]:
    """Harmonics of the DC-side current of one inverter: frequencies (Hz) and RMS values (A); the first line is DC."""
    m_max = int(f_max // f_c) + 1
    C = switching_coefficients(round(float(M), 5), m_max, svpwm)
    Ny = C.shape[1]
    p_max = 3 * (min(Ny // 2 - 4, 6 * m_max + 60) // 3)
    g = lambda m, n: C[m + m_max, n % Ny]  # noqa: E731
    k = 1.5 * I_peak
    lines: dict[float, complex] = {}
    for m in range(-m_max, m_max + 1):
        for p in range(-p_max, p_max + 1, 3):
            f = m * f_c + p * f0
            if f <= 0 or f > f_max:
                continue
            D = k * (g(m, p - 1) * np.exp(-1j * phi) + g(m, p + 1) * np.exp(1j * phi))
            if abs(D) < 1e-10 * I_peak:
                continue
            key = round(f, 6)
            lines[key] = lines.get(key, 0) + D                       # same converter: coherent
    dc = float(np.real(k * (g(0, -1) * np.exp(-1j * phi) + g(0, 1) * np.exp(1j * phi))))
    fs = np.array([0.0] + sorted(lines))
    rms = np.array([abs(dc)] + [2 * abs(lines[f]) / math.sqrt(2) for f in sorted(lines)])
    return fs, rms


# ----------------------------------------------------------------------------- vehicle and operating point
DEFAULTS = {"input": "power", "P_kW": None, "T_Nm": None, "n_rpm": None, "efficiency": None, "cos_phi": 0.85,
            "U_line_V": None, "U_motor_V": None, "M": None, "f0_Hz": 50.0, "f_sw_Hz": None, "n_converters": None,
            "sum": "rms", "termination": "short", "R_term_ohm": 0.05, "L_term_mH": 0.5, "f_max_Hz": 10000.0,
            "requirement": "", "overlay": "max",
            # high-fidelity model (REQ-HARM-025…036)
            "method": "hifi", "op_input": "vehicle", "speed_kmh": 30.0, "effort_pct": 100.0, "out_of_service": [],
            "interaction": False, "converter_admittance": True, "representation": "current", "bin_Hz": 10.0,
            "cables": "ideal",
            # every operating point of the envelope (REQ-HARM-043)
            "scope": "envelope", "sweep_speeds": 32, "sweep_efforts": "100, 50, -100, -50", "C_tol_pct": -10.0, "L_tol_pct": 0.0}
METHODS = {"hifi": "High fidelity: time-domain synthesis of every converter",
           "fast": "Fast: analytic lines with sinusoidal motor currents",
           "manual": "Manual operating point (one converter type, power, M, cos φ typed)"}
NUMERIC = ("P_kW", "cos_phi", "U_line_V", "f0_Hz", "f_sw_Hz", "R_term_ohm", "L_term_mH", "f_max_Hz", "efficiency",
           "speed_kmh", "effort_pct", "bin_Hz", "sweep_speeds", "C_tol_pct", "L_tol_pct")


def defaults(project: dict) -> dict:
    """Values taken from the architecture: line voltage, propulsion inverters, switching frequency, motors."""
    from ..vehicle.powertrain import Graph
    g = Graph.from_architecture(project.get("architecture"))
    invs = g.of_type("traction_inverter")
    pt = g.of_type("pantograph")
    U = float(pt[0]["params"].get("U_line_V") or 750) if pt else 750.0
    from .emcfile import effective
    fsw = float(effective(invs[0]["params"]).get("f_sw_Hz") or 1000) if invs else 1000.0
    P = sum(float(n["params"].get("P_kW") or 0) for n in invs) or 400.0
    eta = float(invs[0]["params"].get("efficiency") or 0.97) if invs else 0.97
    return {**DEFAULTS, "U_line_V": U, "P_kW": P, "f_sw_Hz": fsw, "n_converters": max(len(invs), 1),
            "efficiency": eta, "n_motors": len(g.of_type("traction_motor")),
            "inverters": [n.get("name") or n.get("id") for n in invs]}


def settings(project: dict) -> dict:
    """Defaults from the architecture, overridden by what the user stored in ``emc.line_report``."""
    user = ((project.get("emc") or {}).get("line_report") or {})
    s = {**defaults(project), **{k: v for k, v in user.items() if v not in (None, "")}}
    for k in NUMERIC:
        try:
            s[k] = float(s[k])
        except (TypeError, ValueError):
            raise ValueError(f"{k} = {s[k]!r} is not a number") from None
    s["n_converters"] = max(int(float(s["n_converters"])), 1)
    s["sweep_speeds"] = int(s["sweep_speeds"])
    if s["scope"] not in ("point", "envelope") or s["method"] == "manual":
        s["scope"] = "point"
    if s["method"] not in METHODS:
        s["method"] = "hifi"
    if s["method"] != "manual":                     # REQ-HARM-027: the √N / N factor is replaced by the carrier rules
        s["sum"] = {"rms": "independent", "coherent": "worst"}.get(s["sum"], s["sum"])
        if s["sum"] not in SUM_HIFI:
            s["sum"] = "independent"
    for k in ("interaction", "converter_admittance"):
        s[k] = s[k] not in (False, "false", "no", 0, "0")
    if s["f_sw_Hz"] <= 0 or s["f0_Hz"] <= 0 or s["U_line_V"] <= 0:
        raise ValueError("Line voltage, switching frequency and fundamental frequency must be positive")
    return s


def dc_power(s: dict) -> float:
    """DC-side power of all propulsion inverters (W): given directly or from torque and speed of the motors."""
    if s.get("input") == "torque":
        n = int(s.get("n_motors") or 0) or s["n_converters"]
        T, rpm = float(s.get("T_Nm") or 0), float(s.get("n_rpm") or 0)
        if T <= 0 or rpm <= 0:
            raise ValueError("Give the motor torque and speed (or choose power as input)")
        return n * T * rpm * 2 * math.pi / 60 / max(s["efficiency"], 0.1)
    if s["P_kW"] <= 0:
        raise ValueError("The power must be positive")
    return s["P_kW"] * 1e3


def operating_point(s: dict) -> dict:
    """Modulation index and motor current of one inverter (REQ-HARM-015).

    M is the peak phase voltage referred to Vdc/2 (M = 2√2·U_motor / (√3·Vdc); linear SVPWM up to 2/√3); the
    peak phase current follows from P = 3/2 · (M·Vdc/2) · Î · cos φ."""
    Vdc = s["U_line_V"]
    if s.get("M") not in (None, ""):
        M = float(s["M"])
    elif s.get("U_motor_V") not in (None, ""):
        M = 2 * math.sqrt(2) * float(s["U_motor_V"]) / (math.sqrt(3) * Vdc)
    else:
        M = 1.0
    if not 0 < M <= 2 / math.sqrt(3) + 1e-9:
        raise ValueError(f"Modulation index {M:.3f} out of the linear range of SVPWM (0 … {2 / math.sqrt(3):.3f}): "
                         f"check the motor voltage")
    cos_phi = min(max(s["cos_phi"], 0.05), 1.0)
    P_total = dc_power(s)
    P_inv = P_total / s["n_converters"]
    I_peak = 4 * P_inv / (3 * M * Vdc * cos_phi)
    return {"M": M, "U_motor_V": M * math.sqrt(3) * Vdc / (2 * math.sqrt(2)), "I_phase_rms_A": I_peak / math.sqrt(2),
            "I_peak_A": I_peak, "phi": math.acos(cos_phi), "cos_phi": cos_phi, "P_total_kW": P_total / 1e3,
            "P_inv_kW": P_inv / 1e3, "I_dc_inv_A": P_inv / Vdc, "I_dc_A": P_total / Vdc,
            "ratio": s["f_sw_Hz"] / s["f0_Hz"]}


def transfer(project: dict, s: dict, f: np.ndarray, vi: dict | None = None) -> np.ndarray:
    """H(f) of the input circuit, solved on the connections of the architecture (REQ-HARM-024): the converters inject
    at their node of the DC bus and the pantograph is closed on the chosen termination."""
    vi = vi or vehicle_input(project, s.get("cables", "ideal") != "modelled")
    if s["termination"] == "rl":
        return vi["circuit"].transfer(f, s["R_term_ohm"], s["L_term_mH"] * 1e-3)
    return vi["circuit"].transfer(f)


def compute(project: dict, reqs: list[dict] | None = None, meas: dict | None = None) -> dict:
    s = settings(project)
    if s["method"] == "manual":
        return _compute_manual(project, s, reqs, meas)
    if s["scope"] == "point":
        return compute_hifi(project, s, reqs, meas)
    from . import hifi                                          # REQ-HARM-043: the envelope, then its critical point in detail
    sel = [r for r in (reqs or []) if r.get("quantity") == "line_current" and (not s["requirement"] or r.get("id") == s["requirement"])]
    sw = hifi.sweep(project, s, sel)
    p = sw["points"][sw["critical"]]
    corner = sw["critical_band"]["corner"] if sw["critical_band"] else p["corner"]
    res = compute_hifi(project, {**s, "op_input": "vehicle", "speed_kmh": p["speed_kmh"], "effort_pct": p["effort_pct"],
                                 "rising": p["rising"]}, reqs, meas, sw["setups"][corner])
    return {**res, "sweep": sw, "corner": sw["corners"][corner]}


def compute_hifi(project: dict, s: dict, reqs: list[dict] | None, meas: dict | None, st=None) -> dict:
    """Every motor converter on its own, through its own path (REQ-HARM-025…036)."""
    from . import hifi
    hr = hifi.compute_point(project, s, st)
    st = hr["setup"]
    vi = st.vehicle_input
    f, line = hr["f"], hr["line"]
    f_res = st.circuit.resonance_Hz()                            # with the tolerance of the circuit solved
    fh = np.logspace(0, math.log10(max(s["f_max_Hz"], 10)), 600)
    R_t = s["R_term_ohm"] if s["termination"] == "rl" else 0.0
    L_t = s["L_term_mH"] * 1e-3 if s["termination"] == "rl" else 0.0
    from . import converter as cv
    extra = {}
    if s["converter_admittance"] and not (s["interaction"] and s["method"] == "hifi"):
        for k, c in enumerate(hr["converters"]):
            if c["source"] is not None:
                nd = st.circuit.converters[k]["node"]
                extra[nd] = extra.get(nd, 0) + cv.input_admittance(st.specs[k], fh, c["source"]["P_dc_W"],
                                                                              c["U_dc_V"], c["op"])
    Hh = st.circuit.injection(fh, R_t, L_t, extra=extra)["H"]
    sel = [r for r in (reqs or []) if r.get("quantity") == "line_current"
           and (not s.get("requirement") or r.get("id") == s["requirement"])]
    evals = []
    for r in sel:
        evals.append({"id": r.get("id"), "name": r.get("name"), "unit": r.get("unit"),
                      "bands": evaluate_spectrum(f[1:], line[1:], r)})
        evals[-1]["pass"] = all(b["pass"] for b in evals[-1]["bands"])
    val = None
    if meas:
        val = hifi.validation(hr, np.asarray(meas["f"], float), np.asarray(meas["v"], float), f_res)
    c0 = next((c for c in hr["converters"] if c["op"] is not None), None)
    return {"settings": s, "hifi": hr, "vehicle": vi, "f": f, "line": line, "f_res": f_res, "fh": fh,
            "Hh": Hh, "requirements": sel, "evaluation": evals, "measurement": meas, "validation": val,
            "op": _op_summary(hr, c0), "sum_factor": None}


def _op_summary(hr: dict, c0: dict | None) -> dict:
    if c0 is None:
        return {"M": None}
    op, sr = c0["op"], c0["source"]
    return {"M": sr["M"], "f1_Hz": op["f1_Hz"], "cos_phi": op["cos_phi"], "I_phase_rms_A": sr["I_phase_rms_A"],
            "P_total_kW": sum(c["source"]["P_dc_W"] for c in hr["converters"] if c["source"]) / 1e3,
            "I_dc_A": sum(c["source"]["I_dc_A"] for c in hr["converters"] if c["source"])}


def _compute_manual(project: dict, s: dict, reqs: list[dict] | None, meas: dict | None) -> dict:
    op = operating_point(s)
    f, one = dc_current_lines(op["M"], op["I_peak_A"], op["phi"], s["f_sw_Hz"], s["f0_Hz"], s["f_max_Hz"])
    n = s["n_converters"]
    k_ac = n if s["sum"] == "coherent" else math.sqrt(n)
    src = one * k_ac
    src[0] = one[0] * n                                              # DC adds arithmetically
    vi = vehicle_input(project, s["cables"] != "modelled")
    H = transfer(project, s, f, vi)
    line = np.abs(H) * src
    f_res = vi["resonance_Hz"]
    fh = np.logspace(0, math.log10(max(s["f_max_Hz"], 10)), 600)
    Hh = transfer(project, s, fh, vi)
    sel = [r for r in (reqs or []) if r.get("quantity") == "line_current"
           and (not s.get("requirement") or r.get("id") == s["requirement"])]
    evals = []
    for r in sel:
        evals.append({"id": r.get("id"), "name": r.get("name"), "unit": r.get("unit"),
                      "bands": evaluate_spectrum(f[1:], line[1:], r)})
        evals[-1]["pass"] = all(b["pass"] for b in evals[-1]["bands"])
    return {"settings": s, "op": op, "vehicle": vi, "f": f, "source": src, "H": H, "line": line, "f_res": f_res,
            "fh": fh, "Hh": Hh, "requirements": sel, "evaluation": evals, "measurement": meas,
            "sum_factor": k_ac}


def in_unit(values_A, unit: str) -> np.ndarray:
    """RMS values in A → the unit of a requirement (A, mA or dBµA)."""
    a = np.asarray(values_A, float)
    if unit == "dBuA":
        return 20 * np.log10(np.maximum(a, 1e-12) / 1e-6)
    return a * UNITS.get(unit, ("", 1.0))[1]


__all__ = ["compute", "settings", "defaults", "dc_current_lines", "switching_coefficients", "in_unit"]


# ----------------------------------------------------------------------------- figures, tables and reports
SUM_LABEL = {"rms": "RMS sum (√N), carriers not synchronised", "coherent": "Coherent sum (N), worst case"}
TERM_LABEL = {"short": "Pantograph short-circuited (ideal network)", "rl": "Reference line impedance R + jωL"}


def display_req(res: dict) -> dict | None:
    """The requirement drawn on the line-current plot (the selected one, or the first of the project)."""
    return res["requirements"][0] if res["requirements"] else None


def figures(res: dict) -> list[tuple[str, str, object]]:
    """(id, title, matplotlib figure) of the report, in order."""
    if "hifi" in res:
        return figures_hifi(res)
    from . import plotting
    s, f = res["settings"], res["f"]
    req = display_req(res)
    unit = req["unit"] if req else "A"
    label_u = "dBµA" if unit == "dBuA" else unit
    n = s["n_converters"]
    out = [("source", "DC-side current of the propulsion inverters",
            plotting.plot_line_spectrum(f, res["source"], f"DC-side current of {n} inverter{'s' if n > 1 else ''} "
                                        f"(SVPWM, f_sw {s['f_sw_Hz']:.0f} Hz, f0 {s['f0_Hz']:g} Hz)",
                                        "Current RMS (A)", label="Converter current", f_max=s["f_max_Hz"])),
           ("transfer", "Transfer function of the input circuit",
            plotting.plot_transfer(res["fh"], res["Hh"], res["f_res"]))]
    meas = None
    if res.get("measurement"):
        m = res["measurement"]
        meas = {"f": m["f"], "v": in_unit(m["v"], unit), "label": m.get("label", "Measurement")}
    vals = in_unit(res["line"], unit)
    out.append(("line", "Line current at the pantograph",
                plotting.plot_line_spectrum(f, vals, "Line current at the pantograph" + (
                    f" against {req.get('id')}" if req else ""), f"Line current RMS ({label_u})", req, meas,
                    label="Model", f_max=s["f_max_Hz"], db=unit == "dBuA")))
    return out


def op_rows(res: dict) -> list[list]:
    if "hifi" in res:
        return op_rows_hifi(res)
    s, op, vi = res["settings"], res["op"], res["vehicle"]
    r = [["Line voltage", s["U_line_V"], "V"],
         ["Input", "Power" if s.get("input") != "torque" else "Torque and speed", ""]]
    if s.get("input") == "torque":
        r += [["Motor torque", s.get("T_Nm"), "N·m"], ["Motor speed", s.get("n_rpm"), "rpm"],
              ["Motors", s.get("n_motors"), ""], ["Efficiency", s["efficiency"], ""]]
    r += [["DC power, all inverters", op["P_total_kW"], "kW"],
          ["Propulsion inverters", s["n_converters"], ""],
          ["Power per inverter", op["P_inv_kW"], "kW"],
          ["Modulation", "Asynchronous SVPWM, natural sampling", ""],
          ["Switching frequency", s["f_sw_Hz"], "Hz"],
          ["Fundamental frequency", s["f0_Hz"], "Hz"],
          ["Pulse ratio f_sw / f0", op["ratio"], ""],
          ["Modulation index M", op["M"], ""],
          ["Motor line voltage", op["U_motor_V"], "V RMS"],
          ["Motor power factor", op["cos_phi"], ""],
          ["Motor phase current", op["I_phase_rms_A"], "A RMS"],
          ["DC current, all inverters", op["I_dc_A"], "A"],
          ["Sum of inverters", SUM_LABEL.get(s["sum"], s["sum"]), ""],
          ["Equivalent series R (pantograph to DC bus)", vi["R_ohm"] * 1e3, "mΩ"],
          ["Equivalent series L (pantograph to DC bus)", vi["L_mH"], "mH"],
          ["Input capacitance C", vi["C_mF"], "mF"],
          ["Equivalent values", "exact (series and parallel reduction of the drawn connections)" if vi["reducible"]
           else "indicative (multi-stage circuit, solved as drawn)", ""],
          ["Resonance of the input circuit", res["f_res"], "Hz"],
          ["Termination", TERM_LABEL.get(s["termination"], s["termination"]), ""]]
    if s["termination"] == "rl":
        r += [["Line R", s["R_term_ohm"], "Ω"], ["Line L", s["L_term_mH"], "mH"]]
    return [[a, round(b, 4) if isinstance(b, float) else b, c] for a, b, c in r]


def line_rows(res: dict, n: int = 30) -> list[list]:
    """Strongest lines of the line current (DC excluded)."""
    if "hifi" in res:
        return line_rows_hifi(res, n)
    f, src, H, line = res["f"], res["source"], res["H"], res["line"]
    s = res["settings"]
    idx = np.argsort(line[1:])[::-1][:n] + 1
    rows = []
    for k in sorted(idx, key=lambda i: f[i]):
        rows.append([round(float(f[k]), 2), round(float(f[k]) / s["f0_Hz"], 2), _sig(src[k]),
                     _sig(abs(H[k])), _sig(line[k]),
                     round(float(20 * np.log10(max(line[k], 1e-12) / 1e-6)), 1)])
    return rows


def _sig(v, n: int = 4):
    return None if v is None else float(f"{float(v):.{n}g}")


def eval_rows(res: dict) -> list[list]:
    meas = {e["id"]: e for e in (res.get("measurement") or {}).get("evaluation") or []}
    rows = []
    for e in res["evaluation"]:
        me = meas.get(e["id"])
        for i, b in enumerate(e["bands"]):
            mb = me["bands"][i] if me and i < len(me.get("bands") or []) else None
            rows.append([e["id"], e.get("name") or "", b["f_c_Hz"], b["bw_Hz"],
                         "Butterworth" if b["filter"] == "butterworth" else "Rectangular", b["limit"],
                         _sig(b["value"]), b["unit"], None if b["margin_dB"] is None else round(b["margin_dB"], 2),
                         "Pass" if b["pass"] else "Fail",
                         _sig(mb["value"]) if mb else None, ("Pass" if mb["pass"] else "Fail") if mb else None])
    return rows


EVAL_HEAD = ["Req.", "Name", "f c (Hz)", "BW (Hz)", "Filter", "Limit", "Model", "Unit", "Margin (dB)",
             "Result", "Meas.", "Meas. result"]
LINE_HEAD = ["f (Hz)", "Order f/f0", "Converter (A)", "|H|", "Line (A)", "Line (dBµA)"]


def pdf(project: dict, res: dict, theme: dict | None = None) -> bytes:
    if "hifi" in res:
        return pdf_hifi(project, res, theme)
    from ..core.pdfreport import PdfReport
    rep = PdfReport("Line Harmonics Report", project, theme,
                    description="Harmonic currents that the vehicle injects into the line, from the propulsion "
                                "inverters through the input circuit of the vehicle.")
    rep.section("Method and operating point")
    rep.text(["Each propulsion inverter is modelled as a current source on the DC link. Its DC-side current is the "
              "sum of the switching functions of the three legs times the motor phase currents. The switching "
              "function of asynchronous, naturally sampled SVPWM is expanded in a double Fourier series; the DC "
              "current has the lines m·f_sw + p·f0 with p a multiple of 3.",
              "Several inverters on the same line add as an RMS sum (√N, carriers not synchronised) or coherently "
              "(N, worst case). The line current is I_line(f) = H(f)·I_conv(f) with H = Z_C / (Z_C + Z_RL + Z_term), "
              "from the line filter and the DC-link capacitance of the architecture."])
    rep.table(["Parameter", "Value", "Unit"], op_rows(res), "Operating point and vehicle input circuit")
    figs = figures(res)
    rep.section("Spectra")
    rep.figure(figs[0][2], figs[0][1])
    rep.figure(figs[1][2], figs[1][1])
    rep.figure(figs[2][2], figs[2][1] + (" with the measurement overlaid" if res.get("measurement") else ""))
    rep.section("Evaluation against the requirements")
    if res["evaluation"]:
        rep.table(EVAL_HEAD, eval_rows(res), "Band values against the limits of the line-current requirements",
                  status_col=[9, 11])
    else:
        rep.text(["No line-current requirement is defined in the project (EMC → Requirements)."])
    if res.get("measurement"):
        rep.text([f"Measurement overlaid: {res['measurement'].get('source') or res['measurement'].get('label', '')}."])
    rep.table(LINE_HEAD, line_rows(res, 20), "Strongest lines of the line current")
    return rep.build()


def excel(project: dict, res: dict, theme: dict | None = None) -> bytes:
    if "hifi" in res:
        return excel_hifi(project, res, theme)
    from ..core import xlsx
    book = xlsx.Book("Line Harmonics Report", project, theme)
    if res["evaluation"]:
        book.table("Evaluation", ["Requirement"] + EVAL_HEAD[1:-2] + ["Measured", "Measured result"], eval_rows(res), kind="summary", status_col=10, widths={2: 34},
                   description="Band values of the line current against the limits of each requirement.")
    book.table("Operating point", ["Parameter", "Value", "Unit"], op_rows(res), kind="input", widths={1: 32, 2: 44},
               description="Operating point of the propulsion inverters and input circuit of the vehicle.")
    f = res["f"]
    book.table("Spectrum", ["f (Hz)", "Order f/f0", "Converter (A)", "|H|", "Phase H (°)", "Line (A)", "Line (dBµA)"],
               [[round(float(f[k]), 3), round(float(f[k]) / res["settings"]["f0_Hz"], 3), float(res["source"][k]),
                 float(abs(res["H"][k])), round(float(np.degrees(np.angle(res["H"][k]))), 2), float(res["line"][k]),
                 round(float(20 * np.log10(max(res["line"][k], 1e-12) / 1e-6)), 2)] for k in range(len(f))],
               description="Every line of the converter current and of the line current (RMS values; first row DC).")
    book.table("Transfer function", ["f (Hz)", "|H|", "Phase (°)"],
               [[round(float(x), 3), float(abs(h)), round(float(np.degrees(np.angle(h))), 2)]
                for x, h in zip(res["fh"], res["Hh"])],
               description="H(f) = I_line / I_converter of the input circuit.")
    if res.get("measurement"):
        m = res["measurement"]
        book.table("Measurement", ["f (Hz)", "Measured RMS (A)"],
                   [[round(float(a), 3), float(b)] for a, b in zip(m["f"], m["v"]) if a <= res["settings"]["f_max_Hz"]],
                   description=f"Spectrum of the measurement overlaid: {m.get('source') or m.get('label', '')}.")
    return book.to_bytes()


# ============================================================================= high-fidelity results (HARM-025…036)
SUM_HIFI = {"independent": "Independent carriers add their powers; a carrier group adds as phasors (interleaving)",
            "ki95": "Summation factor k_i at 95 % confidence for independent units",
            "ki995": "Summation factor k_i at 99.5 % confidence for independent units",
            "worst": "Worst case: magnitudes add"}


def _conv_live(res: dict) -> list[dict]:
    return [c for c in res["hifi"]["converters"] if c["source"] is not None]


def _multi_lines(series: list[tuple[str, np.ndarray, np.ndarray]], title: str, ylabel: str, f_max: float):
    from . import plotting
    fig, (ax,) = plotting._fig(1, h=3.6)
    for k, (name, f, x) in enumerate(series):
        v = np.abs(np.asarray(x))
        ok = (np.asarray(f) > 0) & (v > 0)
        if not ok.any():
            continue
        col = plotting.SERIES[k % len(plotting.SERIES)]
        ax.vlines(np.asarray(f)[ok], 1e-12, v[ok], color=col, lw=1.0, alpha=0.85)
        ax.plot([], [], color=col, lw=2, label=name)
    ax.set_yscale("log")
    ax.set_xlim(0, f_max)
    vals = np.concatenate([np.abs(np.asarray(x))[np.asarray(f) > 0] for _, f, x in series] or [np.array([1.0])])
    top = max(vals.max() if len(vals) else 1.0, 1e-9)
    ax.set_ylim(top * 1e-4, top * 2)
    ax.set_xlabel("Frequency (Hz)")
    ax.set_ylabel(ylabel)
    ax.set_title(title, fontsize=11, loc="left")
    ax.legend(frameon=False, fontsize=8)
    return fig


def _multi_transfer(fh, Hh, names, f_res, title):
    from . import plotting
    fig, (a1, a2) = plotting._fig(2, h=2.6)
    for k, name in enumerate(names):
        col = plotting.SERIES[k % len(plotting.SERIES)]
        a1.loglog(fh, np.maximum(np.abs(Hh[:, k]), 1e-9), color=col, lw=1.8, label=name)
        a2.semilogx(fh, np.degrees(np.angle(Hh[:, k])), color=col, lw=1.8)
    if f_res:
        for a in (a1, a2):
            a.axvline(f_res, color=plotting.INK2, lw=1, ls="--")
    a1.set_ylabel("|I_line / I_conv|")
    a2.set_ylabel("Phase (°)")
    a2.set_xlabel("Frequency (Hz)")
    a1.set_title(title, fontsize=11, loc="left")
    a1.legend(frameon=False, fontsize=8)
    return fig


def figures_hifi(res: dict) -> list[tuple[str, str, object]]:
    from . import plotting
    s, f = res["settings"], res["f"]
    hr = res["hifi"]
    live = _conv_live(res)
    req = display_req(res)
    unit = req["unit"] if req else "A"
    label_u = "dBµA" if unit == "dBuA" else unit
    names = [c["name"] for c in hr["converters"]]
    out = [("cloud", "Line current at every operating point", cloud_figure(res))] if res.get("sweep") else []
    if s.get("representation") == "voltage":
        from .hifi import voltage_source
        ser = []
        for k, c in enumerate(hr["converters"]):
            if c["source"] is not None:
                fv, v = voltage_source(hr, k)
                ser.append((c["name"], fv, v))
        out.append(("source", "DC-link ripple voltage of each converter (voltage-source representation)",
                    _multi_lines(ser, "Open-circuit DC-link ripple of each converter (voltage source at its terminals)",
                                 "Voltage RMS (V)", s["f_max_Hz"])))
    else:
        out.append(("source", "DC-side current of each motor converter",
                    _multi_lines([(c["name"], c["source"]["f"], c["source"]["I"]) for c in live],
                                 "DC-side current of each motor converter (its own source)", "Current RMS (A)",
                                 s["f_max_Hz"])))
    out.append(("transfer", "Transfer function of each converter to the line",
                _multi_transfer(res["fh"], res["Hh"], names, res["f_res"],
                                "H_k(f): line current per ampere injected by each converter at its own node")))
    out.append(("contrib", "Contribution of each converter at the pantograph",
                _multi_lines([(c["name"], c["contrib"]["f"], c["contrib"]["line"]) for c in live],
                             "Line current from each converter alone", "Current RMS (A)", s["f_max_Hz"])))
    meas = None
    if res.get("measurement"):
        m = res["measurement"]
        meas = {"f": m["f"], "v": in_unit(m["v"], unit), "label": m.get("label", "Measurement")}
    out.append(("line", "Line current at the pantograph",
                plotting.plot_line_spectrum(f, in_unit(res["line"], unit), "Line current at the pantograph" + (
                    f" against {req.get('id')}" if req else ""), f"Line current RMS ({label_u})", req, meas,
                    label="Model", f_max=s["f_max_Hz"], db=unit == "dBuA")))
    return out


def cloud_figure(res: dict):
    """Every line of every operating point, coloured by modulation range, with the limits (REQ-HARM-043)."""
    from . import plotting
    sw, s = res["sweep"], res["settings"]
    req = display_req(res)
    unit = req["unit"] if req else "A"
    fig, (ax,) = plotting._fig(1, h=4.6)
    good = [p for p in sw["points"] if "error" not in p]
    for k in sorted({p["range"] for p in good}):
        f, x = (np.concatenate([p[q] for p in good if p["range"] == k]) for q in ("f", "x"))
        ok = f > 0
        ax.plot(f[ok], in_unit(x[ok], unit), ".", ms=3.2, alpha=0.55, mew=0, color=plotting.SERIES[k % len(plotting.SERIES)], rasterized=True)
        ax.plot([], [], "o", ms=6, color=plotting.SERIES[k % len(plotting.SERIES)], label=sw["ranges"][k]["label"])
    if req:
        plotting._limit_bands(ax, req)
        ax.plot([], [], color=plotting.LIMIT, lw=2.2, label=f"Limit {req.get('id', '')}".strip())
    crit = sw["critical_band"]
    if crit and req and crit["req"] == req.get("id") and crit["value"]:
        ax.plot([crit["f_c_Hz"]], [crit["value"]], "o", ms=11, mfc="none", mec=plotting.INK, mew=1.6, label="Most critical band", zorder=5)
    if unit != "dBuA":
        ax.set_yscale("log")
    ax.set_xscale("log")
    top = max(float(in_unit(p["x"], unit).max()) for p in good if len(p["x"]))
    lims = [float(b["limit"]) for b in (req or {}).get("bands") or []]
    hi = max([top, *lims])
    ax.set_ylim(*((hi - 100, hi + 6) if unit == "dBuA" else (hi * 1e-5, hi * 2)))
    ax.set_xlim(max(min(float(p["f"][p["f"] > 0].min()) for p in good if (p["f"] > 0).any()), 5), s["f_max_Hz"])
    ax.set_xlabel("Frequency (Hz)")
    ax.set_ylabel(f"Line current RMS ({'dBµA' if unit == 'dBuA' else unit})")
    ax.set_title("Line current at every operating point", fontsize=11, loc="left")
    ax.legend(frameon=False, fontsize=8)
    return fig


SWEEP_HEAD = ["Requirement", "Band (Hz)", "Limit", "Worst case", "Unit", "Margin (dB)", "Result", "Speed (km/h)", "Effort (%)",
              "Modulation", "Input circuit"]


def _band(b: dict) -> str:
    return f"{b['f_c_Hz'] - b['bw_Hz'] / 2:g} to {b['f_c_Hz'] + b['bw_Hz'] / 2:g}"


def sweep_rows(res: dict) -> list[list]:
    """Worst value of every band of the requirements over the envelope and where it happens."""
    sw, rows = res["sweep"], []
    for b in sw["bands"]:
        if b["point"] is None:
            continue
        p = sw["points"][b["point"]]
        rows.append([b["req"], _band(b), b["limit"], _sig(b["value"]), "dBµA" if b["unit"] == "dBuA" else b["unit"],
                     None if b["margin_dB"] > 900 else round(b["margin_dB"], 2), "Pass" if b["pass"] else "Fail",
                     round(p["speed_kmh"], 1), round(p["effort_pct"], 0), p["mode"], sw["corners"][b["corner"]]])
    return rows


POINT_HEAD = ["Speed (km/h)", "Effort (%)", "f0 (Hz)", "M", "Modulation", "Line current (A RMS)", "Stable", "Note"]


def point_note(p: dict) -> str:
    n = []
    if p.get("torque_limited"):
        n.append("torque limited by the motor voltage")
    if p.get("pattern_limited"):
        n.append("pattern at its lowest index")
    if not p.get("converged", True):
        n.append("interaction not converged")
    return "; ".join(n)


def point_rows(res: dict) -> list[list]:
    return [[round(p["speed_kmh"], 2), round(p["effort_pct"], 1), *([None, None, "", None, "", p["error"]] if "error" in p else
             [round(p["f1_Hz"], 2), round(p["M"], 4), p["mode"], _sig(p["I_rms_A"]), "Yes" if p["stable"] else "No", point_note(p)])]
            for p in res["sweep"]["points"]]


def sweep_op_rows(res: dict) -> list[list]:
    sw, s = res["sweep"], res["settings"]
    return [["Operating points", sw["n_ok"], f"of {len(sw['points'])}"],
            ["Speeds", s["sweep_speeds"], "and both sides of every modulation change"],
            ["Efforts", ", ".join(f"{e:g}" for e in _efforts(s)), "% of the envelope (− braking)"],
            ["Input circuit", "; ".join(sw["corners"]), "the worst of them counts"]]


def _efforts(s: dict) -> list:
    from .hifi import efforts
    return efforts(s)


def conv_rows(res: dict) -> list[list]:
    """One row per motor converter: its data, operating point and source (REQ-HARM-036 report)."""
    rows = []
    for c in res["hifi"]["converters"]:
        op, sr = c["op"], c["source"]
        if op is None:
            rows.append([c["name"], "out of service or idle"] + [None] * 10)
            continue
        md = op["mode"]
        mod = cv_name(md["modulation"]) + (f", {md['pulses']} pulses" if md.get("pulses") else "")
        fsw = md.get("f_sw_Hz") or (op["f1_Hz"] * (md.get("pulses") or 1) if md["modulation"] == "sync" else None)
        rows.append([c["name"], mod, None if fsw is None else round(float(fsw), 1), round(op["f1_Hz"], 2),
                     round(op["slip_Hz"], 3), round(sr["M"], 4), round(op["cos_phi"], 3),
                     round(sr["I_phase_rms_A"], 1), round(sr["ripple_rms_A"], 2) if "ripple_rms_A" in sr else None,
                     round(sr["P_dc_W"] / 1e3, 1), round(c["U_dc_V"], 1), c["motor_origin"]])
    return rows


CONV_HEAD = ["Converter", "Modulation", "f_sw (Hz)", "f0 (Hz)", "Slip (Hz)", "M", "cos φ", "Phase current (A)",
             "Ripple (A RMS)", "DC power (kW)", "DC link (V)", "Motor data"]


def cv_name(mod: str) -> str:
    from .converter import MODULATIONS
    return MODULATIONS.get(mod, mod)


def _ki_row(s: dict, hr: dict) -> list:
    if s["sum"] not in ("ki95", "ki995"):
        return []
    from .hifi import k_i
    groups, n = set(), 0
    for c, sp in zip(hr["converters"], hr["setup"].specs):
        g = str(sp.get("carrier_group") or "").strip()
        if c["source"] is not None and (not g or g not in groups):
            n += 1
            groups.add(g)
    conf = 95.0 if s["sum"] == "ki95" else 99.5
    return [["Summation factor", f"N = {n}, {conf:g} %, k_i = {k_i(max(n, 1), conf):.2f}", ""]]


def op_rows_hifi(res: dict) -> list[list]:
    s, hr, vi = res["settings"], res["hifi"], res["vehicle"]
    ps = hr["point"]
    r = [["Method", METHODS.get(hr["method"], hr["method"]), ""]]
    if ps["op_input"] == "motor":
        r += [["Motor speed", ps["n_rpm"], "rpm"], ["Motor torque", ps["T_Nm"], "N·m"]]
    else:
        r += [["Vehicle speed", ps["speed_kmh"], "km/h"],
              ["Effort", ps["effort_pct"], "% of the envelope (− braking)"]]
    r += [["Line voltage", s["U_line_V"], "V"],
          *([["Input circuit", res["corner"], ""]] if res.get("corner") else []),
          ["Motor converters in service", len(_conv_live(res)), f"of {len(hr['converters'])}"],
          ["Combination at the pantograph", SUM_HIFI.get(s["sum"], s["sum"]), ""],
          *_ki_row(s, hr),
          ["Cables", "Ideal (no resistance, inductance or capacitance)" if s["cables"] != "modelled"
           else "Modelled (R, L and C of the architecture)", ""],
          ["Converters as passive elements", "Yes (control and motors, small-signal)"
           if s["converter_admittance"] else "No", ""],
          ["Converter–DC-link interaction", (f"Yes, {hr['iterations']} iterations"
                                             + ("" if hr["converged"] else ", NOT converged")) if s["interaction"] else "No", ""],
          ["Stability of the input circuit with the converters", hr["stability"]["detail"], ""],
          ["Resonance of the passive input circuit", res["f_res"], "Hz"],
          ["Termination", TERM_LABEL.get(s["termination"], s["termination"]), ""]]
    if s["termination"] == "rl":
        r += [["Line R", s["R_term_ohm"], "Ω"], ["Line L", s["L_term_mH"], "mH"]]
    r += [["Equivalent R, L, C (for information only, not used)",
           f"{vi['R_ohm'] * 1e3:.4g} mΩ, {vi['L_mH']:.4g} mH, {vi['C_mF']:.4g} mF", ""]]
    return [[a, round(b, 4) if isinstance(b, float) else b, c] for a, b, c in r]


def line_rows_hifi(res: dict, n: int = 30) -> list[list]:
    """Strongest lines at the pantograph with the converter that dominates each one."""
    f, line = res["f"], res["line"]
    live = _conv_live(res)
    c0 = live[0] if live else None
    f1 = c0["op"]["f1_Hz"] if c0 else 1.0
    idx = np.argsort(line[1:])[::-1][:n] + 1
    rows = []
    for k in sorted(idx, key=lambda i: f[i]):
        best, who = 0.0, ""
        for c in live:
            j = np.flatnonzero(np.abs(c["contrib"]["f"] - f[k]) < 1e-3)
            if len(j) and abs(c["contrib"]["line"][j[0]]) > best:
                best, who = abs(c["contrib"]["line"][j[0]]), c["name"]
        rows.append([round(float(f[k]), 2), round(float(f[k]) / f1, 2), _sig(line[k]),
                     round(float(20 * np.log10(max(line[k], 1e-12) / 1e-6)), 1), who])
    return rows


LINE_HEAD_HIFI = ["f (Hz)", "Order f/f0", "Line (A)", "Line (dBµA)", "Dominant converter"]
VAL_HEAD = ["Band", "Model (A)", "Measured (A)", "Error (dB)"]


def val_rows(res: dict) -> list[list]:
    return [[v["band"], _sig(v["model_A"]), _sig(v["measured_A"]),
             None if v["error_dB"] is None else round(v["error_dB"], 2)] for v in res.get("validation") or []]


def pdf_hifi(project: dict, res: dict, theme: dict | None = None) -> bytes:
    from ..core.pdfreport import PdfReport
    rep = PdfReport("Line Harmonics Report", project, theme,
                    description="Harmonic currents that the vehicle injects into the line: every motor converter with "
                                "its own source and its own path through the input circuit of the vehicle.")
    s, hr = res["settings"], res["hifi"]
    rep.section("Method")
    rep.text([
        "Every motor converter is modelled on its own. Its DC-side current is synthesised in the time domain from "
        "its switching functions (modulation chosen by the fundamental frequency, dead time, semiconductor drops, "
        "minimum pulse) times the real phase currents of its motors, which include their PWM ripple: each spectral "
        "line of the phase voltages drives the induction machine at constant speed through its equivalent circuit "
        "with the slip of that line. The fundamental current is held by an ideal current control." if s["method"] ==
        "hifi" else "Every motor converter is modelled on its own with the analytic double-Fourier lines of its "
        "modulation and sinusoidal motor currents (fast method).",
        "The operating point of each converter comes from the motor model: rotor-flux-oriented control at rated flux, "
        "field weakening above the base frequency and flux reduced when the voltage is not enough.",
        "Each converter injects at its own DC-link node; one nodal solution per converter gives its transfer H_k(f) "
        "to the line through its own filter, its capacitors with their ESR and ESL, the cables and every shared "
        "element. The converters are also passive elements: constant-power loads within their control bandwidth, "
        "which reduce the damping of the filter resonance. The equivalent R, L and C of the input circuit are given "
        "for information only and are not used.",
        "At the pantograph, independent carriers add their powers, a group of synchronised carriers adds as phasors "
        "with its phase shifts, and the worst case adds magnitudes; lines at different frequencies stay apart."])
    if res.get("sweep"):
        _pdf_sweep(rep, res)
    rep.table(["Parameter", "Value", "Unit"], op_rows_hifi(res), "Operating point, method and input circuit")
    rep.section("Motor converters")
    _pdf_models(rep, hr)
    rep.table(CONV_HEAD, conv_rows(res), "Data, operating point and source of every motor converter", landscape=True)
    figs = [x for x in figures_hifi(res) if x[0] != "cloud"]
    rep.section("Spectra")
    for fid, title, fig in figs:
        rep.figure(fig, title + (" with the measurement overlaid" if fid == "line" and res.get("measurement") else ""))
    if not hr["stability"]["stable"]:
        rep.text([f"Warning: {hr['stability']['detail']}. The harmonic results of an unstable circuit are not "
                  f"meaningful."])
    rep.section("Evaluation against the requirements")
    if res["evaluation"]:
        rep.table(EVAL_HEAD, eval_rows(res), "Band values against the limits of the line-current requirements",
                  status_col=[9, 11])
    else:
        rep.text(["No line-current requirement is defined in the project (EMC → Requirements)."])
    if res.get("validation"):
        rep.section("Validation against the measurement")
        rep.text([f"Measurement: {res['measurement'].get('source') or res['measurement'].get('label', '')}. Error of "
                  f"the model per characteristic band (RMS of the band, model against measurement)."])
        rep.table(VAL_HEAD, val_rows(res), "Model against measurement per band")
    rep.table(LINE_HEAD_HIFI, line_rows_hifi(res, 20), "Strongest lines of the line current")
    return rep.build()


def _pdf_sweep(rep, res: dict) -> None:
    """The envelope in the PDF: cloud, worst case of every band and points left out (REQ-HARM-043)."""
    sw = res["sweep"]
    rep.section("Every operating point")
    rep.text(["The line current is calculated at every operating point of the traction and braking envelope, with the nominal input "
              "circuit and with its tolerance. Each point of the plot is one line of the spectrum of one operating point."])
    rep.table(["Parameter", "Value", "Unit"], sweep_op_rows(res), "Operating points calculated")
    rep.figure(cloud_figure(res), "Line current at every operating point")
    rows = sweep_rows(res)
    if rows:
        rep.table(SWEEP_HEAD, rows, "Worst case of every band and operating point where it happens", status_col=6, landscape=True)
    bad = [r for r in point_rows(res) if r[2] is None]
    if bad:
        rep.table(["Speed (km/h)", "Effort (%)", "Reason"], [[r[0], r[1], r[-1]] for r in bad], "Operating points that could not be calculated")
    if any("error" not in p and not p["stable"] for p in sw["points"]):
        rep.text(["Warning: the input circuit is unstable at some operating points; their results are not meaningful."])
    rep.section("Most critical operating point")
    p = sw["points"][sw["critical"]]
    rep.text([f"The next pages show in detail the operating point with the smallest margin: {p['speed_kmh']:.1f} km/h, "
              f"{p['effort_pct']:g} % effort, {p['mode']}." if sw["critical_band"] else
              f"The next pages show in detail the operating point with the largest line current: {p['speed_kmh']:.1f} km/h, "
              f"{p['effort_pct']:g} % effort, {p['mode']}."])


def model_rows(hr: dict) -> list[list]:
    """Origin of the data of every converter: its EMC model or the data typed in the project (REQ-HARM-040)."""
    rows = []
    for sp in hr["setup"].specs:
        m = sp.params.get("emc_model") or {}
        src = m.get("source") or {}
        u, d = sp.updates()
        pats = sp.get("pulse_patterns") or {}
        used = [r["pattern"] for r in cv_table(sp) if r["modulation"] == "pattern"]
        rows.append([sp.name, m.get("name") or "data typed in the project", m.get("supplier") or "",
                     " · ".join(str(src[k]) for k in ("document", "revision", "date") if src.get(k)), ", ".join(src.get("assumed") or []),
                     "Natural" if not u else f"{'Symmetrical' if u == 1 else 'Asymmetrical'}, delay {d:g}",
                     ", ".join(f"{n} ({'calculated' if (pats.get(n) or {}).get('origin') == 'calculated' else 'supplier'})" for n in dict.fromkeys(used))])
    return rows


MODEL_HEAD = ["Converter", "EMC model", "Supplier", "Source", "Assumed values", "Sampling", "Pulse patterns"]


def cv_table(spec) -> list[dict]:
    from .converter import parse_table
    return parse_table(spec.table)


def _pdf_models(rep, hr: dict) -> None:
    if any((d or {}).get("origin") == "calculated" for sp in hr["setup"].specs for n, d in (sp.get("pulse_patterns") or {}).items()
           if n in {r["pattern"] for r in cv_table(sp)}):
        rep.text(["The calculated pulse patterns have the minimum current distortion for their number of pulses. They are not data of "
                  "the supplier: the real pattern can give other lines."])
    rep.table(MODEL_HEAD, model_rows(hr), "Origin of the data of every motor converter", landscape=True)


def excel_hifi(project: dict, res: dict, theme: dict | None = None) -> bytes:
    from ..core import xlsx
    book = xlsx.Book("Line Harmonics Report", project, theme)
    if res.get("sweep"):
        sw = res["sweep"]
        if sweep_rows(res):
            book.table("Worst case", SWEEP_HEAD, sweep_rows(res), kind="summary", status_col=7,
                       description="Worst value of every band over the envelope and operating point where it happens.")
        book.table("Operating points", POINT_HEAD, point_rows(res), widths={5: 30, 8: 50},
                   description="Every operating point of the traction and braking envelope.")
        book.table("Worst per frequency", ["f (Hz)", "Line (A)", "Speed (km/h)", "Effort (%)", "Modulation"],
                   [[float(f), float(x), round(sw["points"][k]["speed_kmh"], 2), sw["points"][k]["effort_pct"], sw["points"][k]["mode"]]
                    for f, x, k in zip(sw["f"], sw["worst"], sw["who"]) if k >= 0], widths={5: 30},
                   description=f"Strongest line in every band of {sw['bin_Hz']:g} Hz over the envelope. The next sheets are the "
                               f"most critical operating point.")
    if res["evaluation"]:
        book.table("Evaluation", ["Requirement"] + EVAL_HEAD[1:-2] + ["Measured", "Measured result"], eval_rows(res),
                   kind="summary", status_col=10, widths={2: 34},
                   description="Band values of the line current against the limits of each requirement.")
    book.table("Operating point", ["Parameter", "Value", "Unit"], op_rows_hifi(res), kind="input",
               widths={1: 44, 2: 60}, description="Method, operating point and input circuit.")
    book.table("Converters", CONV_HEAD, conv_rows(res), kind="summary",
               description="Data, operating point and source of every motor converter.")
    book.table("Data origin", MODEL_HEAD, model_rows(res["hifi"]), widths={2: 34, 4: 34, 5: 30},
               description="EMC model of every motor converter, or the data typed in the project.")
    f, line = res["f"], res["line"]
    book.table("Line spectrum", ["f (Hz)", "Line (A)", "Line (dBµA)"],
               [[round(float(f[k]), 3), float(line[k]), round(float(20 * np.log10(max(line[k], 1e-12) / 1e-6)), 2)]
                for k in range(len(f))], description="Line current at the pantograph (RMS; first row DC).")
    for c in _conv_live(res):
        src, cb = c["source"], c["contrib"]
        book.table(f"Source {c['name']}"[:31], ["f (Hz)", "Converter (A)", "Phase (°)", "|H_k|", "At the line (A)"],
                   [[round(float(a), 3), float(abs(b)), round(float(np.degrees(np.angle(b))), 2), float(abs(h)),
                     float(abs(x))] for a, b, h, x in zip(src["f"], src["I"], cb["H"], cb["line"])],
                   description=f"DC-side current of {c['name']} and its contribution at the pantograph.")
    if res.get("validation"):
        book.table("Validation", VAL_HEAD, val_rows(res), kind="summary",
                   description="Model against the measurement per characteristic band.")
    return book.to_bytes()
