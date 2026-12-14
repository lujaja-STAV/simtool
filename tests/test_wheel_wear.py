"""Wheel wear (REQ-VEH-097, REQ-PERF-096): motor data for the new wheel, the same maximum effort with worn wheels."""
from pathlib import Path

import pytest
import yaml

from simtool.performance.static import evaluate
from simtool.vehicle.model import capability
from simtool.vehicle.motor import RPM, curves, envelopes, wheel_diameters

EXAMPLE = Path(__file__).resolve().parents[1] / "src" / "simtool" / "examples" / "example_project.yaml"

MOTOR = {"id": "m", "name": "M", "params": {"T_max_Nm": 1000, "P_max_kW": 200, "n_bd_rpm": 3000, "n_max_rpm": 4000,
                                           "T_brake_max_Nm": 1200, "P_brake_max_kW": 250}}
GEAR = {"params": {"ratio": 6.0, "efficiency": 1.0}}
WHEEL = {"name": "W", "params": {"D_new_mm": 900, "D_wheel_mm": 860, "D_worn_mm": 820}}


def _wear(p, new=1000, half=950, worn=900):
    for n in p["architecture"]["nodes"]:
        if n["type"] == "wheelset":
            n["params"].update(D_new_mm=new, D_wheel_mm=half, D_worn_mm=worn)
    return p


def test_diameters_of_each_state():
    assert wheel_diameters(WHEEL, "new") == (0.9, 0.9)
    assert wheel_diameters(WHEEL, "half") == (0.86, 0.9)
    assert wheel_diameters(WHEEL, "worn") == (0.82, 0.9)
    old = {"name": "Old", "params": {"D_wheel_mm": 640}}          # no new diameter: half worn is the reference
    assert wheel_diameters(old) == (0.64, 0.64)
    with pytest.raises(ValueError, match="Old.*fully worn"):
        wheel_diameters(old, "worn")
    with pytest.raises(ValueError, match="Wheels"):
        wheel_diameters(WHEEL, "half-ish")


def test_same_maximum_effort_lower_maximum_speed_with_worn_wheels():
    r = curves(MOTOR, GEAR, WHEEL)["wheel"]["wheels"]
    F = {k: r[k]["traction_kN"][0] for k in r}
    F_new = 1000 * 6.0 / 0.45 / 1e3
    assert F["new"] == pytest.approx(F_new) and F["half"] == pytest.approx(F_new) and F["worn"] == pytest.approx(F_new)
    for k, D in (("new", 0.9), ("half", 0.86), ("worn", 0.82)):     # motor speed limit reached earlier
        assert r[k]["v_max_kmh"] == pytest.approx(4000 * RPM / 6.0 * D / 2 * 3.6)
    assert r["worn"]["v_max_kmh"] < r["half"]["v_max_kmh"] < r["new"]["v_max_kmh"]


def test_power_region_unchanged_and_torque_lower():
    from simtool.vehicle.motor import Drive, limited
    env = envelopes(MOTOR["params"])
    d_new = Drive("m", "M", "", env, 6.0, 1.0, 1.0, 0.9, None, 1.0)
    d_worn = Drive("m", "M", "", limited(env, 0.82 / 0.9), 6.0, 1.0, 1.0, 0.82, None, 1.0)
    v = 60 / 3.6                                                    # constant power for both wheels
    assert float(d_worn.force(v)) == pytest.approx(float(d_new.force(v)))
    assert float(d_worn.force(v)) == pytest.approx(200e3 / v)
    n = float(d_worn.n_of_v(0.5))
    T_worn = float(d_worn.force(0.5)) * 0.41 / 6.0                  # torque at the shaft with the worn wheel
    assert T_worn == pytest.approx(1000 * 0.82 / 0.9) and n > float(d_new.n_of_v(0.5))
    # electric brake follows the same rule
    assert float(d_worn.force(0.5, "brake")) == pytest.approx(float(d_new.force(0.5, "brake")))


def test_constant_torque_would_give_more_effort_without_the_rule(simple):
    simple = _wear(simple())
    cap_new = capability(simple, "AW0", wheels="new")
    cap_worn = capability(simple, "AW0", wheels="worn")
    assert float(cap_worn.traction(0.5)) == pytest.approx(float(cap_new.traction(0.5)))
    assert cap_worn.v_max == pytest.approx(cap_new.v_max * 0.9)


def test_static_requirement_and_case_use_their_wheels(simple):
    simple = _wear(simple())
    req = {"id": "R", "type": "acc_initial", "limit": 0.1, "load": "AW0", "mode": "normal"}
    a = {w: evaluate(simple, {**req, "wheels": w})["value"] for w in ("new", "half", "worn")}
    assert a["new"] == pytest.approx(a["half"]) == pytest.approx(a["worn"])
    assert "error" in evaluate(simple, {**req, "wheels": "bad"})
    for n in simple["architecture"]["nodes"]:
        if n["type"] == "wheelset":
            n["params"]["D_worn_mm"] = ""
    r = evaluate(simple, {**req, "wheels": "worn"})
    assert "fully worn" in r["error"]


def test_old_wheelsets_keep_their_results():
    """A wheelset without a new diameter: the half-worn one is the reference, as before REQ-VEH-097."""
    example = yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))
    ws = [n for n in example["architecture"]["nodes"] if n["type"] == "wheelset"]
    assert ws and all(n["params"].get("D_new_mm") in (None, "") for n in ws)
    cap = capability(example, "AW0")
    d = cap.drives_all[0][0]
    m = next(n for n in example["architecture"]["nodes"] if n["id"] == d.id)
    assert float(d.force(0.1)) == pytest.approx(m["params"]["T_max_Nm"] * d.ratio * d.eta_gear / d.r)


def test_case_settings_wheels():
    from simtool.performance.run import case_settings
    assert case_settings({})["wheels"] == "half"
    assert case_settings({"wheels": "Worn"})["wheels"] == "worn"
    with pytest.raises(ValueError):
        case_settings({"wheels": "old"})
