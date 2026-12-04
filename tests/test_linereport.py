"""Line Harmonics Report: SVPWM DC-side current spectrum against analytical values and a time-domain simulation."""
import math

import numpy as np
import pytest

from simtool.harmonics import linereport as lr


def _carrier(t, fc):
    return np.abs((2 * fc * t) % 2.0 - 1.0)


def _time_domain(M, I, phi, fc, f0, fs=2_000_000, T=0.02):
    """i_dc = Σ S_k·i_k with naturally sampled SVPWM, simulated directly."""
    t = np.arange(int(fs * T)) / fs
    y = 2 * np.pi * f0 * t
    ref = [M * np.cos(y - k * 2 * np.pi / 3) for k in range(3)]
    v0 = -(np.maximum.reduce(ref) + np.minimum.reduce(ref)) / 2
    c = _carrier(t, fc)
    idc = sum((0.5 * (1 + r + v0) > c) * I * np.cos(y - k * 2 * np.pi / 3 - phi) for k, r in enumerate(ref))
    X = np.fft.rfft(idc) / len(t)
    f = np.fft.rfftfreq(len(t), 1 / fs)
    return f, np.abs(X) * 2 / math.sqrt(2), idc


@pytest.mark.parametrize("M", [0.4, 0.9, 1.12])
def test_dc_value_is_three_quarters_M_I_cos_phi(M):
    I, phi = 250.0, math.acos(0.8)
    f, a = lr.dc_current_lines(M, I, phi, 1000, 50, 5000)
    assert f[0] == 0
    assert a[0] == pytest.approx(0.75 * M * I * math.cos(phi), rel=1e-5)


def test_lines_match_time_domain_simulation():
    M, I, phi, fc, f0 = 0.85, 300.0, math.acos(0.85), 1000.0, 50.0
    f, a = lr.dc_current_lines(M, I, phi, fc, f0, 6000)
    ft, at, idc = _time_domain(M, I, phi, fc, f0)
    assert a[0] == pytest.approx(idc.mean(), rel=2e-3)
    big = [(fi, ai) for fi, ai in zip(f[1:], a[1:]) if ai > 0.02 * a[1:].max()]
    assert len(big) > 5
    for fi, ai in big:
        k = int(round(fi / (ft[1] - ft[0])))
        assert at[k] == pytest.approx(ai, rel=0.03, abs=0.01 * a[1:].max()), fi


def test_only_triplen_sidebands_and_carrier_multiples():
    """In the DC current of a balanced three-phase inverter the sidebands are at m·fc ± 3k·f0."""
    f0 = 47.0                                     # asynchronous: no line falls on two (m, p) pairs
    f, a = lr.dc_current_lines(0.8, 200.0, 0.5, 1000.0, f0, 8000)
    for fi in f[1:]:
        ok = False
        for m in range(-10, 11):
            d = (fi - m * 1000) / f0
            ok |= abs(d - round(d)) < 1e-6 and round(d) % 3 == 0
        assert ok, fi
    # the strongest ripple component is at twice the carrier frequency
    assert f[1:][np.argmax(a[1:])] == pytest.approx(2000.0)


def _project(C_mF=8.0, L_mH=10.0, n=2):
    nodes = [{"id": "pt", "type": "pantograph", "params": {"U_line_V": 750}},
             {"id": "lf", "type": "line_filter", "params": {"L_mH": L_mH, "R_mohm": 20, "C_mF": 0}},
             {"id": "dc", "type": "dc_link", "params": {"C_mF": C_mF}}]
    nodes += [{"id": f"inv{i}", "type": "traction_inverter", "params": {"P_kW": 400, "f_sw_Hz": 1000}}
              for i in range(n)]
    ends = [("pt", "out", "lf", "in"), ("lf", "out", "dc", "a")] + [("dc", "b", f"inv{i}", "dc") for i in range(n)]
    links = [{"id": f"l{k}", "from": {"node": a, "port": pa}, "to": {"node": b, "port": pb}}
             for k, (a, pa, b, pb) in enumerate(ends)]
    return {"architecture": {"nodes": nodes, "links": links}, "emc": {"requirements": [], "line_report": {"method": "manual"}}}


def test_transfer_function_is_lc_low_pass():
    p = _project()
    s = lr.settings(p)
    f_res = 1 / (2 * math.pi * math.sqrt(10e-3 * 8e-3))
    H = lr.transfer(p, s, np.array([0.1, 10 * f_res]))
    assert abs(H[0]) == pytest.approx(1.0, rel=1e-3)
    assert abs(H[1]) == pytest.approx(1 / 99, rel=0.02)      # 1/((f/f_res)² − 1)


def test_inverters_add_as_rms_or_coherent():
    p = _project(n=4)
    r = lr.compute(p)
    assert r["op"]["P_inv_kW"] == pytest.approx(400.0)
    assert r["source"][0] == pytest.approx(r["op"]["I_dc_A"] * 0 + 4 * lr.dc_current_lines(
        r["op"]["M"], r["op"]["I_peak_A"], r["op"]["phi"], 1000, 50, 10000)[1][0])
    p["emc"]["line_report"] = {"method": "manual", "sum": "coherent"}
    rc = lr.compute(p)
    assert rc["source"][5] == pytest.approx(2 * r["source"][5])        # N / √N = 2 for N = 4


def test_dc_current_is_consistent_with_power():
    p = _project(n=2)
    p["emc"]["line_report"] = {"method": "manual", "P_kW": 600, "cos_phi": 0.9, "U_motor_V": 500}
    r = lr.compute(p)
    assert r["source"][0] == pytest.approx(600e3 / 750, rel=3e-3)
    assert r["op"]["M"] == pytest.approx(2 * math.sqrt(2) * 500 / (math.sqrt(3) * 750))


def test_torque_and_speed_input():
    p = _project(n=1)
    p["emc"]["line_report"] = {"method": "manual", "input": "torque", "T_Nm": 1000, "n_rpm": 3000, "efficiency": 1.0, "n_motors": 2}
    s = lr.settings(p)
    assert lr.dc_power(s) == pytest.approx(2 * 1000 * 3000 * 2 * math.pi / 60)


def test_modulation_index_out_of_range():
    p = _project()
    p["emc"]["line_report"] = {"method": "manual", "U_motor_V": 900}
    with pytest.raises(ValueError, match="linear range"):
        lr.compute(p)


def test_evaluation_against_line_current_requirement():
    p = _project()
    req = {"id": "L1", "quantity": "line_current", "unit": "A",
           "bands": [{"f_c_Hz": 2000, "bw_Hz": 200, "filter": "rect", "limit": 1e3}]}
    r = lr.compute(p, [req, {"id": "X", "quantity": "rx_current", "bands": []}])
    assert [e["id"] for e in r["evaluation"]] == ["L1"]
    b = r["evaluation"][0]["bands"][0]
    k = np.argmin(abs(r["f"] - 2000))
    assert b["value"] == pytest.approx(r["line"][k], rel=1e-3) and b["pass"]
