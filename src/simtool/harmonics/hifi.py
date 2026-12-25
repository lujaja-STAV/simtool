"""Line current of the vehicle with every motor converter modelled on its own (REQ-HARM-025…036).

Steps of one calculation:

1. **Converters** of the architecture, each with its data, the motors it feeds and its node of the input circuit
   (:func:`converters`).
2. **Operating point** of each converter from the motor model at the speed and torque asked (REQ-HARM-030); per
   converter speed factor (wheel wear) and degraded modes (a converter out of service injects nothing).
3. **Source** of each converter: time-domain synthesis («high fidelity») or the analytic double-Fourier lines
   («fast», sinusoidal currents), REQ-HARM-031/034. Identical converters at the same point share one synthesis.
4. **Paths**: one nodal solution per converter gives H_k(f) (line current per ampere injected at its own node) and
   the transfer impedances between converter nodes, with the converters as passive admittances (REQ-HARM-026/033).
5. **Interaction** (optional): the DC-link ripple of each converter, from all the converters through the circuit, is
   fed back to its modulator until the line spectrum converges (REQ-HARM-032).
6. **Combination** at the pantograph by carrier relationship (REQ-HARM-027): independent carriers add their powers,
   a carrier group (synchronised carriers, with their phase shifts already in the synthesis) adds as phasors, and the
   worst case adds magnitudes. Lines at different frequencies stay apart.
"""
from __future__ import annotations

import json
import math
import os
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass, replace

import numpy as np

from ..core import progress
from ..vehicle.powertrain import Graph, drives
from . import converter as cv
from .project_net import vehicle_input

#: line frequencies closer than this are the same line (Hz)
SAME_LINE_HZ = 1e-3


@dataclass
class Setup:
    circuit: object
    specs: list                 # ConverterSpec, in the order of circuit.converters
    U_line: float
    gear: dict                  # motor id → (ratio, D)
    vehicle_input: dict


def setup(project: dict, s: dict | None = None) -> Setup:
    ideal = (s or {}).get("cables", "ideal") != "modelled"
    vi = vehicle_input(project, ideal)
    circ = vi["circuit"]
    g = Graph.from_architecture(project.get("architecture"))
    U = vi["U_nom_V"]
    try:
        dr = {d.id: d for d in drives(g)}
    except ValueError:
        dr = {}
    specs = []
    for c in circ.converters:
        motors = []
        for nid in g.adj.get(c["id"], ()):
            n = g.nodes[nid]
            if n["type"] == "traction_motor":
                motors.append(cv.MotorCircuit.from_params(n["params"], U, n.get("name") or nid,
                                                          n["params"].get("loss_data")))
                motors[-1].id = nid
        if not motors:
            motors = [cv.MotorCircuit.from_params({}, U, "generic motor")]
            motors[0].id = None
        specs.append(cv.ConverterSpec(c["id"], c["name"], c["params"], c["params"].get("modulation_table") or [],
                                      motors, ideal))
    gear = {k: (d.ratio, d.D) for k, d in dr.items()}
    return Setup(circuit=circ, specs=specs, U_line=U, gear=gear, vehicle_input=vi)


def motor_speed(st: Setup, spec: cv.ConverterSpec, v_kmh: float) -> float:
    """Motor speed (rpm) of the motors of a converter at the vehicle speed (gear ratio and wheel of its motors)."""
    mid = getattr(spec.motors[0], "id", None)
    ratio, D = st.gear.get(mid, (6.5, 0.64)) if st.gear else (6.5, 0.64)
    return v_kmh / 3.6 / (D / 2) * ratio / cv.RPM


def torque_envelope(project: dict, spec: cv.ConverterSpec, n_rpm: float, braking: bool) -> float:
    """Maximum torque of the motor at that speed (envelope of the vehicle model)."""
    from ..vehicle.motor import envelopes
    g = Graph.from_architecture(project.get("architecture"))
    mid = getattr(spec.motors[0], "id", None)
    p = g.nodes[mid]["params"] if mid in g.nodes else {}
    env = envelopes(p)["brake" if braking else "traction"]
    return float(env.torque(np.array([abs(n_rpm)]))[0])


# =========================================================================== one operating point
def point_settings(s: dict) -> dict:
    """Operating point asked: by vehicle speed and effort (% of the envelope, + traction, − braking) or by motor
    speed and torque (REQ-HARM-030)."""
    return {"op_input": s.get("op_input") or "vehicle", "speed_kmh": float(s.get("speed_kmh") or 30.0),
            "effort_pct": float(s.get("effort_pct") if s.get("effort_pct") not in (None, "") else 100.0),
            "n_rpm": float(s.get("n_rpm") or 0), "T_Nm": float(s.get("T_Nm") or 0),
            "out_of_service": list(s.get("out_of_service") or []), "clip": bool(s.get("clip", True)),
            "rising": s.get("rising")}


def converter_points(project: dict, st: Setup, ps: dict, Udc: float) -> list[dict]:
    """Operating point of every converter (None when it is out of service or idle)."""
    out = []
    for spec in st.specs:
        if spec.id in ps["out_of_service"] or spec.name in ps["out_of_service"]:
            out.append(None)
            continue
        sf = cv._f(spec.get("speed_factor"), 1.0) or 1.0
        if ps["op_input"] == "motor":
            n, T = ps["n_rpm"], ps["T_Nm"]
        else:
            n = motor_speed(st, spec, ps["speed_kmh"])
            braking = ps["effort_pct"] < 0
            T = torque_envelope(project, spec, n, braking) * abs(ps["effort_pct"]) / 100 * (-1 if braking else 1)
        if abs(T) < 1e-6 or abs(n) < 1e-6:
            out.append(None)
            continue
        f0 = spec.motors[0].p * n * sf / 60
        for _ in range(3):                        # the range depends on the fundamental, which includes the slip
            mode = spec.mode(f0, ps.get("rising"))
            op = _point(spec.motors[0], T, n * sf, Udc, mode, ps["op_input"] == "vehicle" or bool(ps.get("clip")))
            f0 = op["f1_Hz"]
            if spec.mode(f0, ps.get("rising"))["row"] == mode["row"]:
                break
        op["mode"] = mode
        out.append(op)
    return out


def _point(mot: cv.MotorCircuit, T: float, n: float, Udc: float, mode: dict, clip: bool) -> dict:
    """Operating point of a motor inside what the modulation of the range can give. ``clip``: a torque out of reach
    becomes the most that the motor can give (``torque_limited``). A pattern that starts above the index the motor needs
    is used at its lowest index, with more flux (``pattern_limited``)."""
    M_min, M_max = cv.index_range(mode)
    fix = cv.fixed_index(mode)

    def at(share):
        op = cv.operating_point(mot, T * share, n, Udc, M_max, fix)
        if fix is None and op["M"] < M_min:
            op = {**cv.operating_point(mot, T * share, n, Udc, M_max, M_min), "pattern_limited": True}
        return op
    try:
        return at(1.0)
    except ValueError:
        if not clip:
            raise
        lo, hi = 0.0, 1.0                         # envelope beyond the motor model: the most it can give
        for _ in range(40):
            mid = 0.5 * (lo + hi)
            try:
                at(mid)
                lo = mid
            except ValueError:
                hi = mid
        if lo <= 1e-3:
            raise
        return {**at(lo), "torque_limited": True}


def _spec_key(spec: cv.ConverterSpec, op: dict) -> str:
    """Two converters with the same data at the same point give the same source (one synthesis)."""
    p = {k: v for k, v in spec.params.items() if k not in ("carrier_group", "car")}
    m = [(x.Rs, x.Rr, x.Lls, x.Llr, x.Lm, x.p, x.U_rated, x.f_base) for x in spec.motors]
    return json.dumps([p, m, round(op["T_Nm"], 6), round(op["n_rpm"], 6)], sort_keys=True, default=str)


def source(spec: cv.ConverterSpec, op: dict, Udc: float, f_max: float, method: str, Udc_t=None, grid: float = 1.0) -> dict:
    """DC-side current of one converter (complex RMS phasors)."""
    mode = op["mode"]
    n_m = max(len(spec.motors), 1)
    if method == "fast" and mode["modulation"] in cv.CARRIER_BASED and mode["modulation"] != "sync" \
            and spec.topology == "2L":
        phi = float(np.angle(op["V"]) - np.angle(op["I"]))
        f, I = cv.analytic_lines(op["M"], op["I_peak"] * n_m, phi, mode["f_sw_Hz"], op["f1_Hz"], f_max,
                                 mode["modulation"])
        return {"f": f, "I": I, "I_dc_A": float(I[0].real), "P_dc_W": float(I[0].real) * Udc, "method": "fast",
                "mode": mode, "M": op["M"], "window": None}
    r = cv.synthesise(spec, op, Udc, f_max, Udc_t=Udc_t, ideal=(method == "fast"), mode=mode, grid=grid)
    r["method"] = method
    return r


def _align(lines: list[tuple[np.ndarray, np.ndarray]]) -> tuple[np.ndarray, np.ndarray]:
    """Contributions (f, complex) on common frequencies: the frequencies and one row per contribution (0 = no line)."""
    keys = [np.round(np.asarray(f, float) / SAME_LINE_HZ).astype(np.int64) for f, _ in lines]
    u = np.unique(np.concatenate(keys))
    X = np.zeros((len(lines), len(u)), complex)
    for row, k, (_, x) in zip(X, keys, lines):
        np.add.at(row, np.searchsorted(u, k), x)
    return u * SAME_LINE_HZ, X


def _merge(lines: list[tuple[np.ndarray, np.ndarray]], rule: str) -> tuple[np.ndarray, np.ndarray]:
    """Combine contributions (f, complex) by ``rule``: phasor, power or magnitude sum per line."""
    f, X = _align(lines)
    if rule == "phasor":
        return f, X.sum(axis=0)
    X = np.abs(X)
    return f, np.sqrt((X ** 2).sum(axis=0)) if rule == "power" else X.sum(axis=0)


#: k_i(N) for N = 1…16: amplitude not exceeded, with the confidence given, by the sum of N unit phasors of independent
#: random phase (REQ-HARM-037). Monte Carlo from that definition, 24 million draws per N (error below 0.004).
K_I = {
    95.0: (1.0, 1.994, 2.822, 3.382, 3.790, 4.140, 4.492, 4.817, 5.118, 5.403, 5.674, 5.932, 6.181, 6.417, 6.646, 6.869),
    99.5: (1.0, 2.000, 2.982, 3.862, 4.591, 5.191, 5.696, 6.141, 6.557, 6.953, 7.327, 7.681, 8.019, 8.346, 8.657, 8.958),
}


def k_i(n: int, confidence: float = 95.0) -> float:
    """Summation factor of ``n`` independent identical units at a confidence of 95 % or 99.5 %; above 16 units the sum
    of the phasors is Rayleigh distributed: √(−n·ln(1 − p))."""
    t = K_I[float(confidence)]
    return t[n - 1] if 1 <= n <= len(t) else math.sqrt(-n * math.log(1 - confidence / 100))


def _merge_ki(lines: list, confidence: float) -> tuple[np.ndarray, np.ndarray]:
    """Sum per line with the factor k_i. Equal units: k_i(N)·I. Unequal units: the largest of k_i(m)·(mean of the m
    strongest), so that a strong unit is never diluted by the weak ones."""
    f, X = _align(lines)
    X = -np.sort(-np.abs(X), axis=0)                                            # strongest first
    ks = np.array([k_i(m, confidence) / m for m in range(1, len(lines) + 1)])
    return f, np.max(ks[:, None] * np.cumsum(X, axis=0), axis=0)                # a unit without the line adds 0: never the largest


def combine(contribs: list[dict], specs: list, sum_rule: str) -> tuple[np.ndarray, np.ndarray]:
    """Line spectrum at the pantograph (REQ-HARM-027). ``sum_rule``: "independent" (default: carrier groups add as
    phasors, independent converters and groups add their powers), "ki95" / "ki995" (the same, but independent units
    combine with the factor k_i of the summation rule, REQ-HARM-037) or "worst" (magnitudes add)."""
    live = [(c, s) for c, s in zip(contribs, specs) if c is not None]
    if not live:
        return np.array([0.0]), np.array([0.0])
    if sum_rule == "worst":
        f, x = _merge([(c["f"], c["line"]) for c, _ in live], "magnitude")
        return f, np.abs(x)
    groups: dict[str, list] = {}
    parts = []
    for c, s in live:
        grp = str(s.get("carrier_group") or "").strip()
        if grp:
            groups.setdefault(grp, []).append((c["f"], c["line"]))
        else:
            parts.append((c["f"], c["line"]))
    for g in groups.values():
        parts.append(_merge(g, "phasor"))
    if sum_rule in ("ki95", "ki995"):
        return _merge_ki(parts, 95.0 if sum_rule == "ki95" else 99.5)
    f, x = _merge(parts, "power")
    return f, np.abs(x)


def stability(st: Setup, yconv: dict, R_term: float, L_term: float) -> dict:
    """Nyquist criterion on det(I + Z_cc·Y_conv) (REQ-HARM-033): the passive circuit and the converter admittances
    are stable each; the whole is stable when the determinant does not encircle the origin."""
    circ = st.circuit
    if not yconv:
        return {"stable": True, "detail": "no converter in service"}
    f = np.logspace(-2, 5, 3000)
    Zp = circ.injection(f, R_term, L_term)["Zc"]
    nodes = [c["node"] for c in circ.converters]
    nc = len(nodes)
    Yd = np.zeros((len(f), nc, nc), complex)
    for k in range(nc):
        if k in yconv:
            Yd[:, k, k] = yconv[k](f)
    D = np.linalg.det(np.eye(nc)[None, :, :] + Zp @ Yd)
    ph = np.unwrap(np.angle(np.concatenate([np.conj(D[::-1]), D])))
    wind = (ph[-1] - ph[0]) / (2 * math.pi)
    hi = f > 0.5
    k_min = int(np.flatnonzero(hi)[np.argmin(np.abs(D[hi]))])
    return {"stable": bool(abs(wind) < 0.5), "winding": float(wind), "f_min_Hz": float(f[k_min]),
            "margin": float(np.abs(D[k_min])),
            "detail": ("stable" if abs(wind) < 0.5 else
                       f"UNSTABLE: the input filter with the converters as constant-power loads is not damped "
                       f"(critical near {f[k_min]:.1f} Hz); raise the damping or the filter resistance")}


def compute_point(project: dict, s: dict, st: Setup | None = None, base: dict | None = None) -> dict:
    """Line current of the vehicle at one operating point with every converter on its own. ``base``: the result of the
    same point in another input circuit (:func:`with_tolerance`), whose sources are used again; they only depend on the
    circuit when the interaction is on."""
    st = st or setup(project, s)
    ps = point_settings(s)
    f_max = float(s.get("f_max_Hz") or 10000.0)
    method = s.get("method") or "hifi"
    R_t = float(s.get("R_term_ohm") or 0) if s.get("termination") == "rl" else 0.0
    L_t = float(s.get("L_term_mH") or 0) * 1e-3 if s.get("termination") == "rl" else 0.0
    circ = st.circuit
    Udc = float(s.get("U_line_V") or st.U_line)
    hb = bool(s.get("interaction")) and method == "hifi"
    base = None if hb else base
    ops = [c["op"] for c in base["converters"]] if base else converter_points(project, st, ps, Udc)
    # DC operating voltage of each converter: line voltage minus the DC drop of the currents of all converters
    I0 = np.array([0.0 if op is None else op["P_el_W"] * max(len(sp.motors), 1) / Udc for op, sp in zip(ops, st.specs)])
    Z0 = circ.injection([0.0], R_t, L_t)["Zc"][0].real if circ.converters else np.zeros((0, 0))
    U_dc = Udc - Z0 @ I0 if len(I0) else np.array([])
    # sources
    cache: dict[str, dict] = {}
    srcs: list[dict | None] = []
    for k, (spec, op) in enumerate(zip(st.specs, ops)):
        if op is None or base:
            srcs.append(base["converters"][k]["source"] if base else None)
            continue
        key = _spec_key(spec, op) + f"|{round(float(U_dc[k]), 1)}"
        if key not in cache or str(spec.get("carrier_group") or ""):
            cache[key] = source(spec, op, float(U_dc[k]), f_max, method, grid=float(s.get("grid") or 1))
        srcs.append(cache[key])
    # converters as passive elements (REQ-HARM-033)
    yconv = {}
    for k, (spec, sr) in enumerate(zip(st.specs, srcs)):
        if sr is not None and s.get("converter_admittance", True):
            # with the interaction on, the synthesis already holds the response of the modulator and of the motor to
            # the ripple: the admittance added to the circuit keeps only the active damping
            yconv[k] = (lambda sp=spec, P=sr["P_dc_W"], U=float(U_dc[k]), op=ops[k]:
                        (lambda f: cv.input_admittance(sp, f, P, U, op)))()

    def paths(f):
        add = [(circ.converters[k]["node"], cv.input_admittance(st.specs[k], f, 0.0, float(U_dc[k])) if hb else yconv[k](f))
               for k in yconv]
        return circ.injection(f, R_t, L_t, extra=_sum_extra(add, len(f)))

    live = [k for k, sr in enumerate(srcs) if sr is not None]
    # transfer impedances between converters at the lines of each source; they do not change with the iteration
    injs = {}
    for k in live:
        twin = next((j for j in injs if srcs[j]["f"] is srcs[k]["f"]), None)
        injs[k] = injs[twin] if twin is not None else paths(srcs[k]["f"])
    iters, converged = 1, True
    if hb:
        srcs, iters, converged = _interaction(st, ops, srcs, injs, live, U_dc, f_max, method, grid=float(s.get("grid") or 1))
    contribs = [None if sr is None else {"f": sr["f"], "src": sr["I"], "H": injs[k]["H"][:, k],
                                         "line": injs[k]["H"][:, k] * sr["I"]} for k, sr in enumerate(srcs)]
    f_line, I_line = combine(contribs, st.specs, s.get("sum") or "independent")
    stab = stability(st, yconv, R_t, L_t) if yconv else {"stable": True, "detail": "converter admittance off"}
    return {"converters": [{"id": sp.id, "name": sp.name, "op": op, "source": sr, "contrib": c, "U_dc_V": float(u),
                            "motors": [m.name for m in sp.motors], "motor_origin": sp.motors[0].origin}
                           for sp, op, sr, c, u in zip(st.specs, ops, srcs, contribs, U_dc)],
            "f": f_line, "line": I_line, "stability": stab, "iterations": iters, "converged": converged, "method": method,
            "point": ps, "U_dc": U_dc, "setup": st}


def _interaction(st: Setup, ops: list, srcs: list, injs: dict, live: list, U_dc, f_max: float, method: str,
                 tol: float = 0.01, max_iter: int = 40, grid: float = 1.0) -> tuple[list, int, bool]:
    """Converters and input circuit solved together (REQ-HARM-032/038): the sources I that satisfy I = S(−Z·I), S being
    the synthesis fed with the DC-link ripple.

    Near the resonance of the input filter the loop gain is above one, so substituting the ripple again and again
    diverges, and a small change of the source is not a small change of the line current. Each step is therefore a
    Newton step with the averaged small-signal admittance of the converters (:func:`converter.input_admittance`) as
    derivative, with Anderson acceleration for what that model leaves out (dead time, drops). It ends when the
    residual is below ``tol`` of the DC-link ripple."""
    own = {k: injs[k]["Zc"][1:, k, k] for k in live}
    cuts = np.cumsum([0] + [len(own[k]) for k in live])
    wz = np.concatenate([np.abs(own[k]) for k in live])                        # weight: volts of ripple

    # derivative of the residual: (I + Y·Z), line by line, between converters with the same lines
    solve = {}
    for k in live:
        same = [j for j in live if len(srcs[j]["f"]) == len(srcs[k]["f"]) and np.allclose(srcs[j]["f"], srcs[k]["f"])]
        Y = cv.input_admittance(st.specs[k], srcs[k]["f"][1:], srcs[k]["P_dc_W"], float(U_dc[k]), ops[k], damping=False)
        solve[k] = (same, Y)

    def newton(r):
        cur, out = split(r), {}
        for k in live:
            same, _ = solve[k]
            if k in out:
                continue
            J = np.zeros((len(cur[k]), len(same), len(same)), complex)
            for a, i in enumerate(same):
                J[:, a, a] = 1.0
                for b, j in enumerate(same):
                    J[:, a, b] += solve[i][1] * injs[j]["Zc"][1:, i, j]
            d = np.linalg.solve(J, np.stack([cur[i] for i in same], axis=1)[:, :, None])[:, :, 0]
            for a, i in enumerate(same):
                out[i] = d[:, a]
        return np.concatenate([out[k] for k in live])

    def split(x):
        return {k: x[cuts[i]:cuts[i + 1]] for i, k in enumerate(live)}

    def respond(x):
        cur, out = split(x), list(srcs)
        memo: dict = {}
        for k in live:
            fs = np.concatenate([srcs[j]["f"][1:] for j in live])
            vs = np.concatenate([-injs[j]["Zc"][1:, k, j] * cur[j] for j in live])
            key = (_spec_key(st.specs[k], ops[k]), round(float(U_dc[k]), 6), vs.tobytes())
            if key not in memo:
                memo[key] = source(st.specs[k], ops[k], float(U_dc[k]), f_max, method, Udc_t=_ripple(float(U_dc[k]), fs, vs),
                                   grid=grid)
            out[k] = memo[key]
        return out, np.concatenate([out[k]["I"][1:] for k in live])

    x = np.concatenate([srcs[k]["I"][1:] for k in live])
    X, G = [], []
    best = (math.inf, srcs)
    for it in range(1, max_iter + 1):
        out, g = respond(x)
        res = float(np.linalg.norm(wz * (g - x)) / max(np.linalg.norm(wz * g), 1e-12))
        if res < best[0]:
            best = (res, out)
        if res < tol:
            return out, it, True
        g = x + newton(g - x)
        X.append(x)
        G.append(g)
        X, G = X[-8:], G[-8:]
        x = g
        if len(X) > 1:
            F = [wz * (b - a) for a, b in zip(X, G)]
            dF = np.array([F[i + 1] - F[i] for i in range(len(F) - 1)]).T
            dG = np.array([G[i + 1] - G[i] for i in range(len(G) - 1)]).T
            A = np.vstack([dF.real, dF.imag])
            c, *_ = np.linalg.lstsq(A, np.concatenate([F[-1].real, F[-1].imag]), rcond=1e-8)
            x = g - dG @ c
    return best[1], max_iter, False


def _ripple(U0: float, f: np.ndarray, v: np.ndarray):
    """DC-link voltage waveform U0 + Σ √2·|v|·cos(ωt + ∠v) on the uniform grid of the synthesis, built with an
    inverse FFT (each line on its nearest bin of the window)."""
    def Ut(t: np.ndarray) -> np.ndarray:
        N = len(t)
        T = (t[1] - t[0]) * N
        X = np.zeros(N // 2 + 1, complex)
        k = np.round(f * T).astype(int)
        ok = (k > 0) & (k < N // 2)
        np.add.at(X, k[ok], np.sqrt(2) * v[ok] * N / 2)
        X *= np.exp(2j * math.pi * np.arange(len(X)) / T * t[0])                  # the grid starts at t[0] (cell centre)
        return U0 + np.fft.irfft(X, n=N)
    return Ut


def _sum_extra(items: list, n: int) -> dict:
    """Admittances to add per node, summed when several converters hang from the same node."""
    out: dict = {}
    for k, v in items:
        out[k] = out.get(k, 0) + np.broadcast_to(v, (n,))
    return out


def voltage_source(res: dict, k: int) -> tuple[np.ndarray, np.ndarray]:
    """Converter k represented as a voltage source at its terminals (REQ-HARM-013): the open-circuit DC-link ripple
    V = Z_kk·I behind Z_kk gives the same line current; returns its frequencies and complex RMS voltages."""
    c = res["converters"][k]
    if c["contrib"] is None:
        return np.array([]), np.array([])
    st = res["setup"]
    Zkk = st.circuit.injection(c["source"]["f"])["Zc"][:, k, k]
    return c["source"]["f"], Zkk * c["source"]["I"]


# =========================================================================== envelope and run (REQ-HARM-035)
def _bins(f: np.ndarray, x: np.ndarray, width: float, f_max: float) -> np.ndarray:
    nb = int(math.ceil(f_max / width)) + 1
    out = np.zeros(nb)
    idx = np.clip((f / width).round().astype(int), 0, nb - 1)
    np.maximum.at(out, idx, x)
    return out


def with_tolerance(st: Setup, C_pct: float = 0.0, L_pct: float = 0.0) -> Setup:
    """The same vehicle with every capacitance and the inductance of the line filters off by a tolerance (%)."""
    kc, kl = 1 + C_pct / 100, 1 + L_pct / 100
    if kc <= 0 or kl <= 0:
        raise ValueError("The tolerance must leave a capacitance and an inductance above 0")
    shunts = {n: {**sh, "C": sh["C"] * kc, **({"parts": [{**p, "C": p["C"] * kc} for p in sh["parts"]]} if sh.get("parts") else {})}
              for n, sh in st.circuit.shunts.items()}
    branches = [{**b, "L": b["L"] * kl} if b["kind"] == "line_filter" else b for b in st.circuit.branches]
    return replace(st, circuit=replace(st.circuit, shunts=shunts, branches=branches))


def efforts(s: dict) -> list[float]:
    """Efforts of the sweep (% of the envelope, negative = braking) from «100, 50, -100, -50»."""
    v = s.get("sweep_efforts")
    try:
        out = [float(x) for x in (v if isinstance(v, (list, tuple)) else str(v).replace("−", "-").replace(";", ",").split(","))
               if str(x).strip()]
    except ValueError:
        raise ValueError(f"Efforts «{v}»: numbers separated by commas are expected, e.g. 100, 50, -100, -50") from None
    out = [x for x in dict.fromkeys(out) if x]
    if not out or max(abs(x) for x in out) > 100:
        raise ValueError(f"Efforts «{v}»: values between -100 and 100 % are expected, not 0")
    return out


def sweep_points(project: dict, s: dict, st: Setup) -> list[dict]:
    """Operating points of the envelope: speeds evenly spread up to the maximum and, at every modulation change, both
    ranges at the limits of the hysteresis, each one with every effort."""
    from ..vehicle.motor import envelopes
    spec = st.specs[0]
    mot = spec.motors[0]
    mid = getattr(mot, "id", None)
    g = Graph.from_architecture(project.get("architecture"))
    n_max = envelopes(g.nodes[mid]["params"] if mid in g.nodes else {})["traction"].n_max
    to_v = motor_speed(st, spec, 1.0)                                              # rpm per km/h
    v_max = n_max / to_v
    n = max(int(s.get("sweep_speeds") or 32), 2)
    if n > 200:
        raise ValueError("At most 200 speeds")
    E = efforts(s)
    out = [{"speed_kmh": float(v), "effort_pct": e, "rising": None} for v in np.linspace(v_max * 0.04, v_max * 0.98, n) for e in E]
    Udc = float(s.get("U_line_V") or st.U_line)
    sf = cv._f(spec.get("speed_factor"), 1.0) or 1.0
    for r in cv.parse_table(spec.table):
        if not r["f0_to_Hz"]:
            continue
        for rising, f in ((True, r["f0_to_Hz"] + r["hyst_Hz"] / 2 - 0.05), (False, r["f0_to_Hz"] - r["hyst_Hz"] / 2 + 0.05)):
            for e in E:
                v = f * 60 / mot.p / sf / to_v
                try:                                                                # the slip moves the speed of the change
                    op = converter_points(project, st, {**point_settings({"speed_kmh": v, "effort_pct": e}), "rising": rising}, Udc)[0]
                    v -= op["slip_Hz"] * 60 / mot.p / sf / to_v
                except (ValueError, TypeError):
                    pass
                if 0 < v < v_max:
                    out.append({"speed_kmh": v, "effort_pct": e, "rising": rising})
    return sorted(out, key=lambda p: (p["speed_kmh"], -p["effort_pct"]))


def sweep(project: dict, s: dict, reqs: list[dict] | None = None) -> dict:
    """Line current at every operating point of the traction and braking envelope, with the nominal input circuit and with
    its tolerance (REQ-HARM-043): the lines of every point, the worst value per frequency band and, for every band of the
    requirements, the worst value and where it happens."""
    st = setup(project, s)
    if not st.specs:
        raise ValueError("The architecture has no motor converter connected to the pantograph")
    C_tol, L_tol = float(s.get("C_tol_pct") or 0), float(s.get("L_tol_pct") or 0)
    corners = [("nominal", st)]
    if C_tol or L_tol:
        name = ", ".join(f"{k} {t:+g} %" for k, t in (("C", C_tol), ("L", L_tol)) if t)
        corners.append((name, with_tolerance(st, C_tol, L_tol)))
    todo = sweep_points(project, s, st)
    f_max, width = float(s.get("f_max_Hz") or 10000.0), float(s.get("bin_Hz") or 10.0)

    def one(p):
        q = {**s, "op_input": "vehicle", "grid": 4, **p}
        try:
            res, out = None, []
            for _, c in corners:
                res = compute_point(project, q, c, res)
                out.append(res)
            return out
        except ValueError as exc:
            return str(exc)

    points, worst, who = [], np.zeros(int(math.ceil(f_max / width)) + 1), np.full(int(math.ceil(f_max / width)) + 1, -1)
    bands = [{"req": r.get("id"), "name": r.get("name"), "margin_dB": None, "point": None, "value": None}
             | {k: b.get(k) for k in ("f_c_Hz", "bw_Hz", "limit")} | {"unit": r.get("unit") or "A"}
             for r in reqs or [] for b in r.get("bands") or []]
    with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as ex:                     # numpy frees the interpreter in the long steps
        jobs = [ex.submit(one, p) for p in todo]
        try:
            for i, (p, j) in enumerate(zip(todo, jobs)):
                progress.step(i, len(todo), f"{p['speed_kmh']:.0f} km/h, {p['effort_pct']:g} % effort")
                while not j.done():
                    progress.check()
                    wait([j], timeout=0.3)
                _add_point(points, p, j.result(), corners, reqs or [], bands, worst, who, width, f_max)
        except BaseException:
            for j in jobs:
                j.cancel()
            raise
    good = [k for k, p in enumerate(points) if "error" not in p]
    if not good:
        raise ValueError(f"No operating point of the envelope could be calculated: {points[0]['error']}")
    top = max(float(points[k]["x"].max()) for k in good if len(points[k]["x"]))
    for k in good:                                                                  # only what a plot can show
        x, f = points[k]["x"], points[k]["f"]
        o = np.argsort(-x)[:300]
        o = np.sort(o[x[o] >= top * 1e-5])
        points[k]["f"], points[k]["x"] = f[o], x[o]
    judged = [b for b in bands if b["margin_dB"] is not None]
    crit = min(judged, key=lambda b: b["margin_dB"]) if judged else None
    k0 = crit["point"] if crit else max(good, key=lambda k: points[k]["I_rms_A"])
    return {"points": points, "bands": bands, "critical": k0, "critical_band": crit, "corners": [c[0] for c in corners],
            "setups": [c[1] for c in corners], "f": np.arange(len(worst)) * width, "worst": worst, "who": who, "bin_Hz": width,
            "n_ok": len(good), "ranges": _ranges(st.specs[0])}


def _ranges(spec: cv.ConverterSpec) -> list[dict]:
    """Modulation ranges of a converter: name and limits in fundamental frequency."""
    out, lo = [], 0.0
    for r in cv.parse_table(spec.table):
        out.append({"from_Hz": lo, "to_Hz": r["f0_to_Hz"], "label": cv.mode_label(spec._complete(r))})
        lo = r["f0_to_Hz"]
    return out


def _add_point(points: list, p: dict, res, corners: list, reqs: list, bands: list, worst, who, width: float, f_max: float) -> None:
    """Adds a calculated point to the sweep: its lines (worst of the corners), the worst bands and values per frequency."""
    from .emc import evaluate_spectrum
    if isinstance(res, str):
        points.append({**p, "error": res})
        return
    n = len(points)
    c0 = next(c for c in res[0]["converters"] if c["op"] is not None)
    lines = np.stack([r["line"][1:] for r in res])
    x, f = lines.max(axis=0), res[0]["f"][1:]
    k = int(np.argmax(np.sqrt((lines ** 2).sum(axis=1))))
    points.append({**p, "f": f, "x": x, "range": c0["op"]["mode"]["row"], "mode": cv.mode_label(c0["op"]["mode"]),
                   "f1_Hz": c0["op"]["f1_Hz"], "M": c0["source"]["M"], "I_rms_A": float(np.sqrt((lines[k] ** 2).sum())),
                   "corner": k, "stable": all(r["stability"]["stable"] for r in res), "converged": all(r["converged"] for r in res),
                   "torque_limited": bool(c0["op"].get("torque_limited")), "pattern_limited": bool(c0["op"].get("pattern_limited"))})
    b = _bins(f, x, width, f_max)
    up = b > worst
    worst[up], who[up] = b[up], n
    for ci, r in enumerate(res):
        i = 0
        for rq in reqs:
            for e in evaluate_spectrum(r["f"][1:], r["line"][1:], rq):
                row = bands[i]
                i += 1
                m = e["margin_dB"] if e["margin_dB"] is not None else 999.0         # nothing in the band
                if row["margin_dB"] is None or m < row["margin_dB"]:
                    row.update(margin_dB=m, value=e["value"], point=n, corner=ci, **{"pass": bool(e["pass"])})


def along_run(project: dict, run_result: dict, s: dict, n_points: int = 40, progress=None) -> dict:
    """Line current along a Performance case (REQ-HARM-035): spectrogram against time and maximum per frequency."""
    from ..thermal.run import profile_from_run
    prof = profile_from_run(run_result)
    t, n, T = prof["t"], prof["n"], prof["T"]
    sel = np.flatnonzero((np.abs(T) > 1) & (n > 1))
    if not len(sel):
        raise ValueError("The case has no instant with the motors pulling or braking")
    pick = sel[np.unique(np.linspace(0, len(sel) - 1, min(n_points, len(sel))).round().astype(int))]
    st = setup(project, s)
    f_max = float(s.get("f_max_Hz") or 10000.0)
    width = float(s.get("bin_Hz") or 10.0)
    rows, times = [], []
    for c, k in enumerate(pick):
        if progress:
            progress(c / len(pick))
        try:
            r = compute_point(project, {**s, "op_input": "motor", "n_rpm": float(n[k]), "T_Nm": float(T[k])}, st)
        except ValueError:
            continue
        rows.append(_bins(r["f"][1:], r["line"][1:], width, f_max))
        times.append(float(t[k]))
    if not rows:
        raise ValueError("No instant of the case could be computed")
    S = np.array(rows)
    k_max = np.argmax(S, axis=0)
    return {"t": np.array(times), "f": np.arange(S.shape[1]) * width, "spectrogram": S, "max": S.max(axis=0),
            "t_max": np.array(times)[k_max], "bin_Hz": width}


# =========================================================================== validation and fitting (HARM-036)
def bands(res: dict, f_res: float | None) -> list[dict]:
    """Characteristic bands of the spectrum: switching frequency and its sidebands (m = 1…3), the 6k·f0 lines and the
    filter resonance."""
    out = []
    c0 = next((c for c in res["converters"] if c["op"] is not None), None)
    if c0 is None:
        return out
    f1 = c0["op"]["f1_Hz"]
    fsw = c0["op"]["mode"].get("f_sw_Hz") or f1 * (c0["op"]["mode"].get("pulses") or 1)
    for m in (1, 2, 3):
        out.append({"name": f"{m}·f_sw ± sidebands", "lo": m * fsw - 7 * f1, "hi": m * fsw + 7 * f1})
    out.append({"name": "6k·f0 (k = 1…4)", "lines": [6 * k * f1 for k in range(1, 5)], "tol": max(f1 * 0.3, 2.0)})
    if f_res:
        out.append({"name": "filter resonance", "lo": f_res / 1.4, "hi": f_res * 1.4})
    return out


def band_rms(f: np.ndarray, x: np.ndarray, b: dict) -> float:
    if "lines" in b:
        m = np.zeros(len(f), bool)
        for fl in b["lines"]:
            m |= np.abs(f - fl) <= b["tol"]
    else:
        m = (f >= b["lo"]) & (f <= b["hi"])
    return float(np.sqrt(np.sum(np.abs(x[m]) ** 2)))


def validation(res: dict, meas_f: np.ndarray, meas_x: np.ndarray, f_res: float | None) -> list[dict]:
    """Error of the model against the measurement per characteristic band (dB of the band RMS)."""
    rows = []
    for b in bands(res, f_res):
        m, x = band_rms(res["f"], res["line"], b), band_rms(meas_f, meas_x, b)
        err = 20 * math.log10(max(m, 1e-9) / max(x, 1e-9)) if x > 0 else None
        rows.append({"band": b["name"], "model_A": m, "measured_A": x, "error_dB": err})
    return rows


FIT_PARAMS = {
    "dead_time": ("Dead time", "converter", "dead_time_us", 0.3, 3.0),
    "leakage": ("Motor leakage inductances", "motor", ("Lsig_s_mH", "Lsig_r_mH"), 0.5, 2.0),
    "esl": ("DC-link stray inductance (ESL)", "dc_link", "ESL_nH", 0.0, 4.0),
    "esr": ("DC-link series resistance (ESR)", "dc_link", "ESR_mohm", 0.0, 4.0),
    "control_bw": ("Control bandwidth", "converter", "control_bw_Hz", 0.3, 3.0),
}


def _apply_fit(project: dict, names: list, x: np.ndarray, base: dict) -> dict:
    import copy
    p = copy.deepcopy(project)
    for name, xi in zip(names, x):
        _, kind, keys, _, _ = FIT_PARAMS[name]
        keys = keys if isinstance(keys, tuple) else (keys,)
        for n in p["architecture"]["nodes"]:
            t = n["type"]
            if (kind == "converter" and t == "traction_inverter") or (kind == "motor" and t == "traction_motor") or \
                    (kind == "dc_link" and t == "dc_link"):
                for k in keys:
                    b = base.get((n["id"], k))
                    if b is None:
                        continue
                    n.setdefault("params", {})[k] = b * xi if b else xi * {"ESL_nH": 50.0, "ESR_mohm": 1.0}.get(k, 1.0)
    return p


def fit(project: dict, s: dict, meas_f: np.ndarray, meas_x: np.ndarray, names: list, band_names: list | None = None,
        max_eval: int = 25) -> dict:
    """Least-squares adjustment of a few uncertain parameters to a measurement on the chosen bands (REQ-HARM-036).
    Multipliers of the present values (or of a typical value when empty), within the bounds of ``FIT_PARAMS``."""
    from scipy.optimize import least_squares
    st = setup(project, s)
    if any(FIT_PARAMS[n][1] == "converter" for n in names) and \
            any((n.get("params") or {}).get("converter_model") for n in project["architecture"]["nodes"]):
        raise ValueError("The converters have a model, whose data are not changed by a fit: use «Edit as own data» in "
                         "the form of the converter first, or fit only the motors and the DC link")
    base: dict = {}
    for n in project["architecture"]["nodes"]:
        prm = {**_defaults(n["type"]), **(n.get("params") or {})}
        if n["type"] == "traction_motor" and not any(prm.get(k) not in (None, "") for k in ("Lsig_s_mH", "Lsig_r_mH")):
            m = cv.MotorCircuit.from_params(prm, st.U_line, "", prm.get("loss_data"))
            prm = {**prm, "Lsig_s_mH": m.Lls * 1e3, "Lsig_r_mH": m.Llr * 1e3}
        for name in names:
            keys = FIT_PARAMS[name][2]
            for k in (keys if isinstance(keys, tuple) else (keys,)):
                if k in prm:
                    base[(n["id"], k)] = cv._f(prm.get(k), 0.0)
    res0 = compute_point(project, s, st)
    bs = [b for b in bands(res0, st.vehicle_input["resonance_Hz"]) if not band_names or b["name"] in band_names]
    meas = np.array([band_rms(meas_f, meas_x, b) for b in bs])
    ok = meas > 0
    if not ok.any():
        raise ValueError("The measurement has nothing in the chosen bands")

    def resid(x):
        p = _apply_fit(project, names, x, base)
        r = compute_point(p, s)
        mod = np.array([band_rms(r["f"], r["line"], b) for b in bs])
        return 20 * np.log10(np.maximum(mod[ok], 1e-9) / meas[ok])

    lo = [FIT_PARAMS[n][3] for n in names]
    hi = [FIT_PARAMS[n][4] for n in names]
    x0 = np.clip(np.ones(len(names)), lo, hi)
    r0 = resid(x0)
    sol = least_squares(resid, x0, bounds=(lo, hi), max_nfev=max_eval, diff_step=0.05)
    fitted = _apply_fit(project, names, sol.x, base)
    vals = {}
    for n in fitted["architecture"]["nodes"]:
        for name in names:
            keys = FIT_PARAMS[name][2]
            for k in (keys if isinstance(keys, tuple) else (keys,)):
                if (n["id"], k) in base:
                    vals[f"{n.get('name') or n['id']} · {k}"] = n["params"].get(k)
    return {"names": names, "factors": sol.x.tolist(), "values": vals,
            "rms_error_dB_before": float(np.sqrt(np.mean(r0 ** 2))),
            "rms_error_dB_after": float(np.sqrt(np.mean(sol.fun ** 2))), "bands": [b["name"] for b in bs],
            "project": fitted}


def _defaults(t: str) -> dict:
    from ..core.library import defaults
    return defaults(t)
