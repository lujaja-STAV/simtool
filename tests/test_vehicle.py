"""Vehicle from the architecture: motor envelopes, efforts, adhesion and degraded modes."""
import math

import numpy as np
import pytest

from simtool.vehicle import capability, sync_axles
from simtool.vehicle.layout import axles_of
from simtool.vehicle.motor import RPM, Envelope

G = 9.81


def test_three_region_envelope():
    e = Envelope(T_max=1000, P_max=200e3, n_bd=4000, n_max=6000)
    n1 = 200e3 / 1000 / RPM                         # base speed
    assert e.torque(0.5 * n1) == pytest.approx(1000)
    assert e.torque(3000) == pytest.approx(200e3 / (3000 * RPM))            # constant power
    n = 5000
    assert e.torque(n) == pytest.approx(200e3 * 4000 / (n * RPM * n))      # breakdown: P ∝ 1/n
    assert e.torque(6500) == 0


def test_wheel_effort_from_gear_and_wheel(simple):
    p = simple(F_motor_kN=25)
    cap = capability(p, "AW0")
    assert cap.traction(1.0) == pytest.approx(50e3)
    assert cap.m == pytest.approx(50e3) and cap.m_eq == pytest.approx(50e3)
    assert cap.v_max == pytest.approx(80 / 3.6, rel=1e-6)


def test_adhesion_limits_each_axle(simple):
    p = simple(F_motor_kN=25, mu=0.05)
    cap = capability(p, "AW0")
    assert cap.traction(1.0) == pytest.approx(2 * 0.05 * 25e3 * G)


def test_degraded_modes_from_the_graph(simple):
    p = simple()
    one = capability(p, "AW0", "inv1_out")
    assert one.traction(1.0) == pytest.approx(25e3) and len(one.drives_tr) == 1
    off = capability(p, "AW0", "no_line")
    assert off.traction(1.0) == 0                   # nothing can pull without the pantograph
    assert off.electric_brake(5.0, rheostatic_only=True) == pytest.approx(50e3)   # but the resistor still brakes
    assert len(off.drives_rg) == 0


def test_rotating_mass(simple):
    cap = capability(simple(rot_t=5), "AW0")
    assert cap.m_eq - cap.m == pytest.approx(5e3)


def test_mode_speed_limit(simple):
    p = simple()
    p["vehicle"]["modes"][1]["v_max_kmh"] = 40
    assert capability(p, "AW0", "inv1_out").v_max == pytest.approx(40 / 3.6)


def test_friction_uses_the_adhesion_left(simple):
    p = simple(mu=0.2)
    cap = capability(p, "AW0")
    lim = 0.2 * 50e3 * G
    assert cap.friction_capacity(0.0) == pytest.approx(min(100e3, lim))
    assert cap.friction_capacity(lim) == pytest.approx(0.0)


def test_layout_sync_keeps_values():
    v = {"layout": {"cars": [{"name": "A", "bogies": [2]}]}, "load_cases": ["AW0", "AW1"],
         "axles": {"1.1.1": {"mass_t": {"AW0": 7.0, "AW1": 8.0}, "rotating_mass_t": 0.5}}}
    sync_axles(v)
    assert v["axles"]["1.1.1"]["mass_t"]["AW0"] == 7.0
    assert v["axles"]["1.1.2"]["mass_t"] == {"AW0": 7.0, "AW1": 8.0}
    v["layout"]["cars"].append({"name": "B", "bogies": [3]})
    sync_axles(v)
    assert [a.id for a in axles_of(v["layout"])][-1] == "2.1.3" and len(v["axles"]) == 5


def test_missing_gearbox_is_reported(simple):
    p = simple()
    p["architecture"]["links"] = [l for l in p["architecture"]["links"] if l["to"]["node"] != "g1"]
    with pytest.raises(ValueError, match="gearbox"):
        capability(p, "AW0")


def test_power_region_force(simple):
    p = simple(F_motor_kN=25, P_motor_kW=100)
    cap = capability(p, "AW0")
    v = 10.0
    assert cap.traction(v) == pytest.approx(2 * 100e3 / v)
    assert math.isfinite(float(np.max(cap.traction(np.linspace(0, 20, 50)))))


# ----------------------------------------------------------------------------- identical components (REQ-VEH-036)
def test_identical_components_made_consistent_at_opening():
    from simtool.app import api
    from simtool.core import identical
    p = api.load_example("example_project.yaml")["project"]
    invs = [n for n in p["architecture"]["nodes"] if n["type"] == "traction_inverter"]
    mots = [n for n in p["architecture"]["nodes"] if n["type"] == "traction_motor"]
    for n in invs:
        n["same"] = "MC"
    invs[1]["params"]["dead_time_us"] = 5.0          # differs from the first one
    invs[1]["params"]["carrier_phase_deg"] = 90      # per installation: kept
    mots[0]["same"] = "MC"                           # other type: leaves the group
    notes = identical.sync(p)
    assert invs[1]["params"].get("dead_time_us") == invs[0]["params"].get("dead_time_us")
    assert invs[1]["params"]["carrier_phase_deg"] == 90
    assert "same" not in mots[0] and any("not of the type" in x for x in notes)
    assert any("values of the group" in x for x in notes)
    assert identical.sync(p) == []                   # consistent now
    assert "car" in identical.per_installation("traction_inverter")
    # opening a file runs the same check and reports it
    invs[1]["params"]["f_sw_Hz"] = 1234
    r = api.open_project(api.dump_yaml(p))
    assert any("identical" in x for x in r["notes"])
    got = [n for n in r["project"]["architecture"]["nodes"] if n["type"] == "traction_inverter"]
    assert got[1]["params"]["f_sw_Hz"] == got[0]["params"]["f_sw_Hz"]


# ------------------------------------------------------------------ REQ-VEH-096: adhesion on static or dynamic mass
def test_adhesion_on_static_mass_by_default(simple):
    p = simple(F_motor_kN=25, mu=0.05, rot_t=4)
    assert "mass" not in p["vehicle"]["adhesion"] or p["vehicle"]["adhesion"]["mass"] == "static"
    p["vehicle"]["adhesion"].pop("mass", None)                  # a project without the choice: static, as before
    cap = capability(p, "AW0")
    assert cap.traction(1.0) == pytest.approx(2 * 0.05 * 25e3 * G)


def test_adhesion_on_dynamic_mass(simple):
    p = simple(F_motor_kN=25, mu=0.05, rot_t=4)                 # 2 t of rotating mass per axle
    p["vehicle"]["adhesion"]["mass"] = "dynamic"
    cap = capability(p, "AW0")
    assert cap.traction(1.0) == pytest.approx(2 * 0.05 * 27e3 * G)
    assert cap.electric_brake(1.0) == pytest.approx(2 * 0.05 * 27e3 * G)
    assert cap.friction_capacity(0.0) == pytest.approx(min(100e3, 0.05 * 54e3 * G))
    assert cap.m == pytest.approx(50e3) and cap.m_eq == pytest.approx(54e3)   # inertia and weight unchanged


def test_adhesion_mass_unknown_is_reported(simple):
    p = simple()
    p["vehicle"]["adhesion"]["mass"] = "other"
    with pytest.raises(ValueError, match="static or dynamic"):
        capability(p, "AW0")


def test_adhesion_mass_changes_the_case_key(simple):
    from simtool.performance.batch import case_key
    p = simple()
    k1 = case_key(p, {"id": "c1"})
    p["vehicle"]["adhesion"]["mass"] = "dynamic"
    assert case_key(p, {"id": "c1"}) != k1
