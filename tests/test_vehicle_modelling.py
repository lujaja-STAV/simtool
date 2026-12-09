"""Usability of the vehicle modelling (REQ-VEH-063, 068, 069, 070): quick build, modes at a glance, typical degraded
modes and the motor curves of the component form."""
from __future__ import annotations

import copy
from pathlib import Path

import pytest
import yaml

from simtool.app import api
from simtool.core.project import empty_project
from simtool.vehicle import capability, quickbuild
from simtool.vehicle import modes as vmodes
from simtool.vehicle.motor import RPM, curves, envelopes
from simtool.vehicle.powertrain import Graph, drives

EXAMPLE = Path(__file__).resolve().parents[1] / "src" / "simtool" / "examples" / "example_project.yaml"


@pytest.fixture
def example():
    return yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))


def _types(arch):
    out = {}
    for n in arch["nodes"]:
        out[n["type"]] = out.get(n["type"], 0) + 1
    return out


# ------------------------------------------------------------------ quick build (REQ-VEH-063)
def test_quick_build_default_draws_a_complete_connected_chain():
    p = empty_project()                                     # 3 cars, one bogie of two axles each
    arch = quickbuild.build(p)
    t = _types(arch)
    assert t["pantograph"] == 1 and t["line_filter"] == 1 and t["dc_link"] == 1
    assert t["traction_motor"] == 4 and t["gearbox"] == 4 and t["wheelset"] == 4
    assert t["traction_inverter"] == 2                       # one per motored bogie (end cars by default)
    assert t["friction_brake"] == 3 and t["brake_chopper"] == 1 and t["aux_converter"] == 1
    ds = drives(Graph.from_architecture(arch))
    assert sorted(d.axle for d in ds) == ["1.1.1", "1.1.2", "3.1.1", "3.1.2"]
    assert all(d.inverter for d in ds)
    assert arch["orientation"] == "vertical" and len(arch["cars"]) == 3          # arranged by car
    pant = next(n for n in arch["nodes"] if n["type"] == "pantograph")
    assert pant["params"]["car"] == 2                        # middle car
    # identical components: one group per type, data entered once
    motors = [n for n in arch["nodes"] if n["type"] == "traction_motor"]
    assert len({n.get("same") for n in motors}) == 1 and motors[0]["same"]
    p["architecture"] = arch
    cap = capability(p, p["vehicle"]["load_cases"][0], None)
    assert cap.traction(0.1) > 0 and len(cap.drives_tr) == 4


def test_quick_build_options():
    p = empty_project()
    arch = quickbuild.build(p, {"supply": "ac", "U_line_V": 15000, "converters": "per_motor", "units": "per_car",
                                "aux": "per_unit", "brake_chopper": False, "friction": False,
                                "motored_bogies": ["1.1", "2.1", "3.1"]})
    t = _types(arch)
    assert t["transformer"] == 3 and t["line_converter"] == 3 and t["dc_link"] == 3 and "line_filter" not in t
    assert t["traction_inverter"] == 6 and t["traction_motor"] == 6 and t["aux_converter"] == 3
    assert "brake_chopper" not in t and "friction_brake" not in t
    assert next(n for n in arch["nodes"] if n["type"] == "pantograph")["params"]["U_line_V"] == 15000
    g = Graph.from_architecture(arch)
    # every motor converter hangs from the DC link of its own car
    for inv in g.of_type("traction_inverter"):
        dc = [g.nodes[i] for i in g.adj[inv["id"]] if g.nodes[i]["type"] == "dc_link"]
        assert len(dc) == 1 and dc[0]["params"]["car"] == inv["params"]["car"]
    per_car = quickbuild.build(p, {"converters": "per_car", "motored_bogies": ["1.1"]})
    assert _types(per_car)["traction_inverter"] == 1


def test_quick_build_errors_and_summary(example):
    p = empty_project()
    with pytest.raises(ValueError, match="at least one motored bogie"):
        quickbuild.build(p, {"motored_bogies": []})
    with pytest.raises(ValueError, match="not in the layout"):
        quickbuild.build(p, {"motored_bogies": ["9.1"]})
    assert api.arch_quick_preview(p, {"supply": "xx"})["error"]
    r = api.arch_quick_build(example, {})
    assert r["summary"].startswith("4 motors, 2 motor converters, 1 DC link")
    ids = {n["id"] for n in r["architecture"]["nodes"]}
    assert all(set(m["failed"]) <= ids for m in r["modes"])         # failed components that are gone are dropped
    assert r["modes_cleaned"] >= 1
    assert example["architecture"]["nodes"][0]["id"] == "pt"        # the project itself is not changed


# ------------------------------------------------------------------ modes (REQ-VEH-068, REQ-VEH-069)
def test_modes_overview_counts_what_remains(example):
    ov = {m["id"]: m for m in vmodes.overview(example)}
    assert ov["normal"]["traction"] == 4 and ov["normal"]["motors"] == 4 and ov["normal"]["rheostatic"] == 4
    assert ov["mc1_out"]["traction"] == 2 and ov["mc1_out"]["regen"] == 2
    assert ov["chopper_out"]["rheostatic"] == 0 and ov["chopper_out"]["traction"] == 4
    assert ov["normal"]["friction"] == ov["normal"]["friction_total"] == 3
    assert ov["mc1_out"]["failed"] == ["Motor converter 1"]


def test_typical_modes_once_per_single_failure(example):
    assert vmodes.typical(example) == []                   # the example already has them all
    p = copy.deepcopy(example)
    p["vehicle"]["modes"] = p["vehicle"]["modes"][:1]
    new = vmodes.typical(p)
    assert [m["failed"] for m in new] == [["inv1"], ["inv2"], ["bch"]]   # one pantograph: no pantograph mode
    assert [m["name"] for m in new] == ["Motor converter 1 out", "Motor converter 2 out", "Brake chopper out"]
    assert len({m["id"] for m in new}) == 3 and all(m["id"] != "normal" for m in new)
    p["vehicle"]["modes"] += new
    assert vmodes.typical(p) == []


# ------------------------------------------------------------------ motor curves (REQ-VEH-070)
def test_motor_curves_follow_the_model(example):
    r = api.motor_curves(example, "m1")
    m = next(n for n in example["architecture"]["nodes"] if n["id"] == "m1")
    env = envelopes(m["params"])
    assert set(r["torque_Nm"]) == {"traction", "brake", "traction_boost"}     # brake boost not defined
    assert r["torque_Nm"]["traction"][1] == pytest.approx(float(env["traction"].torque(r["n_rpm"][1])))
    w = r["wheel"]
    assert r["gearbox"] == "Gearbox 1" and w["ratio"] == 6.5 and w["D_mm"] == 640
    T0 = r["torque_Nm"]["traction"][0]
    assert w["effort_kN"]["traction"][0] == pytest.approx(T0 * 6.5 * 0.975 / 0.32 / 1e3)
    assert w["v_max_kmh"] == pytest.approx(m["params"]["n_max_rpm"] * RPM / 6.5 * 0.32 * 3.6)
    loose = curves({"id": "x", "params": {"T_max_Nm": 500, "P_max_kW": 100}})
    assert loose["wheel"] is None and max(loose["torque_Nm"]["traction"]) == pytest.approx(500)
    with pytest.raises(ValueError):
        api.motor_curves(example, "gb1")


# ------------------------------------------------------------------ motor form (REQ-VEH-072, 073, 074)
def test_boost_has_its_own_start_of_the_breakdown_region():
    base = {"T_max_Nm": 1000, "P_max_kW": 150, "n_bd_rpm": 3000, "n_max_rpm": 5000, "T_boost_Nm": 1200, "P_boost_kW": 180,
            "T_brake_max_Nm": 1000, "P_brake_max_kW": 200, "n_bd_brake_rpm": 3200, "T_brake_boost_Nm": 1100,
            "P_brake_boost_kW": 220}
    e0 = envelopes(base)
    assert e0["traction_boost"].n_bd == 3000 and e0["brake_boost"].n_bd == 3200           # empty: as the normal curve
    e1 = envelopes({**base, "n_bd_boost_rpm": 2500, "n_bd_brake_boost_rpm": 2800})
    tb = e1["traction_boost"]
    assert tb.n_bd == 2500 and e1["brake_boost"].n_bd == 2800
    n = 4000.0                                                   # in the 1/v² region: P = P_max · n_bd / n
    assert float(tb.torque(n)) == pytest.approx(180e3 * 2500 / (n * RPM * n))


def test_datasheet_curves_are_gone(example):
    from simtool.core.library import arch_type
    from simtool.core.project import normalize
    keys = {p["key"] for p in arch_type("traction_motor")["params"]}
    assert "curve_traction" not in keys and "n_bd_boost_rpm" in keys and "n_bd_brake_boost_rpm" in keys
    p = copy.deepcopy(example)
    m = next(n for n in p["architecture"]["nodes"] if n["type"] == "traction_motor")
    m["params"]["curve_traction"] = [[0, 900], [3000, 400]]
    out = normalize(p)
    m2 = next(n for n in out["architecture"]["nodes"] if n["id"] == m["id"])
    assert "curve_traction" not in m2["params"] and "curve_brake" not in m2["params"]
    assert envelopes(m2["params"])["traction"].table is None


def test_equivalent_circuit_comes_from_the_model():
    from simtool.harmonics.converter import MotorCircuit
    model = {"motor": {"RS_150": 0.05, "RR_150": 0.04, "LH": 0.02, "LSIG_R": 0.0005, "ZP": 3, "F_REF": 70}}
    c = MotorCircuit.from_params({"Rs_mohm": 999, "Lm_mH": 999, "U_rated_V": 1000}, 1500, loss_data=model)
    assert c.Rs == pytest.approx(0.05) and c.Lm == pytest.approx(0.02) and c.p == 3
    free = MotorCircuit.from_params({"Rs_mohm": 12}, 1500)
    assert free.Rs == pytest.approx(0.012)                    # without a model the field is used


def test_aps_outputs_are_optional():
    from simtool.core.library import arch_type
    ports = {p["id"]: p for p in arch_type("aux_converter")["ports"]}
    assert ports["ac"]["optional"] and ports["lv"]["optional"] and not ports["dc"].get("optional")
    assert "battery charger" in ports["ac"]["title"]
