"""High-fidelity model of the motor converters (propulsion inverters), REQ-HARM-025…036.

Every motor converter is modelled on its own: its data (topology, modulation table by fundamental frequency, dead
time, semiconductor drops, minimum pulse, internal DC-link capacitor, control), the motors it feeds (induction-machine
equivalent circuit) and its operating point. The DC-side current of the converter is synthesised in the time domain:

* **Switching functions** on a fine time grid over a window of exactly ``N0`` fundamental periods (the fundamental
  is adjusted by at most a fraction of a percent so that the window also holds a whole number of carrier periods:
  every spectral line falls on an FFT bin, without leakage or windowing). Carrier comparison with natural sampling
  (asynchronous SVPWM, sinusoidal PWM with or without third harmonic, DPWM0/1/2/MAX), synchronous PWM locked to the
  fundamental, programmed patterns given by their switching angles (quarter-wave symmetry) and six-step. Two-level
  and three-level NPC (phase-disposition carriers). Minimum pulse width: shorter pulses are dropped.
* **Dead time** with the sign of each phase current: during the blanking time the diode that conducts sets the output,
  so the effective state is ``min(s(t), s(t−td))`` for a positive current and ``max(…)`` for a negative one.
* **Semiconductor drops**: threshold voltage and slope resistance of the IGBT and of the diode, by the device that
  conducts at each instant (state and current sign).
* **Motor currents with their ripple**: the phase-to-neutral voltages are taken as a space vector; each spectral
  line (positive and negative sequence separately) drives the induction machine at constant speed, whose impedance
  at that line is exact (stator and rotor resistance and leakage, magnetising inductance, slip of that line):

      Z(ω) = Rs + jωLs − (jωLm)·(jω₂Lm) / (Rr + jω₂Lr),   ω₂ = ω − p·Ω  (slip angular frequency of the line)

  Several motors in parallel on one converter add their admittances (each with its own speed); a motor cable adds
  its series impedance. The fundamental current is closed-loop: the reference voltage is corrected until the
  fundamental current equals the one of the operating point (ideal current control at the fundamental), so dead
  time and drops only leave their harmonics, as with a real controller.
* **DC current** ``i_dc = Σ s_x·i_x`` (two-level) or, for NPC, the current of the outer terminals
  ``(i_P − i_N)/2`` with balanced split capacitors. Its FFT gives the complex RMS phasor of every line.
* **DC-link voltage**: the converter can be fed with the DC-link voltage waveform including its ripple; with DC
  compensation the modulator scales the references by ``U_nom/U_dc(t)``, as the real control does (REQ-HARM-032).

The operating point comes from the motor model (REQ-HARM-030): rotor-flux-oriented control at the rated flux with field
weakening above the base frequency and, when the voltage is not enough, flux reduced until the stator voltage fits
the modulator limit. Motoring and braking (negative torque) are both handled.

All default values are generic and illustrative.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

RPM = 2 * math.pi / 60
A = np.exp(2j * np.pi / 3)

MODULATIONS = {
    "svpwm": "Asynchronous SVPWM",
    "spwm": "Sinusoidal PWM",
    "spwm3": "Sinusoidal PWM with third harmonic (1/6)",
    "dpwm0": "Discontinuous PWM DPWM0",
    "dpwm1": "Discontinuous PWM DPWM1",
    "dpwm2": "Discontinuous PWM DPWM2",
    "dpwmmax": "Discontinuous PWM DPWMMAX",
    "sync": "Synchronous PWM (pulses per period)",
    "she": "Programmed pattern (switching angles)",
    "sixstep": "Six-step (square wave)",
}
CARRIER_BASED = {"svpwm", "spwm", "spwm3", "dpwm0", "dpwm1", "dpwm2", "dpwmmax", "sync"}
#: largest modulation index (peak phase voltage / (Udc/2)) of each family
M_LINEAR = {"svpwm": 2 / math.sqrt(3), "spwm": 1.0, "spwm3": 2 / math.sqrt(3), "dpwm0": 2 / math.sqrt(3),
            "dpwm1": 2 / math.sqrt(3), "dpwm2": 2 / math.sqrt(3), "dpwmmax": 2 / math.sqrt(3),
            "sync": 2 / math.sqrt(3), "she": 4 / math.pi, "sixstep": 4 / math.pi}

#: generic converter data (REQ-HARM-028); every field optional
CONVERTER_DEFAULTS = {
    "topology": "2L", "dead_time_us": 3.0, "V_ce0_V": 1.0, "r_ce_mohm": 1.5, "V_f0_V": 0.9, "r_f_mohm": 1.2,
    "min_pulse_us": 10.0, "C_dc_mF": 0.0, "ESR_mohm": 0.0, "ESL_nH": 0.0, "carrier_group": "",
    "carrier_phase_deg": 0.0, "control_bw_Hz": 100.0, "damping_S": 0.0, "dc_compensation": True,
    "speed_factor": 1.0, "cable_R_mohm": 0.0, "cable_L_uH": 0.0, "current_bw_Hz": "",
}
DEFAULT_TABLE = [{"f0_to_Hz": None, "modulation": "svpwm", "f_sw_Hz": None, "pulses": None, "angles_deg": "",
                  "hyst_Hz": 0.0}]
#: generic induction-motor equivalent circuit (per phase, star equivalent)
MOTOR_DEFAULTS = {"Rs_mohm": 30.0, "Rr_mohm": 26.0, "Lsig_s_mH": 0.40, "Lsig_r_mH": 0.40, "Lm_mH": 12.5,
                  "pole_pairs": 2, "U_rated_V": None, "f_base_Hz": 60.0}


def _f(v, d=0.0) -> float:
    try:
        return float(v) if v not in (None, "") else float(d)
    except (TypeError, ValueError):
        return float(d)


# =========================================================================== data
@dataclass
class MotorCircuit:
    Rs: float
    Rr: float
    Lls: float
    Llr: float
    Lm: float
    p: int
    U_rated: float          # line-to-line RMS (V)
    f_base: float           # Hz
    name: str = ""
    origin: str = "generic"

    @property
    def Ls(self) -> float:
        return self.Lm + self.Lls

    @property
    def Lr(self) -> float:
        return self.Lm + self.Llr

    def Z(self, w, wr: float) -> np.ndarray:
        """Stator impedance at angular frequency ``w`` (rad/s, signed: negative = negative sequence) with the rotor
        at electrical speed ``wr`` (rad/s)."""
        w = np.asarray(w, float)
        w2 = w - wr
        return self.Rs + 1j * w * self.Ls - (1j * w * self.Lm) * (1j * w2 * self.Lm) / (self.Rr + 1j * w2 * self.Lr)

    @property
    def psi_rated(self) -> float:
        """Rated rotor flux (peak, amplitude-invariant), from the rated voltage at the base frequency."""
        return math.sqrt(2 / 3) * self.U_rated / (2 * math.pi * self.f_base) * self.Lm / self.Ls

    @classmethod
    def from_params(cls, p: dict, U_line: float, name: str = "", loss_data: dict | None = None) -> "MotorCircuit":
        """With a motor model loaded its values win (REQ-VEH-072: the fields are read-only then); the fields of the motor
        give the rest, then generic values (same machine, REQ-THERM-016…020)."""
        m = dict(MOTOR_DEFAULTS)
        origin = "generic"
        th = ((loss_data or {}).get("motor") or {}) if isinstance(loss_data, dict) else {}
        if th:
            conv = {"Rs_mohm": ("RS_150", 1e3), "Rr_mohm": ("RR_150", 1e3), "Lm_mH": ("LH", 1e3),
                    "Lsig_r_mH": ("LSIG_R", 1e3), "pole_pairs": ("ZP", 1), "f_base_Hz": ("F_REF", 1)}
            for k, (src, sc) in conv.items():
                if th.get(src) not in (None, ""):
                    m[k] = float(th[src]) * sc
            if th.get("LSIG_R") not in (None, ""):
                m["Lsig_s_mH"] = float(th["LSIG_R"]) * 1e3          # stator leakage taken equal to the rotor one
            origin = "thermal motor data"
        explicit = False
        from_model = {"Rs_mohm", "Rr_mohm", "Lm_mH", "Lsig_r_mH", "Lsig_s_mH", "pole_pairs", "f_base_Hz"} if th else set()
        for k in MOTOR_DEFAULTS:
            if k in from_model and (k != "f_base_Hz" or th.get("F_REF") not in (None, "")) and \
                    (k not in ("Lsig_r_mH", "Lsig_s_mH") or th.get("LSIG_R") not in (None, "")):
                continue                                        # REQ-VEH-072: with a model, the model wins
            if p.get(k) not in (None, ""):
                m[k] = p[k]
                explicit = True
        if explicit:
            origin = "motor data" if origin == "generic" else "motor data and thermal motor data"
        U_r = _f(m["U_rated_V"], 0) or 0.9 * U_line / math.sqrt(2)
        return cls(Rs=_f(m["Rs_mohm"]) * 1e-3, Rr=_f(m["Rr_mohm"]) * 1e-3, Lls=_f(m["Lsig_s_mH"]) * 1e-3,
                   Llr=_f(m["Lsig_r_mH"]) * 1e-3, Lm=_f(m["Lm_mH"]) * 1e-3, p=max(int(_f(m["pole_pairs"], 2)), 1),
                   U_rated=U_r, f_base=max(_f(m["f_base_Hz"], 60), 1.0), name=name, origin=origin)


@dataclass
class ConverterSpec:
    id: str
    name: str
    params: dict
    table: list
    motors: list = field(default_factory=list)          # MotorCircuit, one per motor fed

    def get(self, k):
        v = self.params.get(k)
        return CONVERTER_DEFAULTS[k] if v in (None, "") else v

    @property
    def topology(self) -> str:
        return "3L-NPC" if str(self.get("topology")).upper().startswith("3") else "2L"

    @property
    def f_sw_default(self) -> float:
        return _f(self.params.get("f_sw_Hz"), 1000.0)

    def mode(self, f1: float, rising: bool | None = None) -> dict:
        """Row of the modulation table for the fundamental frequency ``f1`` (Hz), REQ-HARM-028: by fundamental
        frequency, never by vehicle speed. ``rising``: direction for the hysteresis (None = thresholds as given)."""
        rows = parse_table(self.table)
        for r in rows:
            to = r["f0_to_Hz"]
            if to is None:
                return self._complete(r)
            h = r["hyst_Hz"] / 2 if rising is not None else 0.0
            thr = to + h if rising else to - h if rising is not None else to
            if abs(f1) <= thr:
                return self._complete(r)
        return self._complete(rows[-1])

    def _complete(self, r: dict) -> dict:
        r = dict(r)
        if r["modulation"] in CARRIER_BASED and r["modulation"] != "sync" and not r["f_sw_Hz"]:
            r["f_sw_Hz"] = self.f_sw_default
        return r


def parse_table(table) -> list[dict]:
    """Modulation table rows, sorted by their upper fundamental frequency (empty = up to the maximum)."""
    rows = []
    for r in table or DEFAULT_TABLE:
        if isinstance(r, (list, tuple)):          # compact form: f0_to, modulation, f_sw, pulses, hyst
            r = dict(zip(("f0_to_Hz", "modulation", "f_sw_Hz", "pulses", "hyst_Hz"), r))
        mod = str(r.get("modulation") or "svpwm").lower()
        if mod not in MODULATIONS:
            raise ValueError(f"Modulation «{r.get('modulation')}» not known: use one of {', '.join(MODULATIONS)}")
        ang = r.get("angles_deg") or ""
        if isinstance(ang, str):
            ang = [float(x) for x in ang.replace(";", ",").split(",") if x.strip()]
        ang = sorted(float(a) for a in ang)
        if any(not 0 < a < 90 for a in ang):
            raise ValueError("Switching angles of a programmed pattern must be between 0° and 90° (quarter wave)")
        to = r.get("f0_to_Hz")
        rows.append({"f0_to_Hz": None if to in (None, "") else float(to), "modulation": mod,
                     "f_sw_Hz": _f(r.get("f_sw_Hz"), 0) or None, "pulses": int(_f(r.get("pulses"), 0)) or None,
                     "angles_deg": ang, "hyst_Hz": _f(r.get("hyst_Hz"), 0)})
        if mod == "sync" and not rows[-1]["pulses"]:
            raise ValueError("Synchronous PWM needs its number of pulses per period")
    rows.sort(key=lambda x: (x["f0_to_Hz"] is None, x["f0_to_Hz"] or 0))
    return rows


# =========================================================================== operating point (REQ-HARM-030)
def operating_point(mot: MotorCircuit, T: float, n_rpm: float, Udc: float, M_lim: float) -> dict:
    """Steady state of a rotor-flux-oriented induction motor at torque ``T`` (N·m, + motoring, − braking) and speed
    ``n_rpm``: flux (rated, field weakening, then voltage-limited), currents, slip, stator voltage (peak phasors,
    amplitude-invariant), power factor and modulation index."""
    wr = mot.p * n_rpm * RPM
    V_max = M_lim * Udc / 2

    def state(psi):
        i_d = psi / mot.Lm
        i_q = T * mot.Lr / (1.5 * mot.p * mot.Lm * psi)
        w_sl = mot.Lm * mot.Rr * i_q / (mot.Lr * psi)
        w1 = wr + w_sl
        sig = mot.Ls - mot.Lm ** 2 / mot.Lr
        v = complex(mot.Rs * i_d - w1 * sig * i_q, mot.Rs * i_q + w1 * mot.Ls * i_d)
        return {"psi": psi, "i": complex(i_d, i_q), "v": v, "w1": w1, "w_sl": w_sl}

    wb = 2 * math.pi * mot.f_base
    psi = mot.psi_rated
    s = state(psi)
    for _ in range(4):                                         # field weakening by the fundamental frequency
        psi = mot.psi_rated * min(1.0, wb / max(abs(s["w1"]), 1e-6))
        s = state(psi)
    limited = False
    if abs(s["v"]) > V_max:                                    # not enough voltage: lower the flux
        lo, hi = psi * 1e-3, psi
        for _ in range(80):
            mid = 0.5 * (lo + hi)
            if abs(state(mid)["v"]) > V_max:
                hi = mid
            else:
                lo = mid
        s = state(lo)
        limited = True
        if abs(s["v"]) > V_max * 1.001:
            raise ValueError(f"The motor cannot give {T:.0f} N·m at {n_rpm:.0f} rpm with {Udc:.0f} V on the DC link")
    v, i = s["v"], s["i"]
    Z = complex(mot.Z(np.array([s["w1"]]), wr)[0])
    return {"T_Nm": T, "n_rpm": n_rpm, "f1_Hz": s["w1"] / (2 * math.pi), "slip_Hz": s["w_sl"] / (2 * math.pi),
            "psi_Vs": s["psi"], "V_peak": abs(v), "I_peak": abs(i), "V": v, "I": i,
            "cos_phi": math.cos(np.angle(v) - np.angle(i)), "P_el_W": 1.5 * (v * i.conjugate()).real,
            "M": abs(v) / (Udc / 2), "voltage_limited": limited, "model_check": abs(Z * i - v) / max(abs(v), 1e-9)}


# =========================================================================== modulation
def _zero_sequence(refs: np.ndarray, mod: str, theta: np.ndarray) -> np.ndarray:
    if mod in ("svpwm", "sync"):
        return -(refs.max(axis=0) + refs.min(axis=0)) / 2
    if mod == "spwm3":
        amp = np.abs(refs).max(axis=0)
        return -np.max(amp) / 6 * np.cos(3 * theta)
    if mod.startswith("dpwm"):
        shift = {"dpwm0": -math.pi / 6, "dpwm1": 0.0, "dpwm2": math.pi / 6, "dpwmmax": 0.0}[mod]
        k = np.arange(3)[:, None]
        sel = np.argmax(np.abs(np.cos(theta[None, :] - 2 * math.pi * k / 3 + shift)), axis=0)
        r = refs[sel, np.arange(refs.shape[1])]
        return np.sign(r) - r
    return np.zeros(refs.shape[1])


def _triangle(phase: np.ndarray) -> np.ndarray:
    """Symmetric triangular carrier in [−1, 1]: +1 at phase 0, −1 at phase 0.5 (phase in carrier periods)."""
    x = np.mod(phase, 1.0)
    return 4 * np.abs(x - 0.5) - 1


def _square_pattern(theta: np.ndarray, angles_deg: list) -> np.ndarray:
    """±1 pattern of one leg with quarter-wave symmetry (programmed patterns, six-step).

    In the sine reference u = θ + π/2 (so that the fundamental is in phase with cos θ): +1 from u = 0, toggling at
    each switching angle of the first quarter; v(π − u) = v(u) and v(u + π) = −v(u). Without angles: six-step."""
    u = np.mod(theta + math.pi / 2, 2 * math.pi)
    half = u >= math.pi
    uu = u - math.pi * half
    q = np.minimum(uu, math.pi - uu)
    edges = np.radians(np.array(sorted(angles_deg), float))
    n = np.searchsorted(edges, q, side="right") if len(edges) else np.zeros(q.shape, int)
    v = np.where(n % 2 == 0, 1.0, -1.0)
    return np.where(half, -v, v)


def _drop_short(s: np.ndarray, n_min: int) -> np.ndarray:
    """Pulses (runs of one state) shorter than ``n_min`` samples take the state of the run before them."""
    if n_min <= 1:
        return s
    s = s.copy()
    for row in s:
        for _ in range(3):
            ch = np.flatnonzero(np.diff(row)) + 1
            if not len(ch):
                break
            starts = np.r_[0, ch]
            ends = np.r_[ch, len(row)]
            short = np.flatnonzero((ends - starts) < n_min)
            short = short[short > 0]
            if not len(short):
                break
            for k in short:
                row[starts[k]:ends[k]] = row[starts[k] - 1]
    return s


# =========================================================================== synthesis (REQ-HARM-031)
@dataclass
class Window:
    f1: float               # fundamental used (Hz), adjusted for a periodic window
    f_sw: float             # carrier (Hz) or 0
    N0: int                 # fundamental periods in the window
    T: float                # window length (s)
    N: int                  # samples
    adjust: float           # relative change of the fundamental


def make_window(f1: float, mode: dict, dt_max: float, n_max: int = 2 ** 21) -> Window:
    f1 = abs(f1)
    if f1 < 0.2:
        raise ValueError("Fundamental frequency below 0.2 Hz: give a speed above standstill")
    mod = mode["modulation"]
    if mod in ("sync", "she", "sixstep"):
        N0, f1a = 1, f1
        f_sw = f1 * (mode["pulses"] or 1) if mod == "sync" else 0.0
    else:
        f_sw = float(mode["f_sw_Hz"])
        r = f_sw / f1
        best = None
        for N0 in range(1, 61):
            K = max(round(N0 * r), 1)
            adj = abs(N0 * r / K - 1)
            T = N0 / f1
            if best is None or (adj < best[0] - 1e-12 and (adj > 2e-4 or T <= 2.0)) or (adj <= 2e-4 and best[0] > 2e-4):
                best = (adj, N0, K)
            if adj <= 2e-4 and N0 / f1 >= 0.02:
                break
        _, N0, K = best
        f1a = f_sw * N0 / K
    T = N0 / f1a
    N = 1 << int(math.ceil(math.log2(max(T / dt_max, 4096))))
    N = min(N, n_max)
    return Window(f1=f1a, f_sw=f_sw, N0=N0, T=T, N=N, adjust=f1a / f1 - 1)


def switching_states(spec: ConverterSpec, mode: dict, w: Window, M: float, ang0: float, Udc_t: np.ndarray | None,
                     Udc_nom: float, ideal: bool = False) -> np.ndarray:
    """States of the three legs on the grid: 0/1 (two-level) or −1/0/+1 (NPC), before dead time."""
    t = np.arange(w.N) * (w.T / w.N)
    theta = 2 * math.pi * w.f1 * t + ang0
    mod = mode["modulation"]
    three = spec.topology == "3L-NPC"
    if mod in ("she", "sixstep"):
        angles = [] if mod == "sixstep" else mode["angles_deg"]
        sq = np.array([_square_pattern(theta - 2 * math.pi * k / 3, angles) for k in range(3)])
        return sq if three else (sq + 1) / 2
    refs = np.array([M * np.cos(theta - 2 * math.pi * k / 3) for k in range(3)])
    refs = refs + _zero_sequence(refs, mod, theta)[None, :]
    if Udc_t is not None and bool(spec.get("dc_compensation")) and not ideal:
        refs = refs * (Udc_nom / np.maximum(Udc_t, 1.0))[None, :]
    refs = np.clip(refs, -1.0, 1.0)
    ph0 = _f(spec.get("carrier_phase_deg")) / 360.0
    if mod == "sync":
        cph = theta * mode["pulses"] / (2 * math.pi) + ph0
    else:
        cph = w.f_sw * t + ph0
    c = _triangle(cph)                                   # −1…1
    if three:
        up = (c + 1) / 2                                 # 0…1
        lo = up - 1                                      # −1…0
        st = np.where(refs > up[None, :], 1.0, np.where(refs < lo[None, :], -1.0, 0.0))
        st = np.where(refs >= 1.0, 1.0, np.where(refs <= -1.0, -1.0, st))
    else:
        st = np.where(refs >= 1.0, 1.0, np.where(refs <= -1.0, 0.0, (refs > c[None, :]).astype(float)))
    n_min = int(round(_f(spec.get("min_pulse_us")) * 1e-6 / (w.T / w.N))) if not ideal else 0
    return _drop_short(st, n_min) if n_min > 1 else st


def _dead_time(st: np.ndarray, i_ph: np.ndarray, nd: int) -> np.ndarray:
    if nd <= 0:
        return st
    d = np.roll(st, nd, axis=1)
    return np.where(i_ph > 0, np.minimum(st, d), np.maximum(st, d))


def _leg_voltages(spec: ConverterSpec, st: np.ndarray, i_ph: np.ndarray, Udc_t: np.ndarray, ideal: bool) -> np.ndarray:
    three = spec.topology == "3L-NPC"
    v = ((st + 1) / 2 if three else st) * Udc_t[None, :]
    if ideal:
        return v
    ai = np.abs(i_ph)
    vt = _f(spec.get("V_ce0_V")) + _f(spec.get("r_ce_mohm")) * 1e-3 * ai
    vd = _f(spec.get("V_f0_V")) + _f(spec.get("r_f_mohm")) * 1e-3 * ai
    pos = i_ph > 0
    if three:
        hi, mid = st > 0.5, np.abs(st) < 0.5
        drop = np.where(mid, vt + vd, 2 * np.where(hi == pos, vt, vd))
    else:
        hi = st > 0.5
        drop = np.where(hi == pos, vt, vd)
    return v - np.sign(i_ph) * drop


def current_bw(spec: ConverterSpec, f_sw: float) -> float:
    """Bandwidth of the current control (Hz): given, or a tenth of the switching frequency (at most 300 Hz)."""
    v = _f(spec.get("current_bw_Hz"), 0.0)
    return v if v > 0 else min(max(f_sw, 100.0) / 10, 300.0)


def _phase_currents(spec: ConverterSpec, v_leg: np.ndarray, w: Window, speed_rpm: float) -> tuple:
    """Phase currents from the phase-to-neutral voltages through the motors fed (per spectral line, exact).

    The current control acts as a virtual impedance in the synchronous frame (PI tuned by internal model control:
    k_p = ω_c·Lσ, k_i = ω_c·R) for the components below half the switching frequency: it rejects the slow current
    errors that asynchronous PWM leaves near the fundamental (beats at a near-integer pulse ratio), as the real
    control does, and lets the switching ripple through. The fundamental itself is held exactly (closed loop)."""
    vs = (2 / 3) * (v_leg[0] + A * v_leg[1] + A ** 2 * v_leg[2])
    V = np.fft.fft(vs)
    f = np.fft.fftfreq(w.N, d=w.T / w.N)
    wv = 2 * math.pi * f
    Y = np.zeros(w.N, complex)
    sf = _f(spec.get("speed_factor"), 1.0) or 1.0
    for m in spec.motors:
        wr = m.p * speed_rpm * sf * RPM
        Y += 1.0 / m.Z(wv, wr)
    Zt = 1.0 / Y + _f(spec.get("cable_R_mohm")) * 1e-3 + 1j * wv * _f(spec.get("cable_L_uH")) * 1e-6
    n_m = max(len(spec.motors), 1)
    m0 = spec.motors[0] if spec.motors else None
    f_sw = w.f_sw or w.f1 * 9
    if m0 is not None:
        wc = 2 * math.pi * current_bw(spec, f_sw)
        fs = f - w.f1                                     # frequency in the synchronous frame
        act = (np.abs(fs) > 1e-9) & (np.abs(fs) < f_sw / 2)
        kp, ki = wc * (m0.Lls + m0.Llr) / n_m, wc * (m0.Rs + m0.Rr) / n_m
        Zc = np.zeros(w.N, complex)
        Zc[act] = kp + ki / (1j * 2 * math.pi * fs[act])
        I = V / (Zt + Zc)
    else:
        I = V / Zt
    i_s = np.fft.ifft(I)
    i_ph = np.array([np.real(i_s), np.real(A ** 2 * i_s), np.real(A * i_s)])
    return i_ph, V, I, Zt, f


def synthesise(spec: ConverterSpec, op: dict, Udc: float, f_max: float, Udc_t=None, ideal: bool = False,
               rising: bool | None = None, mode: dict | None = None, max_iter: int = 4) -> dict:
    """DC-side current of one converter at an operating point (REQ-HARM-029…031).

    ``op``: from :func:`operating_point` (per motor; the converter feeds ``len(spec.motors)`` of them).
    ``Udc_t``: callable t → DC-link voltage (ripple), or None for a constant ``Udc``.
    ``ideal``: sinusoidal motor currents, no dead time, no drops, no minimum pulse (verification, REQ-HARM-034).
    Returns the frequencies (Hz) and complex RMS phasors of the DC current, plus the waveforms' diagnostics."""
    mode = mode or spec.mode(op["f1_Hz"], rising)
    td = 0.0 if ideal else _f(spec.get("dead_time_us")) * 1e-6
    f_sw_est = mode["f_sw_Hz"] or op["f1_Hz"] * (mode["pulses"] or 1)
    dt_max = min(1 / max(f_sw_est, 50) / 400, 1 / max(8 * f_max, 1.0), td / 3 if td > 0 else 1.0)
    w = make_window(op["f1_Hz"], mode, dt_max)
    t = np.arange(w.N) * (w.T / w.N)
    U_t = np.full(w.N, float(Udc)) if Udc_t is None else np.asarray(Udc_t(t), float)
    nd = int(round(td / (w.T / w.N)))
    n_m = max(len(spec.motors), 1)
    I_ref = op["I"] * n_m                                        # converter current (all motors), peak phasor
    V_ref = op["V"]
    k1 = w.N0                                                    # FFT bin of the fundamental (positive sequence)
    out = None
    i_ph = None
    for it in range(max_iter):
        M = abs(V_ref) / (Udc / 2)
        st = switching_states(spec, mode, w, M, float(np.angle(V_ref)), U_t, Udc, ideal)
        if ideal:
            th = 2 * math.pi * w.f1 * t + float(np.angle(I_ref))
            i_ph = np.array([abs(I_ref) * np.cos(th - 2 * math.pi * k / 3) for k in range(3)])
            st_eff = st
            v_leg = _leg_voltages(spec, st_eff, i_ph, U_t, True)
            out = (st_eff, i_ph, v_leg, None)
            break
        if i_ph is None:                                         # first guess: sinusoidal currents
            th = 2 * math.pi * w.f1 * t + float(np.angle(I_ref))
            i_ph = np.array([abs(I_ref) * np.cos(th - 2 * math.pi * k / 3) for k in range(3)])
        st_eff = _dead_time(st, i_ph, nd)
        v_leg = _leg_voltages(spec, st_eff, i_ph, U_t, False)
        i_ph, V, I, Zt, f = _phase_currents(spec, v_leg, w, op["n_rpm"])
        I1 = I[k1] / w.N                                         # fundamental of the space vector = peak phasor
        out = (st_eff, i_ph, v_leg, (V, I, Zt, f))
        err = I_ref - I1
        if abs(err) <= 1e-3 * max(abs(I_ref), 1.0):
            break
        V_ref = V_ref + Zt[k1] * err                             # ideal current control at the fundamental
    st_eff, i_ph, v_leg, spec_v = out
    if spec.topology == "3L-NPC":
        iP = np.sum(np.where(st_eff > 0.5, i_ph, 0.0), axis=0)
        iN = np.sum(np.where(st_eff < -0.5, i_ph, 0.0), axis=0)
        i_dc = (iP - iN) / 2
    else:
        i_dc = np.sum(st_eff * i_ph, axis=0)
    X = np.fft.rfft(i_dc) / w.N
    fr = np.fft.rfftfreq(w.N, d=w.T / w.N)
    keep = fr <= f_max * (1 + 1e-9)
    ph = X[keep] * 2 / math.sqrt(2)
    ph[0] = X[0].real
    ripple = float(np.sqrt(np.mean((i_ph - np.real(np.fft.ifft(np.fft.fft(i_ph, axis=1) * _fund_mask(w), axis=1))) ** 2)))
    return {"f": fr[keep], "I": ph, "window": w, "mode": mode, "I_dc_A": float(X[0].real), "P_dc_W": float(X[0].real) * Udc,
            "I_phase_rms_A": float(np.sqrt(np.mean(i_ph ** 2))), "ripple_rms_A": ripple, "V_ref": V_ref,
            "M": abs(V_ref) / (Udc / 2), "iterations": it + 1,
            "phase_voltage": spec_v, "i_ph": i_ph if not ideal else None}


def _fund_mask(w: Window) -> np.ndarray:
    m = np.zeros(w.N)
    m[w.N0] = 1.0
    m[-w.N0] = 1.0
    return m[None, :]


# =========================================================================== converter as a passive element (HARM-033)
def input_admittance(spec: ConverterSpec, f: np.ndarray, P_dc: float, Udc: float) -> np.ndarray:
    """Small-signal admittance of the converter with its control at its DC terminals: a constant-power load
    (−P/U², negative in motoring) plus the active damping conductance, both within the control bandwidth; above it the
    converter tends to its passive behaviour (its own capacitor is a separate element)."""
    fb = max(_f(spec.get("control_bw_Hz"), 100.0), 1e-3)
    G = -P_dc / max(Udc, 1.0) ** 2 + _f(spec.get("damping_S"))
    return G / (1 + 1j * np.asarray(f, float) / fb)


# =========================================================================== analytic method (REQ-HARM-034, «fast»)
def analytic_lines(M: float, I_peak: float, phi: float, f_sw: float, f1: float, f_max: float, mod: str,
                   Ny: int = 4096) -> tuple[np.ndarray, np.ndarray]:
    """Double-Fourier DC current of one two-level leg set with sinusoidal phase currents (natural sampling), for
    every carrier-based modulation: the duty-cycle function includes its zero-sequence term. Complex RMS phasors."""
    m_max = int(f_max // f_sw) + 1
    y = np.arange(Ny) * 2 * np.pi / Ny
    refs = np.array([M * np.cos(y - k * 2 * np.pi / 3) for k in range(3)])
    v0 = _zero_sequence(refs, mod, y)
    d = np.clip(0.5 * (1 + np.clip(refs[0] + v0, -1, 1)), 0.0, 1.0)
    m = np.arange(-m_max, m_max + 1)[:, None]
    with np.errstate(invalid="ignore", divide="ignore"):
        c = np.where(m == 0, d[None, :], (-1.0) ** m * np.sin(m * np.pi * d[None, :]) / (m * np.pi))
    C = np.fft.fft(c, axis=1) / Ny
    p_max = 3 * (min(Ny // 2 - 4, 6 * m_max + 60) // 3)
    g = lambda mm, n: C[mm + m_max, n % Ny]  # noqa: E731
    k = 1.5 * I_peak
    lines: dict[float, complex] = {}
    for mm in range(-m_max, m_max + 1):
        for p in range(-p_max, p_max + 1, 3):
            fq = mm * f_sw + p * f1
            if fq < 0 or fq > f_max:
                continue
            D = k * (g(mm, p - 1) * np.exp(-1j * phi) + g(mm, p + 1) * np.exp(1j * phi))
            key = round(fq, 6)
            lines[key] = lines.get(key, 0) + D
    fs = np.array(sorted(lines))
    ph = np.array([lines[x] for x in fs])
    rms = np.where(fs > 0, 2 * ph / math.sqrt(2), ph.real)
    return fs, rms
