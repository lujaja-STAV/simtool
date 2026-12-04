"""High-fidelity motor converters (REQ-HARM-025…036): the five checks of REQ-HARM-034 against analytic solutions,
plus the operating point, the combination of converters and the circuit per converter."""
import math

import numpy as np
import pytest

from simtool.harmonics import converter as cv
from simtool.harmonics import hifi
from simtool.vehicle.input_circuit import Circuit

MOT = cv.MotorCircuit(Rs=0.03, Rr=0.026, Lls=4e-4, Llr=4e-4, Lm=0.0125, p=2, U_rated=500.0, f_base=60.0)


def spec(table=None, **params):
    return cv.ConverterSpec("c1", "Converter 1", {"f_sw_Hz": 1000, **params}, table or [], [MOT])


# ----------------------------------------------------------------------------- operating point (REQ-HARM-030)
@pytest.mark.parametrize("T, n", [(600, 1500), (-600, 1500), (300, 4000)])
def test_operating_point_consistent_with_the_motor_impedance(T, n):
    op = cv.operating_point(MOT, T, n, 750, 2 / math.sqrt(3))
    assert op["model_check"] < 1e-9                                   # V = Z(ω1)·I with the machine model
    assert op["P_el_W"] == pytest.approx(T * n * cv.RPM + 1.5 * op["I_peak"] ** 2 * MOT.Rs
                                         + 1.5 * abs(op["I"].imag * MOT.Lm / MOT.Lr) ** 2 * MOT.Rr, rel=1e-6)
    assert (op["slip_Hz"] > 0) == (T > 0)                             # braking: negative slip
    assert op["M"] <= 2 / math.sqrt(3) + 1e-9


def test_field_weakening_and_voltage_limit():
    lo = cv.operating_point(MOT, 300, 1200, 750, 2 / math.sqrt(3))
    hi = cv.operating_point(MOT, 300, 3000, 750, 2 / math.sqrt(3))
    assert hi["psi_Vs"] < lo["psi_Vs"]
    weak = cv.operating_point(MOT, 150, 4000, 600, 2 / math.sqrt(3))
    assert weak["voltage_limited"] and weak["M"] == pytest.approx(2 / math.sqrt(3), rel=1e-3)


# ----------------------------------------------------------------------------- (1) synthesis = double Fourier
@pytest.mark.parametrize("mod", ["svpwm", "spwm", "spwm3", "dpwm0", "dpwm1", "dpwm2"])
def test_time_domain_equals_double_fourier(mod):
    sp = spec([{"modulation": mod}])
    op = cv.operating_point(MOT, 600, 1500, 750, cv.M_LINEAR[mod])
    r = cv.synthesise(sp, op, 750, 6000, ideal=True)
    w = r["window"]
    phi = float(np.angle(op["V"]) - np.angle(op["I"]))
    fa, Ia = cv.analytic_lines(op["M"], op["I_peak"], phi, w.f_sw, w.f1, 6000, mod, Ny=65536)  # DPWM duty jumps
    assert r["I_dc_A"] == pytest.approx(Ia[0].real, rel=1e-3)
    big = np.abs(Ia) > 0.05 * np.abs(Ia[1:]).max()
    for f, I in zip(fa[big], Ia[big]):
        k = np.argmin(np.abs(r["f"] - f))
        assert abs(r["f"][k] - f) < 1e-6
        assert abs(r["I"][k]) == pytest.approx(abs(I), rel=0.01), f"{mod} line {f:.1f} Hz"


# ----------------------------------------------------------------------------- (2) RL load: closed-form ripple
def test_six_step_phase_voltages_and_current_ripple_closed_form():
    """Six-step: phase voltage harmonics 2·Udc/(nπ) for n = 6k ± 1, and each current line V_n/|Z(nω)|."""
    sp = spec([{"modulation": "sixstep"}], dead_time_us=0, V_ce0_V=0, r_ce_mohm=0, V_f0_V=0, r_f_mohm=0,
              min_pulse_us=0)
    op = cv.operating_point(MOT, 150, 4000, 750, 4 / math.pi)
    r = cv.synthesise(sp, op, 750, 5000)
    V, I, Zt, f = r["phase_voltage"]
    N = len(V)
    f1 = r["window"].f1
    for n in (5, 7, 11, 13):
        sign = -1 if n % 6 == 5 else 1                      # 5, 11: negative sequence; 7, 13: positive
        k = int(round(sign * n * f1 * r["window"].T)) % N
        assert abs(V[k]) / N == pytest.approx(2 * 750 / (n * math.pi), rel=2e-3)
        wr = MOT.p * 4000 * cv.RPM
        Zn = MOT.Z(np.array([sign * n * 2 * math.pi * f1]), wr)[0]
        assert abs(I[k]) / N == pytest.approx(2 * 750 / (n * math.pi) / abs(Zn), rel=2e-3)


# ----------------------------------------------------------------------------- (3) dead time: 6k·f0 lines
def test_dead_time_gives_the_classical_low_order_voltages():
    """Dead time: a square voltage error ±ΔU = Udc·td·f_sw by the sign of the current, so the phase voltage gets
    4·ΔU/(nπ) at n = 5, 7 and the DC current gets its 6·f0 line."""
    td = 4e-6
    base = dict(V_ce0_V=0, r_ce_mohm=0, V_f0_V=0, r_f_mohm=0, min_pulse_us=0, f_sw_Hz=1000)
    mot = cv.MotorCircuit(Rs=0.03, Rr=0.026, Lls=2e-3, Llr=2e-3, Lm=0.0125, p=2, U_rated=500.0, f_base=60.0)
    op = cv.operating_point(mot, 400, 1000, 750, 2 / math.sqrt(3))      # little ripple: clean current sign
    r0 = cv.synthesise(cv.ConverterSpec("a", "A", {"dead_time_us": 0, **base}, [], [mot]), op, 750, 2000)
    r1 = cv.synthesise(cv.ConverterSpec("a", "A", {"dead_time_us": td * 1e6, **base}, [], [mot]), op, 750, 2000)
    w = r1["window"]
    nd = round(td / (w.T / w.N))
    dU = 750 * nd * (w.T / w.N) * w.f_sw                  # the dead time on the grid of the synthesis

    def line(r, n, sign):
        V = r["phase_voltage"][0]
        return V[(sign * n * r["window"].N0) % len(V)] / len(V)
    for n, sign in ((5, -1), (7, 1)):
        assert abs(line(r1, n, sign) - line(r0, n, sign)) == pytest.approx(4 * dU / (n * math.pi), rel=0.15)
    k6 = int(np.argmin(np.abs(r1["f"] - 6 * w.f1)))
    assert abs(r1["I"][k6]) > 5 * abs(r0["I"][k6])


# ----------------------------------------------------------------------------- (4) one path per converter
def _two_filters(R1=0.02, L1=3e-3, C1=4e-3, R2=0.05, L2=5e-3, C2=6e-3):
    """Pantograph → L1 → node 1 (C1, converter 1); pantograph → L2 → node 2 (C2, converter 2)."""
    return Circuit(names=["P", "n1", "n2"], P=0,
                   branches=[{"a": 0, "b": 1, "R": R1, "L": L1, "name": "f1", "kind": "line_filter"},
                             {"a": 0, "b": 2, "R": R2, "L": L2, "name": "f2", "kind": "line_filter"}],
                   shunts={1: {"C": C1, "names": ["C1"]}, 2: {"C": C2, "names": ["C2"]}}, sources={1: 0.5, 2: 0.5},
                   converters=[{"id": "a", "name": "A", "node": 1, "params": {}},
                               {"id": "b", "name": "B", "node": 2, "params": {}}])


def test_transfer_per_converter_equals_the_hand_derivation():
    c = _two_filters()
    f = np.array([10.0, 50.0, 300.0, 2000.0])
    w = 2 * np.pi * f
    H = c.injection(f)["H"]
    for k, (R, L, C) in enumerate(((0.02, 3e-3, 4e-3), (0.05, 5e-3, 6e-3))):
        zc = 1 / (1j * w * C)
        assert np.allclose(H[:, k], zc / (zc + R + 1j * w * L), rtol=1e-4)
    # one converter does not see the filter of the other with an ideal line (short circuit)
    assert not np.allclose(H[:, 0], H[:, 1])


# ----------------------------------------------------------------------------- (5) constant-power load
def test_constant_power_load_damping_and_stability():
    R, L, C, U = 0.03, 4e-3, 8e-3, 750.0
    c = Circuit(names=["P", "n"], P=0, branches=[{"a": 0, "b": 1, "R": R, "L": L, "name": "f", "kind": "line_filter"}],
                shunts={1: {"C": C, "names": ["C"]}}, sources={1: 1.0},
                converters=[{"id": "a", "name": "A", "node": 1, "params": {}}])
    f = np.array([1 / (2 * math.pi * math.sqrt(L * C))])
    for P in (2e5, -2e5):
        G = -P / U ** 2
        H = c.injection(f, extra={1: np.array([G + 0j])})["H"][:, 0]
        w = 2 * np.pi * f
        yrl = 1 / (R + 1j * w * L)
        assert np.allclose(H, yrl / (yrl + 1j * w * C + G), rtol=1e-4)
    # unstable when P/U² > R·C/L (negative damping), stable below
    sp = cv.ConverterSpec("a", "A", {"control_bw_Hz": 1e6}, [], [MOT])
    st = hifi.Setup(circuit=c, specs=[sp], U_line=U, gear={}, vehicle_input={})
    P_crit = R * C / L * U ** 2
    for P, stable in ((0.7 * P_crit, True), (1.4 * P_crit, False)):
        y = {0: (lambda P=P: (lambda f: cv.input_admittance(sp, f, P, U)))()}
        assert hifi.stability(st, y, 0, 0)["stable"] is stable


# ----------------------------------------------------------------------------- combination (REQ-HARM-027)
def test_combination_rules():
    f = np.array([0.0, 100.0, 200.0])
    a = {"f": f, "line": np.array([10, 3, 4 + 0j])}
    b = {"f": f, "line": np.array([10, 4, -4 + 0j])}
    ind = [cv.ConverterSpec("a", "A", {}, []), cv.ConverterSpec("b", "B", {}, [])]
    grp = [cv.ConverterSpec("a", "A", {"carrier_group": "g"}, []), cv.ConverterSpec("b", "B", {"carrier_group": "g"}, [])]
    _, x = hifi.combine([a, b], ind, "independent")
    assert x[1] == pytest.approx(5.0) and x[2] == pytest.approx(math.sqrt(32))
    _, x = hifi.combine([a, b], grp, "independent")
    assert x[1] == pytest.approx(7.0) and x[2] == pytest.approx(0.0, abs=1e-12)      # interleaving cancels
    _, x = hifi.combine([a, b], ind, "worst")
    assert x[2] == pytest.approx(8.0)
    c = {"f": np.array([0.0, 101.0]), "line": np.array([1.0, 1.0 + 0j])}
    fs, _ = hifi.combine([a, c], ind, "independent")
    assert 100.0 in fs and 101.0 in fs                                              # different lines stay apart


def test_modulation_table_by_fundamental_frequency():
    sp = spec([{"f0_to_Hz": 8, "modulation": "svpwm", "f_sw_Hz": 600, "hyst_Hz": 2},
               {"f0_to_Hz": 40, "modulation": "sync", "pulses": 15, "hyst_Hz": 2},
               {"modulation": "sixstep"}])
    assert sp.mode(5)["f_sw_Hz"] == 600 and sp.mode(20)["modulation"] == "sync"
    assert sp.mode(8.5, rising=True)["modulation"] == "svpwm"           # hysteresis going up
    assert sp.mode(7.5, rising=False)["modulation"] == "sync"           # and going down
    assert sp.mode(70)["modulation"] == "sixstep"
    with pytest.raises(ValueError):
        cv.parse_table([{"modulation": "sync"}])


def test_three_level_npc_and_programmed_pattern_run():
    op = cv.operating_point(MOT, 600, 2000, 750, 2 / math.sqrt(3))
    r = cv.synthesise(spec(topology="3L-NPC"), op, 750, 5000)
    assert r["P_dc_W"] == pytest.approx(op["P_el_W"], rel=0.03)
    op2 = cv.operating_point(MOT, 150, 4000, 750, 4 / math.pi)
    r2 = cv.synthesise(spec([{"modulation": "she", "angles_deg": "15, 25"}]), op2, 750, 3000)
    assert r2["window"].N0 == 1 and r2["P_dc_W"] > 0
