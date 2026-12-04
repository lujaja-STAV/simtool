"""Power cables of the vehicle model (REQ-VEH-028…031, 033) and car letters (REQ-VEH-034)."""
from pathlib import Path

import pytest
import yaml

from simtool.app import api
from simtool.core.project import FORMAT_VERSION, normalize
from simtool.vehicle import cables

DATA = Path(__file__).parent / "data"


def test_equivalent_values_analytic():
    lib = [{"name": "T", "section_mm2": 95, "material": "Cu", "shielded": True, "R20_ohm_per_km": 0.2,
            "C_nF_per_km": 400}]
    arch = {"cable_settings": {"temperature_C": 90, "L_uH_per_m": 1.0}}
    e = cables.equivalent({"type": "T", "length_m": 50, "parallel": 2, "poles": 1, "return": True}, arch, lib)
    r_km = 0.2 * (1 + 0.00393 * 70)
    assert e["R_ohm"] == pytest.approx(r_km * 0.05 / 2)
    assert e["R_loop_ohm"] == pytest.approx(2 * r_km * 0.05 / 2)
    assert e["L_uH"] == pytest.approx(1.0 * 50 / 2) and e["L_loop_uH"] == pytest.approx(50.0)
    assert e["C_nF"] == pytest.approx(400 * 0.05 * 2)
    e2 = cables.equivalent({"type": "T", "length_m": 50, "L_uH_per_m": 0.6}, arch, lib)
    assert e2["L_uH"] == pytest.approx(30.0) and e2["R_loop_ohm"] == e2["R_ohm"]
    assert cables.equivalent({"type": "missing", "length_m": 5}, arch, lib)["warnings"]


def test_library_examples_and_user_types():
    lib = cables.library()
    assert lib and all(t["source"] == "example" for t in lib)
    cables.save_user_types([{"name": "Own 150", "section_mm2": 150, "R20_ohm_per_km": 0.124},
                            {"name": lib[0]["name"], "section_mm2": 35, "R20_ohm_per_km": 0.5}])
    lib2 = {t["name"]: t for t in cables.library()}
    assert lib2["Own 150"]["source"] == "user" and lib2[lib[0]["name"]]["R20_ohm_per_km"] == 0.5
    with pytest.raises(ValueError, match="must be positive"):
        cables.save_user_types([{"name": "Bad", "section_mm2": 0, "R20_ohm_per_km": 1}])


def test_migration_from_format_3_adds_car_letters_and_cable_settings():
    old = yaml.safe_load((DATA / "project_format3.yaml").read_text(encoding="utf-8"))
    assert old["format_version"] == 3
    for car in old["vehicle"]["layout"]["cars"]:
        car.pop("letter", None)
    p = normalize(old)
    assert p["format_version"] == FORMAT_VERSION >= 4
    assert [c["letter"] for c in p["vehicle"]["layout"]["cars"]] == ["A", "B", "C"]
    assert p["architecture"]["cable_settings"] == {"temperature_C": 20.0, "L_uH_per_m": 1.0}


def test_car_letters_are_unique():
    p = api.new_project()["project"]
    cars = p["vehicle"]["layout"]["cars"]
    cars.append({"name": "Car D", "letter": "A", "bogies": [2]})
    p = normalize(p)
    letters = [c["letter"] for c in p["vehicle"]["layout"]["cars"]]
    assert letters == ["A", "B", "C", "D"]


def test_line_cables_in_the_vehicle_input_impedance():
    """REQ-VEH-033: the loop R and L of the line-side cables are in series with the line filter."""
    from simtool.harmonics.project_net import vehicle_input
    p = api.load_example("example_project.yaml")["project"]
    with_c = vehicle_input(p)
    for l in p["architecture"]["links"]:
        if l["id"] == "l13":
            cab = l.pop("cable")
    without = vehicle_input(p)
    e = cables.equivalent(cab, p["architecture"])
    assert with_c["cables"] == 1 and without["cables"] == 0
    assert with_c["R_ohm"] == pytest.approx(without["R_ohm"] + e["R_loop_ohm"])
    assert with_c["L_mH"] == pytest.approx(without["L_mH"] + e["L_loop_uH"] * 1e-3)
