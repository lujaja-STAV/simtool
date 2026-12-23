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
from dataclasses import dataclass

import numpy as np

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
            "out_of_service": list(s.get("out_of_service") or []), "clip": bool(s.get("clip", True))}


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
        mode = spec.mode(spec.motors[0].p * n * sf / 60)
        M_lim = cv.M_LINEAR[mode["modulation"]]
        M_fix = cv.fixed_index(mode)
        try:
            op = cv.operating_point(spec.motors[0], T, n * sf, Udc, M_lim, M_fix)
        except ValueError:
            if ps["op_input"] == "motor" and not ps.get("clip"):
                raise
            lo, hi = 0.0, 1.0                     # envelope beyond the motor model: the most it can give
            for _ in range(40):
                mid = 0.5 * (lo + hi)
                try:
                    cv.operating_point(spec.motors[0], T * mid, n * sf, Udc, M_lim, M_fix)
                    lo = mid
                except ValueError:
                    hi = mid
            if lo <= 1e-3:
                raise
            op = cv.operating_point(spec.motors[0], T * lo, n * sf, Udc, M_lim, M_fix)
            op["torque_limited"] = True
        op["mode"] = spec.mode(op["f1_Hz"])
        out.append(op)
    return out


def _spec_key(spec: cv.ConverterSpec, op: dict) -> str:
    """Two converters with the same data at the same point give the same source (one synthesis)."""
    p = {k: v for k, v in spec.params.items() if k not in ("carrier_group", "car")}
    m = [(x.Rs, x.Rr, x.Lls, x.Llr, x.Lm, x.p, x.U_rated, x.f_base) for x in spec.motors]
    return json.dumps([p, m, round(op["T_Nm"], 6), round(op["n_rpm"], 6)], sort_keys=True, default=str)


def source(spec: cv.ConverterSpec, op: dict, Udc: float, f_max: float, method: str, Udc_t=None) -> dict:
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
    r = cv.synthesise(spec, op, Udc, f_max, Udc_t=Udc_t, ideal=(method == "fast"), mode=mode)
    r["method"] = method
    return r


def _merge(lines: list[tuple[np.ndarray, np.ndarray]], rule: str) -> tuple[np.ndarray, np.ndarray]:
    """Combine contributions (f, complex) by ``rule``: phasor, power or magnitude sum per line."""
    acc: dict[float, complex | float] = {}
    for f, x in lines:
        for fi, xi in zip(f, x):
            k = round(float(fi) / SAME_LINE_HZ) * SAME_LINE_HZ
            if rule == "phasor":
                acc[k] = acc.get(k, 0j) + xi
            elif rule == "power":
                acc[k] = acc.get(k, 0.0) + abs(xi) ** 2
            else:
                acc[k] = acc.get(k, 0.0) + abs(xi)
    fs = np.array(sorted(acc))
    if rule == "power":
        return fs, np.sqrt(np.array([acc[k] for k in fs], float))
    return fs, np.array([acc[k] for k in fs])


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
    acc: dict[float, list] = {}
    for f, x in lines:
        for fi, xi in zip(f, x):
            acc.setdefault(round(float(fi) / SAME_LINE_HZ) * SAME_LINE_HZ, []).append(abs(xi))
    fs = np.array(sorted(acc))
    ks = np.array([k_i(m, confidence) / m for m in range(1, len(lines) + 1)])
    return fs, np.array([float(np.max(ks[:len(acc[k])] * np.cumsum(sorted(acc[k], reverse=True)))) for k in fs])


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


def compute_point(project: dict, s: dict, st: Setup | None = None) -> dict:
    """Line current of the vehicle at one operating point with every converter on its own."""
    st = st or setup(project, s)
    ps = point_settings(s)
    f_max = float(s.get("f_max_Hz") or 10000.0)
    method = s.get("method") or "hifi"
    R_t = float(s.get("R_term_ohm") or 0) if s.get("termination") == "rl" else 0.0
    L_t = float(s.get("L_term_mH") or 0) * 1e-3 if s.get("termination") == "rl" else 0.0
    circ = st.circuit
    Udc = float(s.get("U_line_V") or st.U_line)
    ops = converter_points(project, st, ps, Udc)
    # DC operating voltage of each converter: line voltage minus the DC drop of the currents of all converters
    I0 = np.array([0.0 if op is None else op["P_el_W"] * max(len(sp.motors), 1) / Udc for op, sp in zip(ops, st.specs)])
    Z0 = circ.injection([0.0], R_t, L_t)["Zc"][0].real if circ.converters else np.zeros((0, 0))
    U_dc = Udc - Z0 @ I0 if len(I0) else np.array([])
    # sources
    cache: dict[str, dict] = {}
    srcs: list[dict | None] = []
    for k, (spec, op) in enumerate(zip(st.specs, ops)):
        if op is None:
            srcs.append(None)
            continue
        key = _spec_key(spec, op) + f"|{round(float(U_dc[k]), 1)}"
        if key not in cache or str(spec.get("carrier_group") or ""):
            cache[key] = source(spec, op, float(U_dc[k]), f_max, method)
        srcs.append(cache[key])
    # converters as passive elements (REQ-HARM-033)
    yconv = {}
    hb = bool(s.get("interaction")) and method == "hifi"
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
        srcs, iters, converged = _interaction(st, ops, srcs, injs, live, U_dc, f_max, method)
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
                 tol: float = 0.01, max_iter: int = 40) -> tuple[list, int, bool]:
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
                memo[key] = source(st.specs[k], ops[k], float(U_dc[k]), f_max, method, Udc_t=_ripple(float(U_dc[k]), fs, vs))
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


def envelope(project: dict, s: dict, n_speeds: int = 12, progress=None) -> dict:
    """Worst case per frequency over the traction and braking envelope: speeds from standstill to the maximum,
    full and half effort, motoring and braking, and both sides of every modulation change."""
    st = setup(project, s)
    f_max = float(s.get("f_max_Hz") or 10000.0)
    width = float(s.get("bin_Hz") or 10.0)
    spec0 = st.specs[0] if st.specs else None
    if spec0 is None:
        raise ValueError("The architecture has no motor converter connected to the pantograph")
    mid = getattr(spec0.motors[0], "id", None)
    from ..vehicle.motor import envelopes
    g = Graph.from_architecture(project.get("architecture"))
    n_max = envelopes(g.nodes[mid]["params"] if mid in g.nodes else {})["traction"].n_max
    ratio, D = st.gear.get(mid, (6.5, 0.64))
    v_max = n_max * cv.RPM / ratio * (D / 2) * 3.6
    speeds = list(np.linspace(v_max * 0.04, v_max * 0.98, n_speeds))
    for r in cv.parse_table(spec0.table):                       # both sides of every modulation change
        if r["f0_to_Hz"]:
            for df in (-max(r["hyst_Hz"], 0.5), max(r["hyst_Hz"], 0.5)):
                n = (r["f0_to_Hz"] + df) * 60 / spec0.motors[0].p
                speeds.append(n * cv.RPM / ratio * (D / 2) * 3.6)
    speeds = sorted(v for v in speeds if 0 < v < v_max)
    efforts = [100.0, 50.0, -100.0, -50.0]
    worst = np.zeros(int(math.ceil(f_max / width)) + 1)
    who = np.full(len(worst), -1)
    points = []
    total = len(speeds) * len(efforts)
    for i, v in enumerate(speeds):
        for j, e in enumerate(efforts):
            if progress:
                progress(len(points) / total)
            try:
                r = compute_point(project, {**s, "op_input": "vehicle", "speed_kmh": v, "effort_pct": e}, st)
            except ValueError as exc:
                points.append({"speed_kmh": v, "effort_pct": e, "error": str(exc)})
                continue
            b = _bins(r["f"][1:], r["line"][1:], width, f_max)
            better = b > worst
            worst = np.where(better, b, worst)
            who = np.where(better, len(points), who)
            points.append({"speed_kmh": v, "effort_pct": e, "I_rms_A": float(np.sqrt(np.sum(r["line"][1:] ** 2))),
                           "stable": r["stability"]["stable"]})
    fb = np.arange(len(worst)) * width
    return {"f": fb, "worst": worst, "point": who, "points": points, "bin_Hz": width}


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
