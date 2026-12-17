"""Running a route: one simulation case (REQ-PERF-003…019).

Method
------
The route is split into **sections between consecutive stops** (stations, and
traffic lights and crossings where the case stops at them, REQ-PERF-037); the vehicle starts and ends every section at standstill, so
each one is solved on its own distance mesh (step dx):

1. Speed envelope: track limits, the mode limit, the motors' maximum speed;
   zero at both stops.
2. Forward pass: v² grows by 2·a·dx with
       a = min(a_max, (k·F_trac(v) − R(v) − F_grade − F_curve) / m_eq),
   the increase of a limited by the jerk limit (Δa ≤ j·Δt). F_trac is the sum
   of the available motors, each limited by the adhesion of its axle, and
   limited by the line current: P_line = P_wheel/η + P_aux ≤ I_max·U_traction.
   When coasting, F_trac = 0 from the coasting point onwards.
3. Backward pass from the next stop with the braking deceleration
       b = min(d_brake, (F_el,max + F_friction,max + R + F_grade) / m_eq),
   also jerk limited (the deceleration builds up and fades out gradually).
4. The speed profile is the minimum of both passes. The effort at the wheel
   follows from the equation of motion on every step and is split into
   traction, electric brake (regenerative to the line and/or rheostatic to
   the resistor) and friction brake.

Driving strategies: *all-out* (minimum time) or *scheduled*: the vehicle aims at the absolute timetable
(arrival times from the start of the route, REQ-PERF-032). The target running time of a section is the scheduled
arrival at its end minus the actual departure (so a delay is recovered by the next sections); without a target of its
own, the time to the next stop with a target is shared among the sections in between. Each section meets its target
either by **coasting** from a point (bisection on the coasting point) or by **reduced effort** (bisection on the
traction fraction). If even all-out is too slow, the delay is reported.

Brake blending when a motor converter is out:
*electric_priority* — the remaining motors brake as much as they can and the
friction brake supplies the rest; *friction_substitutes* — the remaining
motors keep their normal share and the friction brake supplies exactly what
the failed motors would have given.

Approximation: the jerk limit is applied at the start and the end of each
acceleration and braking phase; the step between traction and braking where
both passes meet is not smoothed.
"""
from __future__ import annotations

import math

import numpy as np

from ..vehicle.model import KMH, Capability, towed_masses
from ..vehicle.motor import WHEEL_CHOICES, wheel_state
from .track import dwell, effective_stops

DEFAULT_CASE = {
    "id": "C-01", "name": "All-out AW2", "track": None, "load": "AW2", "mode": "normal",
    "adhesion_traction": 0.30, "adhesion_brake": 0.25,
    "driving": "all_out", "scheduled_strategy": "coasting",
    "braking": "regenerative", "regen_fraction": 1.0, "blending": "electric_priority",
    "U_traction_V": 750, "U_regen_V": 800, "U_rheostatic_V": 750,
    "I_catenary_max_A": 0, "I_pantograph_max_A": 0, "vehicles": 1,
    "towed_static_t": 0.0, "towed_dynamic_t": "",
    "a_max_mps2": 1.2, "decel_mps2": 1.0, "jerk_mps3": 0.8,
    "aux_mode": "constant", "aux_P_kW": 40, "aux_k": 0.0, "dx_m": 2.0,
    "stop_traffic_lights": True, "stop_crossings": True, "from_station": "", "to_station": "",
    "thermal_repeat": "", "thermal_cycles": "", "thermal_duration_h": "",
    "energy_strategy": "", "no_catenary_km": "", "line_voltage_km": "", "power_source": "hybrid",
    "time_supplement_pct": 5.0, "coast_to_kmh": 70.0, "wheels": "half",
}

CASE_FIELDS = {
    "load": "Load case", "mode": "Mode", "track": "Route", "adhesion_traction": "Adhesion in traction μ",
    "adhesion_brake": "Adhesion in braking μ", "driving": "Driving", "scheduled_strategy": "Scheduled strategy",
    "braking": "Electric brake", "regen_fraction": "Regenerated share of the electric brake (p.u.)",
    "blending": "Brake blending with a motor converter out", "U_traction_V": "Line voltage in traction (V)",
    "U_regen_V": "Line voltage in regenerative braking (V)", "U_rheostatic_V": "Line voltage in rheostatic braking (V)",
    "I_catenary_max_A": "Catenary current limit of the train in traction (A, 0 = none)",
    "vehicles": "Vehicles in multiple traction",
    "towed_static_t": "Towed static mass (t)", "towed_dynamic_t": "Towed dynamic mass (t, empty = static)",
    "I_pantograph_max_A": "Pantograph current limit (A, 0 = from the pantograph)",
    "a_max_mps2": "Acceleration limit (m/s²)", "decel_mps2": "Braking deceleration (m/s²)", "jerk_mps3": "Jerk limit (m/s³)",
    "aux_mode": "Auxiliary consumption", "aux_P_kW": "Auxiliary power per vehicle (kW)",
    "aux_k": "Variable auxiliaries: kW per kW at the wheel", "dx_m": "Calculation step (m)",
    "stop_traffic_lights": "Stop at traffic lights", "stop_crossings": "Stop at crossings",
    "from_station": "From (station)", "to_station": "To (station)",
    "thermal_repeat": "Thermal repetition", "thermal_cycles": "Thermal cycles", "thermal_duration_h": "Thermal duration (h)",
    "energy_strategy": "Energy strategy (state machine)", "no_catenary_km": "Sections without catenary (km, e.g. 8-14; 20-21)",
    "line_voltage_km": "Line voltage by section (km: V, e.g. 0-8: 750; 8-14: 600)",
    "power_source": "Power source condition",
    "time_supplement_pct": "Running-time supplement (%, UIC 451-1)",
    "coast_to_kmh": "Coast down to (km/h), then brake",
    "wheels": "Wheels",
}
CHOICES = {
    "driving": [["all_out", "All-out"], ["all_out_coast", "All-out, coasting before braking"], ["scheduled", "Scheduled"],
                ["supplement", "Running-time supplement (energy-efficient)"]],          # REQ-PERF-078
    "scheduled_strategy": [["coasting", "Coasting"], ["reduced_effort", "Reduced effort"],
                           ["energy_optimal", "Energy-optimal"]],
    "braking": [["regenerative", "Regenerative"], ["rheostatic", "Rheostatic"]],
    "blending": [["electric_priority", "Electric priority"], ["friction_substitutes", "Friction substitutes the failed motors"]],
    "aux_mode": [["constant", "Constant power"], ["variable", "Variable with wheel power"]],
    "thermal_repeat": [["", "one time (default)"], ["once", "one time"], ["cycles", "N cycles"],
                       ["duration", "up to a duration"], ["steady", "up to steady state"]],
    # REQ-PERF-065: which sources feed the train in the case (not a vehicle mode)
    "power_source": [["hybrid", "Hybrid (energy strategy)"], ["electric", "Electric (line only)"],
                     ["ess", "ESS (batteries only)"], ["diesel", "Diesel (gensets only)"]],
    "wheels": WHEEL_CHOICES,                                                             # REQ-PERF-096
}


def case_settings(case: dict) -> dict:
    c = {**DEFAULT_CASE, **{k: v for k, v in (case or {}).items() if v not in (None, "")}}
    for k, v in DEFAULT_CASE.items():
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            try:
                c[k] = float(c[k])
            except (TypeError, ValueError):
                raise ValueError(f"{CASE_FIELDS.get(k, k)}: «{c[k]}» is not a number") from None
    n = c["vehicles"]
    if n < 1 or n != int(n):
        raise ValueError(f"{CASE_FIELDS['vehicles']}: «{case.get('vehicles')}» must be a whole number of 1 or more")
    c["vehicles"] = int(n)
    c["towed_static_t"], td = towed_masses(c["towed_static_t"], c["towed_dynamic_t"])     # REQ-PERF-064
    c["towed_dynamic_t"] = td
    c["power_source"] = str(c["power_source"]).strip().lower()                                       # REQ-PERF-065
    if c["power_source"] not in dict(CHOICES["power_source"]):
        raise ValueError(f"{CASE_FIELDS['power_source']}: «{case.get('power_source')}» is not known "
                         "(Hybrid, Electric, ESS or Diesel)")
    c["wheels"] = wheel_state(c["wheels"])                                                           # REQ-PERF-096
    if c["driving"] == "all_out_coast":                                                              # REQ-PERF-091
        if not c["coast_to_kmh"] > 0:
            raise ValueError(f"{CASE_FIELDS['coast_to_kmh']}: «{c['coast_to_kmh']:g}» must be above 0")
    for k in ("stop_traffic_lights", "stop_crossings"):           # REQ-PERF-037: absent (older projects) = checked
        v = c[k]
        c[k] = (v.strip().lower() not in ("false", "no", "0", "off")) if isinstance(v, str) else bool(v)
    return c


class _Tables:
    """Capability curves tabulated on a uniform speed grid (fast scalar lookups in the passes)."""

    def __init__(self, cap: Capability, c: dict, k: float):
        self.dv = 0.05
        vmax = max(cap.v_max, 1.0) + 1.0
        self.v = np.arange(0.0, vmax + self.dv, self.dv)
        v = self.v
        eta_t = cap.eta_traction
        ka = cap.aux_factor(c["U_traction_V"]) if cap.line_ok else 1.0   # REQ-PERF-104: auxiliaries at the line voltage
        P0 = c["aux_P_kW"] * 1e3 * ka
        kk = (c["aux_k"] if c["aux_mode"] == "variable" else 0.0) * ka
        self.P0, self.kk = P0, kk
        self.I_lim = _current_limit(cap, c)
        F0 = cap.traction(v) * k
        F0_line = cap.traction(v, c["U_traction_V"]) * k if cap.line_ok else F0      # REQ-VEH-100: at the line voltage
        self.P_src = source_power(cap, c)                         # REQ-PERF-065: what the sources give at the DC link
        self.P_src_nl = source_power(cap, c, line=False)          # REQ-PERF-067: inside a section without catenary

        def limited(P_src, F):
            if not math.isfinite(P_src):
                return F
            P_w = max(P_src - P0, 0.0) / (1 / eta_t + kk)
            return np.minimum(F, P_w / np.maximum(v, 1e-3))
        self.F_trac, self.F_trac_nl = limited(self.P_src, F0_line), limited(self.P_src_nl, F0)
        E = self.electric_capacity(cap, c, v)
        self.E_cap = E
        self.B_cap = E + cap.friction_capacity(E)
        E = self.electric_capacity(cap, c, v, line=False)
        self.E_cap_nl = E
        self.B_cap_nl = E + cap.friction_capacity(E)

    @staticmethod
    def electric_capacity(cap: Capability, c: dict, v, line: bool = True):
        v = np.asarray(v, float)
        eta_b = cap.eta_brake
        vv = np.maximum(v, 1e-3)
        if c["braking"] == "rheostatic":
            E = cap.electric_brake(v, rheostatic_only=True)
            # REQ-PERF-104: the chopper curve applies while the line is receptive; here the chopper keeps its rating
            return np.minimum(E, cap.P_chopper / (vv * eta_b)) if cap.P_chopper > 0 else E * 0
        E = cap.electric_brake(v)
        r = min(max(c["regen_fraction"], 0.0), 1.0)
        line_max = regen_sink(cap, c, aux_power(cap, c), line)
        P_ch = cap.chopper_max(c["U_regen_V"]) if line else cap.P_chopper                # REQ-PERF-104
        P_dc_max = line_max + P_ch if cap.P_chopper > 0 else line_max
        if r < 1 and cap.P_chopper <= 0:                  # nowhere to send the rheostatic share
            P_dc_max = min(P_dc_max, line_max)
        return np.minimum(E, P_dc_max / (vv * eta_b))

    def at(self, arr, v: float) -> float:
        i = v / self.dv
        j = int(i)
        if j >= len(arr) - 1:
            return float(arr[-1])
        f = i - j
        return float(arr[j] * (1 - f) + arr[j + 1] * f)


def aux_power(cap: Capability, c: dict) -> float:
    """Constant auxiliary power of one vehicle (W) at the line voltage in traction of the case (REQ-PERF-104)."""
    return c["aux_P_kW"] * 1e3 * (cap.aux_factor(c["U_traction_V"]) if cap.line_ok else 1.0)


def source_power(cap: Capability, c: dict, line: bool = True) -> float:
    """Power the sources of the condition of the case can give at the DC link (W; REQ-PERF-065): the line (current
    limit × voltage in traction, no limit without a current limit), the batteries through their ESC and the gensets in
    their highest notch. Infinite when nothing limits it. ``line=False``: inside a section without catenary."""
    I_lim = _current_limit(cap, c)
    P_line = (I_lim * c["U_traction_V"] if I_lim > 0 else math.inf) if cap.line_ok and line else 0.0
    return P_line + cap.P_ess + cap.P_diesel


def regen_sink(cap: Capability, c: dict, P_aux, line: bool = True) -> float:
    """Braking power the sources of the condition can take at the DC link (W; REQ-PERF-065): the line (receptive; its
    current limit × voltage in regeneration plus the auxiliaries) and the batteries; never the diesel. ``line=False``:
    inside a section without catenary."""
    I_lim = _current_limit(cap, c, regen=True)       # REQ-PERF-092: only the pantographs limit the regeneration
    P_line = 0.0
    if cap.line_ok and line:                         # REQ-PERF-104: and the brake curve of the line voltage diagram
        P_line = min(I_lim * c["U_regen_V"] if I_lim > 0 else math.inf, cap.brake_line_max(c["U_regen_V"])) + P_aux
    return P_line + cap.P_ess_in


def no_line_sections(track: dict, c: dict) -> list[tuple[float, float]]:
    """Sections without catenary of a run (m, REQ-PERF-067): those of the route and those of the case (km)."""
    from ..strategy.engine import no_catenary
    out = [(float(a), float(b)) for a, b in (track.get("no_catenary") or [])]
    out += [(a * 1000.0, b * 1000.0) for a, b in no_catenary(c.get("no_catenary_km"))]
    return sorted(out)


def _no_line_mask(x, gaps) -> np.ndarray:
    x = np.asarray(x, float)
    m = np.zeros(x.shape, bool)
    for a, b in gaps:
        m |= (x >= a) & (x < b)
    return m


def _current_limit(cap: Capability, c: dict, regen: bool = False) -> float:
    """Line current limit of one vehicle (A, 0 = none). In traction: its pantographs and its share of the catenary
    current limit of the train. In regeneration (``regen``): only its pantographs (REQ-PERF-092)."""
    lims = []
    I_p = c["I_pantograph_max_A"] or cap.I_pant
    if I_p > 0 and cap.n_pant > 0:
        lims.append(I_p * cap.n_pant)
    if c["I_catenary_max_A"] > 0 and not regen:                     # limit of the whole train, shared by its vehicles (REQ-PERF-056)
        lims.append(c["I_catenary_max_A"] / max(int(c.get("vehicles") or 1), 1))
    return min(lims) if lims else 0.0


def _section(cap: Capability, track: dict, xa: float, xb: float, c: dict, tab: _Tables, x_coast: float | None,
             v_cap: float | None = None, band_out: list | None = None):
    n = max(int(math.ceil((xb - xa) / c["dx_m"])), 2) + 1
    x = np.linspace(xa, xb, n)
    dx = float(x[1] - x[0])
    xm = (x[1:] + x[:-1]) / 2
    pw = lambda rows, d: _piecewise(xm, rows, d)
    grad, rad = pw(track.get("gradients") or [], 0.0), pw(track.get("curves") or [], 0.0)
    vlim = np.minimum(pw(track.get("speed_limits") or [], np.inf), cap.v_max * KMH) / KMH
    Fs = (cap.grade_force(grad) + cap.curve_force(rad)).tolist()
    vlim_pt = np.concatenate([[0.0], np.minimum(vlim[:-1], vlim[1:]), [0.0]])
    if v_cap is not None:                                    # cruising speed of the energy-efficient driving (REQ-PERF-078)
        vlim_pt = np.minimum(vlim_pt, v_cap)
    vlim_pt = vlim_pt.tolist()
    nl = _no_line_mask(xm, track.get("_no_line") or []).tolist()          # REQ-PERF-067
    meq, amax, j, d = cap.m_eq, c["a_max_mps2"], max(c["jerk_mps3"], 1e-3), max(c["decel_mps2"], 0.05)
    A, B, C = cap.A, cap.B, cap.C
    res = lambda v: A + B * v * KMH + C * (v * KMH) ** 2
    vf = [0.0] * n
    a_prev = 0.0
    if band_out is not None:
        band_out[:] = [False] * (n - 1)
    for i in range(n - 1):
        v = vf[i]
        dt = dx / max(v, math.sqrt(dx * 0.5))
        if x_coast is not None and x[i] >= x_coast:
            a = (-res(v) - Fs[i]) / meq
        else:
            a = min(amax, (tab.at(tab.F_trac_nl if nl[i] else tab.F_trac, v) - res(v) - Fs[i]) / meq)
            a = min(a, max(a_prev, 0.0) + j * dt)
        v2 = v * v + 2 * a * dx
        vn = math.sqrt(v2) if v2 > 0 else 0.0
        if vn > vlim_pt[i + 1]:
            vn = vlim_pt[i + 1]
        if vn <= 1e-6 and i < n - 2:
            return None                                   # cannot move on (gradient too steep / coasting stopped)
        a_prev = (vn * vn - v * v) / (2 * dx)
        vf[i + 1] = vn
    vb = vf[:]
    vb[-1] = 0.0
    b_prev = 0.0
    # REQ-PERF-091: all-out, coasting before braking: above coast_to the curve behind each braking is the coasting curve
    coast_to = (c["coast_to_kmh"] / KMH if c["driving"] == "all_out_coast" and x_coast is None and v_cap is None
                else None)
    for i in range(n - 2, -1, -1):
        v = vb[i + 1]
        dt = dx / max(v, math.sqrt(dx * 0.5))
        b_coast = (res(v) + Fs[i]) / meq if coast_to is not None and v >= coast_to - 1e-9 else 0.0
        coasting = b_coast >= COAST_MIN_DECEL           # where coasting does not slow the vehicle, normal braking
        if coasting:
            b = b_coast
        else:
            cap_b = (tab.at(tab.B_cap_nl if nl[i] else tab.B_cap, v) + res(v) + Fs[i]) / meq
            b = min(d, cap_b, b_prev + j * dt)
            if b <= 0.01:
                b = min(0.01 + j * dt, max(cap_b, 0.01))
        vv = math.sqrt(v * v + 2 * b * dx)
        if vv < vb[i]:
            b_prev = b
            vb[i] = vv
            if coasting and band_out is not None:
                band_out[i] = True
        else:
            # the braking curve meets the profile: the next braking ramp (further back) starts from the deceleration
            # the profile already has here, never from 0, so a braking curve that runs along a decelerating
            # profile (coasting uphill) joins it once instead of crossing it again and again (REQ-PERF-031)
            b_prev = max(0.0, (vb[i] * vb[i] - v * v) / (2 * dx))
    return x, np.array(vb), grad, rad, vlim, np.array(Fs)


#: below this coasting deceleration (m/s², downhill) the vehicle brakes normally instead of coasting (REQ-PERF-091)
COAST_MIN_DECEL = 0.02


def _piecewise(x: np.ndarray, rows, default: float) -> np.ndarray:
    out = np.full_like(x, default, dtype=float)
    for x0, x1, v in rows:
        out[(x >= x0) & (x < x1)] = v
    return out


def _time(x, v):
    vm = (v[1:] + v[:-1]) / 2
    return float(np.sum(np.diff(x) / np.maximum(vm, 1e-6)))


def _solve_section(cap, track, xa, xb, c, sched, tabs):
    """Profile of one section and the parameter used (traction fraction or coasting point)."""
    full = _section(cap, track, xa, xb, {**c, "driving": "all_out"} if c["driving"] == "all_out_coast" else c, tabs(1.0), None)
    if full is None:
        gap = next(((a, b) for a, b in track.get("_no_line") or [] if a < xb and b > xa), None)
        why = (f"; there is no catenary from {gap[0]:.0f} m to {gap[1]:.0f} m and the condition {c['power_source']} has no "
               "other source that can move it there") if gap else ""
        raise ValueError(f"The vehicle cannot run from {xa:.0f} m to {xb:.0f} m "
                         f"(gradient too steep for this load, mode and adhesion, or not enough power from the sources{why})")
    T0 = _time(full[0], full[1])
    info = {"k": 1.0, "coast_from_m": None, "T_all_out_s": T0, "v_cap_kmh": None}
    if c["driving"] == "all_out_coast":                                                    # REQ-PERF-091
        return _band_section(cap, track, xa, xb, c, tabs(1.0), full, info)
    if c["driving"] not in ("scheduled", "supplement") or not sched or T0 >= sched - 0.2:
        return full, info
    if c["driving"] == "supplement" or c["scheduled_strategy"] == "energy_optimal":        # REQ-PERF-078
        best, xc, vc = _optimal_section(cap, track, xa, xb, c, tabs, sched, full)
        info.update(coast_from_m=xc, v_cap_kmh=None if vc is None else vc * KMH)
        return best, info
    lo, hi, best = 0.0, 1.0, full
    for _ in range(22):
        p = (lo + hi) / 2
        if c["scheduled_strategy"] == "reduced_effort":
            r = _section(cap, track, xa, xb, c, tabs(max(p, 0.02)), None)
        else:
            r = _section(cap, track, xa, xb, c, tabs(1.0), xa + p * (xb - xa))
        T = _time(r[0], r[1]) if r is not None else math.inf
        if abs(T - sched) < 0.2:
            hi, best = p, r
            break
        if T > sched:
            lo = p
        else:
            hi, best = p, r
    if c["scheduled_strategy"] == "reduced_effort":
        info["k"] = max(hi, 0.02)
    else:
        info["coast_from_m"] = xa + hi * (xb - xa)
    return best, info


def _band_section(cap, track, xa, xb, c, tab, ref, info):
    """All-out, coasting before braking (REQ-PERF-091): the profile against the all-out one ``ref``: the all-out time,
    the share of the distance coasted and the energy saved (estimated as in REQ-PERF-078)."""
    flags: list = []
    prof = _section(cap, track, xa, xb, c, tab, None, None, flags)
    if prof is None:                                     # the forward pass is the all-out one: cannot happen; be safe
        return ref, info
    x = prof[0]
    coast = np.array(flags, dtype=bool)
    dxs = np.diff(x)
    E_ref = section_energy(cap, c, tab, ref[0], ref[1], ref[5])
    E_band = section_energy(cap, c, tab, prof[0], prof[1], prof[5])
    info.update(coast_share=float(dxs[coast].sum() / max(xb - xa, 1e-9)), E_saved_kWh=float((E_ref - E_band) / 3.6e6),
                ks=np.where(coast, 0.0, 1.0))                     # no traction at all while coasting
    return prof, info


# ------------------------------------------------------------------ energy-efficient driving (REQ-PERF-078, UIC 451-1)
N_CAPS = 8
N_COAST = 8


def section_energy(cap: Capability, c: dict, tab: _Tables, x, v, Fs) -> float:
    """Net energy of the sources in one section (J), the same model as the run (without the line limits): traction at
    the wheel over the chain efficiency, the regenerated part of the electric brake back, the auxiliaries over the time."""
    x, v, Fs = np.asarray(x), np.asarray(v), np.asarray(Fs)
    dx = np.diff(x)
    vm = (v[1:] + v[:-1]) / 2
    dt = dx / np.maximum(vm, 1e-6)
    a = (v[1:] ** 2 - v[:-1] ** 2) / (2 * dx)
    F = cap.m_eq * a + cap.resistance(vm) + Fs
    Ft = np.clip(F, 0, None)
    Fe = np.minimum(np.clip(-F, 0, None), np.interp(vm, tab.v, tab.E_cap))
    r = min(max(c["regen_fraction"], 0.0), 1.0) if c["braking"] == "regenerative" else 0.0
    if c["braking"] == "regenerative" and cap.P_chopper <= 0:
        r = 1.0
    P_aux = tab.P0 + tab.kk * (Ft + Fe) * vm
    return float(np.sum(Ft * dx) / cap.eta_traction - r * np.sum(Fe * dx) * cap.eta_brake + np.sum(P_aux * dt))


def _candidates(cap, track, xa, xb, c, tabs, full):
    """Profiles of a section driven accelerate → cruise at a speed cap → coast → brake: (time, energy, cap, coast, profile)."""
    tab = tabs(1.0)
    vmax = float(np.max(full[1]))
    out = []
    for vc in np.linspace(vmax, max(0.35 * vmax, 2.0), N_CAPS):
        cap_v = None if vc >= vmax - 1e-6 else float(vc)
        for xc in [None] + list(np.linspace(xa + 0.3 * (xb - xa), xb, N_COAST, endpoint=False)):
            r = _section(cap, track, xa, xb, c, tab, xc, cap_v)
            if r is None:
                continue
            out.append((_time(r[0], r[1]), section_energy(cap, c, tab, r[0], r[1], r[5]), cap_v, xc, r))
    return out


def _hull(points):
    """Lower convex hull of (time, energy), energy decreasing with time: the efficient points of a section."""
    pts = sorted({(round(t, 3), e) for t, e, *_ in points})
    front = []
    for t, e in pts:                                   # Pareto front: more time must save energy
        if not front or e < front[-1][1] - 1e-6:
            front.append((t, e))
    hull = []
    for p in front:
        while len(hull) >= 2:
            (t1, e1), (t2, e2) = hull[-2], hull[-1]
            if (e2 - e1) * (p[0] - t1) >= (p[1] - e1) * (t2 - t1):       # hull[-1] above the chord: drop it
                hull.pop()
            else:
                break
        hull.append(p)
    return hull


def allocate(hulls: list[list[tuple]], budget: float) -> list[float]:
    """Section times that spend ``budget`` seconds over the all-out times where they save most energy: the segments of
    the convex energy–time curves taken in order of saving per second (equal marginal saving)."""
    times = [h[0][0] for h in hulls]
    segs = []
    for i, h in enumerate(hulls):
        for (t1, e1), (t2, e2) in zip(h, h[1:]):
            segs.append(((e1 - e2) / max(t2 - t1, 1e-9), i, t2 - t1))
    left = budget
    for _, i, dt in sorted(segs, key=lambda s: -s[0]):
        if left <= 1e-9:
            break
        use = min(dt, left)
        times[i] += use
        left -= use
    return times


def _optimal_section(cap, track, xa, xb, c, tabs, target, full, cands=None):
    """Profile of a section that takes ``target`` seconds with the least energy: for each speed cap the coasting point
    that meets the time (bisection), the cheapest of them."""
    tab = tabs(1.0)
    vmax = float(np.max(full[1]))
    best = (math.inf, full, None, None)
    for vc in np.linspace(vmax, max(0.35 * vmax, 2.0), N_CAPS):
        cap_v = None if vc >= vmax - 1e-6 else float(vc)
        r0 = _section(cap, track, xa, xb, c, tab, None, cap_v)
        if r0 is None:
            continue
        T0 = _time(r0[0], r0[1])
        if T0 > target + 0.2:
            continue                                    # this cap alone is already too slow
        lo, hi, pick, xc_pick = 0.0, 1.0, r0, None
        if T0 < target - 0.2:
            for _ in range(18):
                p = (lo + hi) / 2
                xc = xa + p * (xb - xa)
                r = _section(cap, track, xa, xb, c, tab, xc, cap_v)
                T = _time(r[0], r[1]) if r is not None else math.inf
                if T > target:
                    lo = p
                else:
                    hi, pick, xc_pick = p, r, xc
                if abs(T - target) < 0.2:
                    break
        E = section_energy(cap, c, tab, pick[0], pick[1], pick[5])
        if E < best[0]:
            best = (E, pick, xc_pick, cap_v)
    return best[1], best[2], best[3]


def simulate(cap: Capability, track: dict, case: dict) -> dict:
    """Simulation of one vehicle; with several vehicles coupled (REQ-PERF-056) the result is scaled to the train."""
    res = _simulate(cap, track, case)
    n = case_settings(case)["vehicles"]
    return scale_train(res, n) if n > 1 else res


#: series and summary values of a result that are of the whole train (n times those of one vehicle, REQ-PERF-056)
TRAIN_SERIES = ("F", "F_trac", "F_el", "F_regen", "F_rheo", "F_fric", "P_line", "I_line", "F_res", "F_grad", "P_aux",
                "P_wheel", "P_rheo", "P_sources")
TRAIN_SUMMARY = ("E_wheel_traction_kWh", "E_regenerated_kWh", "E_rheostatic_kWh", "E_friction_kWh", "E_aux_kWh",
                 "E_line_in_kWh", "E_line_out_kWh", "E_line_net_kWh", "kWh_per_km", "P_line_max_kW", "P_line_min_kW",
                 "E_sources_in_kWh", "E_sources_out_kWh", "P_sources_kW", "P_ess_kW", "P_diesel_kW",
                 "I_line_max_A", "I_line_min_A", "I_limit_A", "I_limit_regen_A", "F_rms_kN", "mass_t", "mass_eq_t", "towed_static_t", "towed_dynamic_t",
                 "n_motors_traction", "E_coast_saved_kWh",
                 "n_motors")


def _balance(cap: Capability, E: dict) -> dict:
    """Energy balance of the run (REQ-PERF-080), kWh: what enters (sources) and where it goes. The losses of the
    traction chain are split over the motor converter, the motor and the gearbox with the efficiencies of the
    components of the architecture in the mode of the run."""
    from .energy import chain_split
    st, sb = chain_split([d for d, _ in cap.drives_tr] or [d for d, _ in cap.drives_all], traction=True), \
        chain_split([d for d, _ in cap.drives_rg + cap.drives_rh] or [d for d, _ in cap.drives_all], traction=False)
    k = 1 / 3.6e6
    loss = {c: (E["loss_t"] * st[c] + E["loss_b"] * sb[c]) * k for c in ("converter", "motor", "gearbox")}
    out = {"line_in": E["line_in"] * k, "other_in": max(E["src_in"] - E["line_in"], 0.0) * k,
           "line_out": E["line_out"] * k, "other_out": max(E["src_out"] - E["line_out"], 0.0) * k,
           "aux": E["aux"] * k, "loss_converter": loss["converter"], "loss_motor": loss["motor"],
           "loss_gearbox": loss["gearbox"], "rheostat": E["rheo"] * k, "friction": E["fric"] * k,
           "resistance": E["res"] * k, "gradient": E["grad"] * k,
           "wheel_traction": E["trac"] * k, "wheel_brake": E["wheel_brake"] * k}
    ins = out["line_in"] + out["other_in"]
    outs = sum(out[x] for x in ("line_out", "other_out", "aux", "loss_converter", "loss_motor", "loss_gearbox",
                                "rheostat", "friction", "resistance", "gradient"))
    out["residual"] = ins - outs
    return out


def scale_train(res: dict, n: int) -> dict:
    """Result of one vehicle → result of n identical vehicles in multiple traction: same motion, efforts, powers,
    currents and energies n times; the pantograph current is the same (each vehicle has its own pantographs)."""
    out = dict(res)
    for k in TRAIN_SERIES:
        if k in out:
            out[k] = np.asarray(out[k]) * n
    s = dict(out["summary"])
    for k in TRAIN_SUMMARY:
        if s.get(k) is not None:
            s[k] = s[k] * n
    if isinstance(s.get("energy_balance"), dict):
        s["energy_balance"] = {k: v * n for k, v in s["energy_balance"].items()}
    s["vehicles"] = n
    out["summary"] = s
    return out


def _simulate(cap: Capability, track: dict, case: dict) -> dict:
    c = case_settings(case)
    cache = {}

    def tabs(k):
        k = round(k, 4)
        if k not in cache:
            cache[k] = _Tables(cap, c, k)
        return cache[k]

    stops = effective_stops(track, c["stop_traffic_lights"], c["stop_crossings"])   # REQ-PERF-037
    gaps = no_line_sections(track, c) if cap.line_ok else []                        # REQ-PERF-067
    track = {**track, "stops": stops, "_no_line": gaps}
    X, V, T, GR, VL, FS, KS = [], [], [], [], [], [], []
    sections, t0 = [], 0.0
    all_out = {}

    def t_all_out(j):
        """All-out running time of section j (between stop j and j+1); cached."""
        if j not in all_out:
            r = _section(cap, track, stops[j][0], stops[j + 1][0], c, tabs(1.0), None)
            all_out[j] = _time(r[0], r[1]) if r is not None else math.inf
        return all_out[j]

    def target_run_time(i, t_dep):
        """Target running time of section i, departing at t_dep, from the absolute timetable (REQ-PERF-032): the
        scheduled arrival at the next stop with a target minus the actual departure; without a target of its own,
        the time to that stop (less the dwells in between) is shared among the sections in between in proportion to
        their all-out times. None if no stop ahead has a target."""
        j = next((k for k in range(i + 1, len(stops)) if stops[k][4] is not None), None)
        if j is None:
            return None
        avail = float(stops[j][4]) - t_dep - sum(dwell(track, k) for k in range(i + 1, j))
        if j == i + 1:
            return avail
        w = [t_all_out(k) for k in range(i, j)]
        return avail * w[0] / sum(w) if math.isfinite(sum(w)) and sum(w) > 0 else None

    supp = None
    if c["driving"] == "supplement":                      # REQ-PERF-078: the supplement where it saves most energy
        hulls = []
        for i in range(len(stops) - 1):
            full = _section(cap, track, stops[i][0], stops[i + 1][0], c, tabs(1.0), None)
            if full is None:
                raise ValueError(f"The vehicle cannot run from {stops[i][0]:.0f} m to {stops[i + 1][0]:.0f} m")
            T0 = _time(full[0], full[1])
            h = _hull(_candidates(cap, track, stops[i][0], stops[i + 1][0], c, tabs, full)) or [(T0, 0.0)]
            h = [(T0, h[0][1])] + [p for p in h if p[0] > T0 + 1e-6] if h[0][0] > T0 + 1e-6 else h
            hulls.append(h)
        T_all = sum(h[0][0] for h in hulls)
        supp = allocate(hulls, T_all * max(c["time_supplement_pct"], 0.0) / 100.0)
    for i in range(len(stops) - 1):
        sa, sb = stops[i], stops[i + 1]
        target = target_run_time(i, t0) if c["driving"] == "scheduled" else (supp[i] if supp else None)
        (x, v, grad, rad, vlim, Fs), info = _solve_section(cap, track, sa[0], sb[0], c, target, tabs)
        vm = (v[1:] + v[:-1]) / 2
        dt = np.diff(x) / np.maximum(vm, 1e-6)
        t = t0 + np.concatenate([[0.0], np.cumsum(dt)])
        X.append(x); V.append(v); T.append(t); GR.append(grad); VL.append(vlim); FS.append(Fs)
        KS.append(info["ks"] if info.get("ks") is not None else np.full(len(x) - 1, info["k"]))
        t_run = float(t[-1] - t0)
        arrival = float(t[-1])
        sections.append({"from": sa[1], "to": sb[1], "to_type": sb[2], "distance_m": sb[0] - sa[0], "time_s": t_run,
                         "scheduled_s": target, "delay_s": (t_run - target) if target else None,
                         "departure_s": t0, "arrival_s": arrival,
                         "scheduled_arrival_s": sb[4], "arrival_diff_s": (arrival - sb[4]) if sb[4] is not None else None,
                         "all_out_s": info["T_all_out_s"], "traction_fraction": info["k"],
                         "coast_from_m": info["coast_from_m"], "v_max_kmh": float(v.max() * KMH),
                         "v_cap_kmh": info.get("v_cap_kmh"),
                         "coast_share": info.get("coast_share"), "E_saved_kWh": info.get("E_saved_kWh"),
                         "dwell_s": dwell(track, i + 1)})
        t0 = arrival + dwell(track, i + 1)
    out = _electrics(cap, c, track, X, V, T, GR, VL, FS, KS, sections)
    if c["driving"] == "all_out_coast":                                                     # REQ-PERF-091
        dist = sum(x["distance_m"] for x in sections) or 1e-9
        out["summary"].update(
            coast_to_kmh=c["coast_to_kmh"],
            time_all_out_s=sum(x["all_out_s"] for x in sections),
            coast_share=sum((x["coast_share"] or 0.0) * x["distance_m"] for x in sections) / dist,
            E_coast_saved_kWh=sum(x["E_saved_kWh"] or 0.0 for x in sections))
    return out


def _electrics(cap, c, track, X, V, T, GR, VL, FS, KS, sections):
    eta_t, eta_b = cap.eta_traction, cap.eta_brake
    tab = _Tables(cap, c, 1.0)
    P0, kk = tab.P0, tab.kk
    keys = ("F", "F_trac", "F_el", "F_regen", "F_rheo", "F_fric", "P_line", "I_line", "grad", "vlim", "U_dc",
            "F_res", "F_grad", "P_aux", "P_wheel", "P_rheo", "P_sources")   # the last ones for the results export (REQ-PERF-049)
    gaps = track.get("_no_line") or []
    xs, vs, ts, out = [], [], [], {k: [] for k in keys}
    steps = {k: [] for k in keys}             # values of the integration steps only, for the summary figures
    E = {"trac": 0.0, "regen_line": 0.0, "rheo": 0.0, "fric": 0.0, "aux": 0.0, "line_in": 0.0, "line_out": 0.0,
         "src_in": 0.0, "src_out": 0.0, "wheel_brake": 0.0, "loss_t": 0.0, "loss_b": 0.0, "res": 0.0, "grad": 0.0}
    I_lim = tab.I_lim
    r = min(max(c["regen_fraction"], 0.0), 1.0) if c["braking"] == "regenerative" else 0.0
    I_stand = P0 / c["U_traction_V"] if c["U_traction_V"] else 0.0

    def standstill(xp, tp, g, vl):
        """A point at rest (arrival, departure, end of a dwell): no effort, only the auxiliaries."""
        xs.append(np.array([xp])); vs.append(np.array([0.0])); ts.append(np.array([tp]))
        on = cap.line_ok and not _no_line_mask([xp], gaps)[0]
        for k, val in (("P_line", P0 if on else 0.0), ("I_line", I_stand if on else 0.0), ("grad", g), ("vlim", vl),
                       ("U_dc", c["U_traction_V"]), ("P_aux", P0), ("F_grad", cap.m * 9.81 * g / 1000.0), ("P_sources", P0)):
            out[k].append(np.array([val]))
        for k in ("F", "F_trac", "F_el", "F_regen", "F_rheo", "F_fric", "F_res", "P_wheel", "P_rheo"):
            out[k].append(np.array([0.0]))

    for i_sec, (x, v, t, grad, vlim, Fs, ks) in enumerate(zip(X, V, T, GR, VL, FS, KS)):
        dx = np.diff(x)
        vm = (v[1:] + v[:-1]) / 2
        dt = np.diff(t)
        a = (v[1:] ** 2 - v[:-1] ** 2) / (2 * dx)
        F = cap.m_eq * a + cap.resistance(vm) + Fs
        xmid = (x[1:] + x[:-1]) / 2
        nl = _no_line_mask(xmid, gaps)                                   # REQ-PERF-067: no catenary here
        Ftr_cap = np.where(nl, np.interp(vm, tab.v, tab.F_trac_nl), np.interp(vm, tab.v, tab.F_trac)) * ks
        F_t = np.minimum(np.clip(F, 0, None), Ftr_cap)
        F_b = np.clip(-F, 0, None)
        E_cap = np.where(nl, np.interp(vm, tab.v, tab.E_cap_nl), np.interp(vm, tab.v, tab.E_cap))
        if c["blending"] == "friction_substitutes":
            healthy = cap.electric_brake(vm, healthy=True)
            ratio = np.where(healthy > 0, np.minimum(E_cap / np.maximum(healthy, 1e-9), 1.0), 0.0)
            F_e = np.minimum(np.minimum(F_b, healthy) * ratio, E_cap)
        else:
            F_e = np.minimum(F_b, E_cap)
        F_f = F_b - F_e
        P_w_t = F_t * vm
        P_w_b = F_e * vm
        P_aux = P0 + kk * (P_w_t + P_w_b)
        P_dc_b = P_w_b * eta_b
        line_max = np.where(nl, regen_sink(cap, c, P_aux, line=False), regen_sink(cap, c, P_aux))   # line and batteries
        P_back = np.minimum(r * P_dc_b, line_max) if c["braking"] == "regenerative" else np.zeros_like(vm)
        if c["braking"] == "regenerative" and cap.P_chopper <= 0:
            P_back = np.minimum(P_dc_b, line_max)
        P_rheo = P_dc_b - P_back
        P_src = P_w_t / eta_t + P_aux - P_back                           # asked from the sources at the DC link
        on = ~nl if cap.line_ok else np.zeros_like(nl)
        P_line = np.where(on, P_src, 0.0)                                # the line gives it only where it is a source
        U = np.where(F_t > 0, c["U_traction_V"], np.where(P_back > 0, c["U_regen_V"],
                                                          np.where(F_e > 0, c["U_rheostatic_V"], c["U_traction_V"])))
        I = np.where(on, P_line / U, 0.0)                                # no catenary current without the line
        E["trac"] += float(np.sum(P_w_t * dt)); E["regen_line"] += float(np.sum(P_back * dt))
        E["rheo"] += float(np.sum(P_rheo * dt)); E["fric"] += float(np.sum(F_f * vm * dt))
        E["aux"] += float(np.sum(P_aux * dt))
        # REQ-PERF-080: what the energy balance needs (wheel in electric braking, chain losses, resistance, gradients)
        E["wheel_brake"] += float(np.sum(P_w_b * dt)); E["loss_t"] += float(np.sum(P_w_t * (1 / eta_t - 1) * dt))
        E["loss_b"] += float(np.sum(P_w_b * (1 - eta_b) * dt))
        E["res"] += float(np.sum(cap.resistance(vm) * vm * dt)); E["grad"] += float(np.sum(Fs * vm * dt))
        E["line_in"] += float(np.sum(np.clip(P_line, 0, None) * dt)); E["line_out"] += float(np.sum(np.clip(-P_line, 0, None) * dt))
        E["src_in"] += float(np.sum(np.clip(P_src, 0, None) * dt)); E["src_out"] += float(np.sum(np.clip(-P_src, 0, None) * dt))
        # output series (REQ-PERF-026): the exact stop points (v = 0) around the step midpoints, and the dwell as an
        # interval at rest, so the profiles reach 0 at every stop and stay there during the dwell
        standstill(float(x[0]), float(t[0]), float(grad[0]), float(vlim[0]))
        xs.append((x[1:] + x[:-1]) / 2); vs.append(vm); ts.append((t[1:] + t[:-1]) / 2)
        for k, val in (("F", F), ("F_trac", F_t), ("F_el", F_e), ("F_regen", np.where(P_back > 0, F_e * P_back / np.maximum(P_dc_b, 1e-9), 0)),
                       ("F_rheo", np.where(P_dc_b > 0, F_e * P_rheo / np.maximum(P_dc_b, 1e-9), 0)), ("F_fric", F_f),
                       ("P_line", P_line), ("I_line", I), ("grad", grad), ("vlim", vlim), ("U_dc", U),
                       ("F_res", cap.resistance(vm)), ("F_grad", Fs), ("P_aux", P_aux), ("P_wheel", P_w_t - P_w_b),
                       ("P_rheo", P_rheo), ("P_sources", P_src)):
            out[k].append(val)
            steps[k].append(val)
        standstill(float(x[-1]), float(t[-1]), float(grad[-1]), float(vlim[-1]))
        dw = sections[i_sec]["dwell_s"] if i_sec < len(sections) else 0.0
        if dw and dw > 0:
            standstill(float(x[-1]), float(t[-1]) + float(dw), float(grad[-1]), float(vlim[-1]))
    cat = {k: np.concatenate(v) for k, v in out.items()}
    stp = {k: np.concatenate(v) for k, v in steps.items()}
    x_all, v_all, t_all = np.concatenate(xs), np.concatenate(vs), np.concatenate(ts)
    T_run = sum(s["time_s"] for s in sections)
    dwell_total = sum(s["dwell_s"] for s in sections)
    E_aux_dwell = P0 * dwell_total
    E["aux"] += E_aux_dwell
    E["src_in"] += E_aux_dwell
    stop_x = [st[0] for st in track["stops"]]                        # the dwell of section i is at stop i + 1
    E["line_in"] += sum(P0 * s["dwell_s"] for i, s in enumerate(sections)
                        if cap.line_ok and not _no_line_mask([stop_x[i + 1]], gaps)[0])
    dist = track["stops"][-1][0] - track["stops"][0][0]
    T_total = T_run + dwell_total
    E_net = E["src_in"] - E["src_out"]                                # energy of the sources (= the line when it is the source)
    sched = [s for s in sections if s["scheduled_arrival_s"] is not None]
    F_abs = np.maximum(stp["F_trac"], stp["F_el"])
    dts = np.concatenate([np.diff(t) for t in T])
    I_p = stp["I_line"] / max(cap.n_pant, 1)
    # REQ-PERF-065: «P_sources» is the power the train asks from its sources at the DC link (> 0 traction); the line
    # gives it only where the line is a source and there is catenary (REQ-PERF-067)
    E_src_in, E_src_out = E["src_in"], E["src_out"]
    return {
        "x": x_all, "v_kmh": v_all * KMH, "t": t_all, **{k: v for k, v in cat.items()},
        "sections": sections,
        "summary": {
            "distance_m": dist, "time_running_s": T_run, "time_total_s": T_total, "dwell_total_s": dwell_total,
            "v_commercial_kmh": dist / (T_run + dwell_total - sections[-1]["dwell_s"]) * KMH if T_run else 0.0,
            "v_max_kmh": float(v_all.max() * KMH),
            "scheduled_sections": len(sched), "late_sections": sum(1 for s in sched if s["arrival_diff_s"] > 0.5),
            "max_delay_s": max((s["arrival_diff_s"] for s in sched), default=None),
            "E_wheel_traction_kWh": E["trac"] / 3.6e6, "E_regenerated_kWh": E["regen_line"] / 3.6e6,
            "E_rheostatic_kWh": E["rheo"] / 3.6e6, "E_friction_kWh": E["fric"] / 3.6e6, "E_aux_kWh": E["aux"] / 3.6e6,
            "E_line_in_kWh": E["line_in"] / 3.6e6, "E_line_out_kWh": E["line_out"] / 3.6e6,
            "E_line_net_kWh": (E["line_in"] - E["line_out"]) / 3.6e6, "kWh_per_km": E_net / 3.6e6 / (dist / 1000) if dist else 0.0,
            "E_sources_in_kWh": E_src_in / 3.6e6, "E_sources_out_kWh": E_src_out / 3.6e6,
            "P_line_max_kW": float(stp["P_line"].max() / 1e3), "P_line_min_kW": float(stp["P_line"].min() / 1e3),
            "I_line_max_A": float(stp["I_line"].max()), "I_line_min_A": float(stp["I_line"].min()),
            "I_pantograph_max_A": float(I_p.max()), "I_limit_A": I_lim or None, "I_limit_regen_A": _current_limit(cap, c, regen=True) or None,
            "F_rms_kN": float(np.sqrt(np.sum(F_abs ** 2 * dts) / max(T_total, 1e-9)) / 1e3),
            "mass_t": cap.m / 1e3, "mass_eq_t": cap.m_eq / 1e3, "towed_static_t": cap.towed_m / 1e3,
            "towed_dynamic_t": cap.towed_m_eq / 1e3, "n_motors_traction": len(cap.drives_tr),
            "n_motors": len(cap.drives_all), "v_max_mode_kmh": cap.v_max * KMH,
            "power_source": c["power_source"], "power_source_label": dict(CHOICES["power_source"])[c["power_source"]],
            "P_sources_kW": tab.P_src / 1e3 if math.isfinite(tab.P_src) else None,
            "P_ess_kW": cap.P_ess / 1e3, "P_diesel_kW": cap.P_diesel / 1e3, "line": bool(cap.line_ok),
            "energy_balance": _balance(cap, E),
        },
        "notes": list(cap.source_notes), "no_catenary_m": [list(g) for g in gaps],
    }
