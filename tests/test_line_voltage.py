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


# ------------------------------------------------------------------ f) line voltage diagram (REQ-VEH-101, PERF-104/105)
def diagram_project(simple, **curves_):
    p = power_project(simple)
    p["vehicle"]["line_voltage"] = {"system": "DC 750 V", "U": {}, "curves": curves_}
    return p


def test_curve_validation_and_steps():
    veh = {"line_voltage": {"curves": {"traction": [[750, 100], [500, 0], [500, 25], [1000, 100], [1000, 0], ["", ""]]}}}
    pts = lv.curve(veh, "traction")
    assert [p[0] for p in pts] == [500, 500, 750, 1000, 1000]
    assert lv.at(pts, 500) == 25 and lv.at(pts, 1000) == 100            # at a step the higher value applies
    assert lv.at(pts, 625) == pytest.approx(62.5)
    assert lv.at(pts, 400) == 0 and lv.at(pts, 1100) == 0                # outside: the nearest end
    assert lv.at([], 600) is None and lv.at(pts, None) is None
    for c, msg in (([[600, 500]], "between 0 and 400"), ([[0, 10]], "above 0 V"), ([["a", 1]], "numbers"),
                   ([[600]], "voltage and the %"), ([[600, 1], [600, 2], [600, 3]], "more than two")):
        with pytest.raises(ValueError, match=msg):
            lv.curve({"line_voltage": {"curves": {"brake": c}}}, "brake")
    # the traction curve gives the factors of REQ-VEH-100
    assert lv.points(veh)[1] == [500, 0.25, 1.0]


def test_thresholds_and_typical():
    assert lv.thresholds({"line_voltage": {"system": "DC 1500 V"}}) == \
        {"Umin2": 1000, "Umin1": 1000, "Un": 1500, "Umax1": 1800, "Umax2": 1950}
    assert lv.thresholds({}, 600)["Umax2"] == 800                       # nearest system to the pantograph voltage
    assert lv.thresholds({"line_voltage": {"U": {"Umax1": 880}}}, 750)["Umax1"] == 880
    t = lv.typical(lv.thresholds({}, 750))
    assert lv.at(t["traction"], 750) == 100 and lv.at(t["traction"], 500) == 25 and lv.at(t["traction"], 1001) == 0
    assert lv.at(t["brake"], 950) == 0 and lv.at(t["chopper"], 950) == 100 and lv.at(t["aux"], 499) == 0


def test_migration_13_to_14_keeps_the_table():
    from pathlib import Path

    import yaml

    from simtool.core.project import FORMAT_VERSION, migrate
    old = yaml.safe_load((Path(__file__).parent / "data" / "project_format13.yaml").read_text(encoding="utf-8"))
    new, notes = migrate(old)
    assert new["format_version"] == FORMAT_VERSION >= 14
    assert "points" not in new["vehicle"]["line_voltage"]
    assert new["vehicle"]["line_voltage"]["curves"]["traction"] == [[600, 50.0, 0.9], [750, 100.0, 1.0]]
    assert lv.points(new["vehicle"]) == [[600, 0.5, 0.9], [750, 1.0, 1.0]] and notes


def test_capability_reference_and_limits(simple):
    p = diagram_project(simple, brake=[[700, 50], [800, 100]], chopper=[[700, 0], [800, 40]], aux=[[600, 50], [700, 100]])
    cap = capability(p, "AW0")
    assert cap.P_ref == pytest.approx(500e3, rel=1e-3)                   # two motors of 250 kW
    assert cap.brake_line_max(750) == pytest.approx(0.75 * 500e3 * cap.eta_brake, rel=1e-3)
    assert cap.chopper_max(750) == pytest.approx(0.2 * 500e3, rel=1e-3)
    assert cap.aux_factor(650) == pytest.approx(0.75) and cap.aux_factor(None) == 1.0
    p["vehicle"]["line_voltage"]["reference_kW"] = 1000
    assert capability(p, "AW0").P_ref == 1e6
    base = capability(power_project(simple), "AW0")
    assert base.brake_line_max(750) == float("inf") and base.chopper_max(750) == base.P_chopper


def test_simulation_brake_goes_to_the_chopper_when_the_line_cannot_take_it(simple):
    case = {**FAST, "U_regen_V": 900, "braking": "regenerative", "regen_fraction": 1.0}
    free = simulate(capability(power_project(simple), "AW0"), flat(1500, 80), case)["summary"]
    p = diagram_project(simple, brake=[[800, 100], [900, 10]])
    cut = simulate(capability(p, "AW0"), flat(1500, 80), case)["summary"]
    assert cut["E_regenerated_kWh"] < 0.5 * free["E_regenerated_kWh"]
    assert cut["E_rheostatic_kWh"] > free["E_rheostatic_kWh"] + 0.1


def test_simulation_auxiliaries_follow_their_curve(simple):
    case = {**FAST, "aux_P_kW": 50, "U_traction_V": 600}
    full = simulate(capability(power_project(simple), "AW0"), flat(1200, 80), case)["summary"]
    half = simulate(capability(diagram_project(simple, aux=[[600, 50], [750, 100]]), "AW0"), flat(1200, 80), case)["summary"]
    assert half["E_aux_kWh"] == pytest.approx(0.5 * full["E_aux_kWh"], rel=1e-3)


def test_static_requirement_at_a_line_voltage_and_matrix(simple):
    from simtool.performance.static import evaluate, matrix_voltages
    p = diagram_project(simple, traction=[[500, 25], [750, 100]], brake=[[500, 10], [750, 100]], chopper=[[500, 0]])
    acc = {"id": "A", "type": "acc_at_speed", "limit": 0.1, "load": "AW0", "mode": "normal", "v_kmh": 60}
    nom, low = evaluate(p, acc), evaluate(p, {**acc, "line_voltage_V": 500})
    assert low["value"] == pytest.approx(0.25 * nom["value"], rel=1e-3)
    br = {"id": "B", "type": "brake_decel", "limit": 0.1, "load": "AW0", "mode": "normal", "v_kmh": 60}
    assert evaluate(p, {**br, "line_voltage_V": 500})["value"] < evaluate(p, br)["value"]
    assert "line voltage" in evaluate(p, {**acc, "line_voltage_V": "x"})["error"]
    p["performance"]["static_voltages"] = "600, 650"
    assert matrix_voltages(p) == [500, 600, 650, 750, 900, 1000]
    p["performance"]["requirements"] = [acc]
    r = api.perf_static(p, matrix=True)
    assert r["voltages"] == [500, 600, 650, 750, 900, 1000]
    cells = r["matrix"][0]["cells"]
    assert cells[0]["value"] == pytest.approx(low["value"], abs=1e-3) and cells[3]["value"] == pytest.approx(nom["value"], abs=1e-3)


def test_vehicle_line_voltage_api(simple):
    r = api.vehicle_line_voltage(diagram_project(simple, traction=[[600, 999]]))
    assert r["P_calc_kW"] == pytest.approx(500, rel=1e-3) and r["U"]["Un"] == 750
    assert "DC 750 V" in r["systems"] and r["typical"]["traction"]
    assert any("between 0 and 400" in e for e in r["errors"])
