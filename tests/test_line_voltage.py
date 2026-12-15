"""Traction against the line voltage (REQ-VEH-100) and detailed analysis at several line voltages (REQ-PERF-103)."""
import numpy as np
import pytest

from simtool.app import api
from simtool.performance import curves, simulate
from simtool.performance.track import validate
from simtool.vehicle import capability
from simtool.vehicle import linevoltage as lv
from simtool.vehicle.motor import RPM, Envelope

TABLE = [[600, 0.5, 1.0], [750, 1.0, 1.0]]
FAST = {"jerk_mps3": 1e4, "a_max_mps2": 10, "decel_mps2": 1.0, "aux_P_kW": 0, "dx_m": 0.5,
        "U_traction_V": 750, "U_regen_V": 1000, "U_rheostatic_V": 1000}


def power_project(simple, table=None):
    """Two motors of 250 kW and 12.5 kN·m each (wheel 1 m, ratio 1): constant effort up to 10 m/s, then constant power."""
    p = simple(F_motor_kN=25.0, P_motor_kW=250.0, v_max_kmh=80.0)
    p["vehicle"]["line_voltage"] = {"points": table if table is not None else []}
    return p


def flat(L=2000.0, v=72):
    return validate({"name": "flat", "gradients": [], "curves": [], "speed_limits": [[0, L, v]],
                     "stops": [[0, "A", "station", None, None], [L, "B", "station", None, None]],
                     "settings": {"station_dwell_s": 20, "traffic_light_dwell_s": 5, "terminal_dwell_s": 100}})


# ------------------------------------------------------------------ a) table
def test_points_validation():
    assert lv.points({}) == [] and lv.points({"line_voltage": {"points": []}}) == []
    assert lv.points({"line_voltage": {"points": [[750, 1, 1], [600, 0.5, 0.9], [None, None, None]]}}) == \
        [[600, 0.5, 0.9], [750, 1, 1]]
    assert lv.points({"line_voltage": {"points": [[600, 0.5]]}}) == [[600, 0.5, 1.0]]      # effort factor defaults to 1
    bad = [([[600]], "row 1"), ([["x", 1, 1]], "numbers"), ([[0, 1, 1]], "above 0 V"), ([[-5, 1, 1]], "above 0 V"),
           ([[600, 2, 1]], "power factor"), ([[600, 1, -0.1]], "effort factor"),
           ([[600, 1, 1], [750, 1, 1], [600, 0.9, 1]], "twice")]
    for pts, msg in bad:
        with pytest.raises(ValueError, match=msg):
            lv.points({"line_voltage": {"points": pts}})


def test_factors_interpolation_and_clamping():
    t = [[600, 0.5, 0.8], [800, 1.0, 1.0]]
    assert lv.factors(t, 700) == pytest.approx((0.75, 0.9))
    assert lv.factors(t, 500) == pytest.approx((0.5, 0.8))          # clamped below
    assert lv.factors(t, 900) == pytest.approx((1.0, 1.0))          # clamped above
    assert lv.factors([], 600) == (1.0, 1.0) and lv.factors(t, None) == (1.0, 1.0)


# ------------------------------------------------------------------ b) envelope
def test_envelope_scaled():
    e = Envelope(T_max=1000.0, P_max=100e3, n_bd=1e9, n_max=5000.0)
    n_base = 100e3 / 1000.0 / RPM                                  # 955 rpm
    lo, hi = 0.5 * n_base, 3 * n_base
    s = e.scaled(0.8, 0.5)
    assert s.torque(lo) == pytest.approx(0.8 * 1000.0)             # torque region: × k_torque (power not binding)
    assert float(e.scaled(1.0, 0.5).torque(lo)) == pytest.approx(1000.0)
    assert float(s.torque(hi)) == pytest.approx(0.5 * 100e3 / (hi * RPM))   # power region: × k_power
    assert e.scaled() is e
    assert float(e.scaled(1.0, 1.0).torque(hi)) == pytest.approx(float(e.torque(hi)))


# ------------------------------------------------------------------ c) capability
def test_capability_traction_with_voltage(simple):
    v = np.array([2.0, 20.0])
    base = capability(power_project(simple), "AW0")
    assert base.line_voltage == ()
    assert base.line_factors(600) == (1.0, 1.0)
    assert np.allclose(base.traction(v, 600), base.traction(v))
    cap = capability(power_project(simple, TABLE), "AW0")
    assert cap.line_voltage == ((600.0, 0.5, 1.0), (750.0, 1.0, 1.0))
    F0 = base.traction(v)
    assert F0[0] == pytest.approx(50e3) and F0[1] == pytest.approx(500e3 / 20)
    assert np.allclose(cap.traction(v), F0)                         # no voltage: nominal
    assert np.allclose(cap.traction(v, 750), F0)
    F = cap.traction(v, 600)
    assert F[0] == pytest.approx(F0[0])                             # torque region unchanged
    assert F[1] == pytest.approx(0.5 * F0[1])                       # power region halved
    assert np.allclose(cap.acceleration(v, 0, 1.0, 600), (F - cap.resistance(v)) / cap.m_eq)


# ------------------------------------------------------------------ d) curves
def curve_project(simple, table=None, **settings):
    p = power_project(simple, table)
    p["performance"]["curves"] = {"voltages": "600, 750", "aux_P_kW": 0, **settings}
    return p


def test_curves_acceleration_limit(simple):
    a_max = 0.4
    p = curve_project(simple, TABLE, a_limit=True, a_max_mps2=a_max)
    cap = capability(p, "AW0")
    cv = curves.compute(p, cap, "AW0", "normal")
    assert cv["a_max"] == a_max
    assert cv["voltages"] == [600.0, 750.0]
    for g in cv["acc"]:
        if g["gradient"] == 0 and g["k"] == 1:
            for U, a in g["limited"]:
                assert np.max(a) <= a_max + 1e-6
                assert np.max(a) == pytest.approx(a_max, abs=1e-3)   # the limit is reached at low speed
    for r in cv["rows"]:
        assert max(r["acc"]) <= a_max + 1e-6
    off = curves.compute(curve_project(simple, TABLE), cap, "AW0", "normal")
    assert off["a_max"] is None and max(off["rows"][1]["acc"]) > a_max
    assert curves.settings(curve_project(simple, a_limit="false"))["a_limit"] is False
    assert curves.settings(curve_project(simple))["a_max_mps2"] == 1.2
    with pytest.raises(ValueError, match="above 0"):
        curves.settings(curve_project(simple, a_limit=True, a_max_mps2=0))


def test_curves_line_current(simple):
    p = curve_project(simple, TABLE, aux_P_kW=20)
    cap = capability(p, "AW0")
    cv = curves.compute(p, cap, "AW0", "normal")
    eta, P0, n = cap.eta_traction, 20e3, cv["n"]
    for U, row in zip(cv["voltages"], cv["rows"]):
        k = list(cv["speeds"]).index(60)
        v = 60 / 3.6
        F = float(cap.traction(v, U))
        assert row["I_line_A"][k] == pytest.approx(n * (F * v / eta + P0) / U, rel=1e-9)
        assert row["I_line_max_A"] == pytest.approx(float(np.max(cv["current"][U])))
    r600, r750 = cv["rows"]
    assert (r600["k_power"], r600["k_effort"]) == (0.5, 1.0) and (r750["k_power"], r750["k_effort"]) == (1.0, 1.0)
    assert r600["P_wheel_max_kW"] == pytest.approx(0.5 * r750["P_wheel_max_kW"], rel=1e-2)
    # at the same power the current is higher at the lower voltage: I = P/U
    assert cv["current"][750.0][-1] == pytest.approx((float(cap.traction(cap.v_max)) * cap.v_max / eta + P0) / 750.0)


def test_curves_current_limit_with_table(simple):
    p = curve_project(simple, TABLE, I_catenary_max_A=300, aux_P_kW=0)
    cap = capability(p, "AW0")
    cv = curves.compute(p, cap, "AW0", "normal")
    assert cv["I_lim_train_A"] == pytest.approx(300 * cv["n"])
    for U in cv["voltages"]:
        assert np.max(cv["current"][U]) <= cv["I_lim_train_A"] + 1e-6


def test_perf_curves_api_current_figure(simple):
    p = curve_project(simple, TABLE, a_limit=True, a_max_mps2=0.5)
    r = api.perf_curves(p, "AW0", "normal")
    assert "current" in [f["id"] for f in r["figures"]]
    assert all("I_line_A" in row and "I_line_max_A" in row and "k_power" in row for row in r["rows"])
    assert r["summary"]["line_voltage_table"] is True and r["summary"]["a_limit"] is True
    assert r["summary"]["a_max_mps2"] == 0.5
    r0 = api.perf_curves(curve_project(simple), "AW0", "normal")
    assert r0["summary"]["line_voltage_table"] is False and r0["summary"]["a_limit"] is False


# ------------------------------------------------------------------ e) simulation
def test_simulation_slower_with_reduced_power(simple):
    case = {**FAST, "U_traction_V": 600}
    t_none = simulate(capability(power_project(simple), "AW0"), flat(1200, 80), case)["summary"]["time_running_s"]
    t_tab = simulate(capability(power_project(simple, TABLE), "AW0"), flat(1200, 80), case)["summary"]["time_running_s"]
    assert t_tab > t_none * 1.05
    # at the nominal voltage the table changes nothing
    t_nom = simulate(capability(power_project(simple, TABLE), "AW0"), flat(1200, 80), {**FAST, "U_traction_V": 750})
    assert t_nom["summary"]["time_running_s"] == pytest.approx(t_none, rel=1e-6)
