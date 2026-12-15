"""Order of the cars (REQ-VEH-099): move a car or reverse the vehicle; every reference follows; first car on the right."""
import copy
from pathlib import Path

import pytest
import yaml

from simtool.app import api
from simtool.core.arrange import arrange
from simtool.vehicle.layout import axles_of
from simtool.vehicle.reorder import OrderError, reorder

EXAMPLE = Path(__file__).resolve().parents[1] / "src" / "simtool" / "examples" / "example_project.yaml"


@pytest.fixture
def project():
    return yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))


def _nodes(p, t):
    return [n for n in p["architecture"]["nodes"] if n["type"] == t]


def test_swap_two_cars_moves_every_reference(project):
    p = project
    p["vehicle"]["axles"]["1.1.1"]["rotating_mass_t"] = 0.77           # mark an axle of car A
    ws_a = [n["id"] for n in _nodes(p, "wheelset") if str(n["params"]["axle"]).startswith("1.")]
    q = reorder(p, [1, 0, 2])                                          # B, A, C
    assert [c["letter"] for c in q["vehicle"]["layout"]["cars"]] == ["B", "A", "C"]
    assert q["vehicle"]["axles"]["2.1.1"]["rotating_mass_t"] == 0.77   # the masses moved with car A
    for n in _nodes(q, "wheelset"):
        if n["id"] in ws_a:
            assert str(n["params"]["axle"]).startswith("2.")
    aux = {n["id"]: n["params"]["car"] for n in _nodes(q, "aux_converter")}
    assert aux == {"aux1": 2, "aux2": 3}                               # was car 1 (A) and car 3 (C)
    a = q["auxiliaries"]
    bus = {b["id"]: b for b in a["buses"]}
    assert bus["BUS1"]["cars"] == [1, 2] and bus["SOCK1"]["car"] == 2 and bus["HV3"]["car"] == 3
    assert a["couplers"][0]["car"] == 1
    l1 = next(x for x in a["loads"] if x["id"] == "L1")
    assert l1["units"] == {"2": 1, "3": 1}
    l2 = next(x for x in a["loads"] if x["id"] == "L2")
    assert l2["units"] == {"1": 1}
    assert p["vehicle"]["layout"]["cars"][0]["letter"] == "A"         # the input is not changed


def test_order_changes_no_result(project):
    before = api.perf_static(copy.deepcopy(project))
    after = api.perf_static(reorder(project, [2, 1, 0]))
    assert before == after


def test_architecture_columns_follow_their_cars(project):
    p = copy.deepcopy(project)
    arrange(p)
    cols = p["architecture"]["cars"]
    assert [c["car"] for c in cols] == [3, 2, 1]                       # first car on the right
    x_aux1 = next(n["x"] for n in p["architecture"]["nodes"] if n["id"] == "aux1")
    q = reorder(p, [1, 0, 2])                                          # B, A, C: A is now car 2, in the middle
    cols = q["architecture"]["cars"]
    assert [c["car"] for c in cols] == [3, 2, 1] and [c["name"] for c in cols] == ["Car C", "Car A", "Car B"]
    mid = cols[1]
    aux1 = next(n for n in q["architecture"]["nodes"] if n["id"] == "aux1")
    assert mid["x0"] <= aux1["x"] + 84 < mid["x1"] and aux1["x"] != x_aux1
    xs = [c["x0"] for c in cols]
    assert xs == sorted(xs)


def test_component_names_and_bogie_names_follow(project):
    p = project
    ws = _nodes(p, "wheelset")[0]
    old = str(ws["params"]["axle"])
    ws["name"] = f"Axle {old}"
    p["architecture"]["bogie_names"] = {"1.1": "Leading bogie"}
    q = reorder(p, [2, 1, 0])
    new = next(n for n in _nodes(q, "wheelset") if n["id"] == ws["id"])
    assert new["name"] == f"Axle {new['params']['axle']}" and new["params"]["axle"] != old
    assert q["architecture"]["bogie_names"] == {"3.1": "Leading bogie"}


def test_reverse_articulated_vehicle_keeps_the_joints():
    cars = [{"name": "A", "letter": "A", "bogies": [2, 2], "shared_next": True},
            {"name": "B", "letter": "B", "bogies": [2], "shared_next": True},
            {"name": "C", "letter": "C", "bogies": [3, 2]}]
    p = {"vehicle": {"layout": {"cars": cars}, "load_cases": ["AW0"],
                     "axles": {a.id: {"mass_t": {"AW0": float(i)}} for i, a in enumerate(axles_of({"cars": cars}))}},
         "architecture": {"nodes": [{"id": "w", "type": "wheelset", "name": "W", "params": {"axle": "1.2.1"}},
                                    {"id": "f", "type": "friction_brake", "name": "F", "params": {"bogie": "3.1"}}],
                          "links": []}}
    q = reorder(p, [2, 1, 0])
    nc = q["vehicle"]["layout"]["cars"]
    assert [c["letter"] for c in nc] == ["C", "B", "A"]
    # C: own [3, 2] mirrored → [2, 3], and the A–B… joint: B (shared with C) gave its bogie to C
    assert nc[0]["bogies"] == [2, 3, 2] and nc[0]["shared_next"]
    assert nc[1]["bogies"] == [2] and nc[1]["shared_next"]           # the A–B joint bogie is now B's last
    assert nc[2]["bogies"] == [2] and not nc[2].get("shared_next")
    # each axle keeps its mass: the joint bogie between A and B (old 1.2) is now 2.1, axles mirrored
    old = p["vehicle"]["axles"]
    new = q["vehicle"]["axles"]
    assert new["2.1.2"] == old["1.2.1"] and new["2.1.1"] == old["1.2.2"]
    assert new["1.3.1"] == old["2.1.2"]                               # B–C joint bogie (old 2.1) is now C's last
    assert new["1.2.3"] == old["3.1.1"]                               # C's first bogie (3 axles) mirrored
    assert sorted(new) == sorted(a.id for a in axles_of(q["vehicle"]["layout"]))
    nodes = {n["id"]: n for n in q["architecture"]["nodes"]}
    assert nodes["w"]["params"]["axle"] == "2.1.2" and nodes["f"]["params"]["bogie"] == "1.2"
    assert reorder(q, [2, 1, 0])["vehicle"] == p["vehicle"]           # reversing twice gives the vehicle back


def test_one_car_of_an_articulated_vehicle_cannot_move():
    cars = [{"name": "A", "bogies": [2, 2], "shared_next": True}, {"name": "B", "bogies": [2]}, {"name": "C", "bogies": [2]}]
    with pytest.raises(OrderError):
        reorder({"vehicle": {"layout": {"cars": cars}}}, [1, 0, 2])
    with pytest.raises(OrderError):
        reorder({"vehicle": {"layout": {"cars": cars}}}, [0, 0, 1])


def test_reorder_endpoint(project):
    out = api.vehicle_reorder(project, [2, 1, 0])["project"]
    assert [c["letter"] for c in out["vehicle"]["layout"]["cars"]] == ["C", "B", "A"]
    api.vehicle_info(out)                                              # the vehicle is still consistent
