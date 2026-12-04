"""Auxiliary balance: sums at nominal voltage, feeding through K_AUX, unfed loads, Excel export."""
import io
import math

import pytest
from openpyxl import load_workbook

from simtool.app import api
from simtool.auxiliaries import evaluate, feeding, validate
from simtool.auxiliaries.report import export


@pytest.fixture
def project():
    return api.load_example("example_project.yaml")["project"]


def mode(p, mid):
    return next(m for m in p["auxiliaries"]["modes"] if m["id"] == mid)


def case(p, cid):
    return next(c for c in p["auxiliaries"]["cases"] if c["id"] == cid)


def small(p):
    """Two converters, one load of 10 kW at cos φ 0.8 per car, coupler K1 open."""
    aux = p["auxiliaries"]
    aux["loads"] = [{"id": "X", "name": "Load", "system": "S", "units": {"1": 1, "2": 1, "3": 1}, "P_W": 10000, "cos_phi": 0.8}]
    aux["factors"] = {}
    aux["cases"] = [{"id": "c", "name": "C"}]
    return p


def test_sums_at_nominal_voltage(project):
    p = small(project)
    r = evaluate(p, mode(p, "normal"), case(p, "c"))
    c1, c2 = r["converters"]
    assert c1["P_W"] == pytest.approx(20000) and c2["P_W"] == pytest.approx(10000)      # cars 1–2 on AUX 1, car 3 on AUX 2
    assert c1["S_VA"] == pytest.approx(25000) and c1["Q_var"] == pytest.approx(15000)
    assert c1["cos_phi"] == pytest.approx(0.8)
    assert c1["utilisation"] == pytest.approx(max(25000 / 90000, 20000 / 75000))


def test_converter_out_with_coupler_closed(project):
    p = small(project)
    r = evaluate(p, mode(p, "aux1_out"), case(p, "c"))
    c1, c2 = r["converters"]
    assert c1["out"] and c1["P_W"] == 0
    assert c2["P_W"] == pytest.approx(30000) and not r["unfed"]


def test_converter_out_with_coupler_open_leaves_loads_unfed(project):
    p = small(project)
    m = {**mode(p, "aux1_out"), "couplers": {"K1": "open"}}
    r = evaluate(p, m, case(p, "c"))
    assert {u["car"] for u in r["unfed"]} == {1, 2}
    assert r["converters"][1]["P_W"] == pytest.approx(10000)
    assert next(x for x in r["rows"][0]["cars"] if x["car"] == 1)["network"] == "unfed"


def test_both_converters_coupled_share_the_load(project):
    p = small(project)
    m = {"id": "x", "name": "x", "converters_out": [], "couplers": {"K1": "closed"}}
    assert set(map(tuple, feeding(p, m).values())) == {("aux1", "aux2")}
    r = evaluate(p, m, case(p, "c"))
    assert r["converters"][0]["P_W"] == pytest.approx(15000) == r["converters"][1]["P_W"]


def test_groups_units_and_factors(project):
    r = evaluate(project, mode(project, "normal"), case(project, "summer"))
    comp = next(x for x in r["rows"] if x["id"] == "L6")             # 2 compressors per HVAC unit, one unit per car
    assert [c["units"] for c in comp["cars"]] == [2, 2, 2]
    heat = next(x for x in r["rows"] if x["id"] == "L7")
    assert heat["P_total_W"] == 0                                     # heaters off in summer
    car3 = next(c for c in comp["cars"] if c["car"] == 3)
    assert car3["bus"] == "HV3" and car3["network"] == "Auxiliary converter 2"   # feeder below BUS2


def test_overload_is_flagged(project):
    p = small(project)
    p["auxiliaries"]["loads"][0]["P_W"] = 40000
    r = evaluate(p, mode(p, "aux1_out"), case(p, "c"))
    c2 = r["converters"][1]
    assert not c2["pass"] and any("exceeds" in w for w in c2["warnings"])


def test_internal_fan_of_dead_converter_is_off(project):
    r = evaluate(project, mode(project, "aux2_out"), case(project, "summer"))
    fan = next(x for x in r["rows"] if x["id"] == "L4")
    assert fan["P_total_W"] == 0


def test_validation_and_example(project):
    assert validate(project) == []
    bad = api.json_copy(project)
    bad["auxiliaries"]["buses"][0]["converter"] = "nope"
    assert any("not in the architecture" in m for m in validate(bad))


def test_excel_export_structure(project):
    wb = load_workbook(io.BytesIO(export(project)))
    n = len(project["auxiliaries"]["modes"]) * len(project["auxiliaries"]["cases"])
    assert wb.sheetnames[:2] == ["Cover", "Summary"] and len(wb.sheetnames) == 2 + n
    s = wb["Summary"]
    head = next(i for i, r in enumerate(s.iter_rows(values_only=True), start=1) if r[0] == "Mode")
    assert s.max_row == head + n * 2
    assert s.cell(row=head, column=1).fill.fgColor.rgb.endswith("0B3F75")      # header in the primary colour


def test_parallel_converters_warning(project):
    """Closed K_AUX joining two in-service converters is allowed but warned (REQ-AUX-030)."""
    aux = project["auxiliaries"]
    k = aux["couplers"][0]["id"]
    mode = {"id": "both_k", "name": "Both in, K closed", "converters_out": [], "couplers": {k: "closed"}}
    r = evaluate(project, mode, aux["cases"][0])
    assert r["parallel"] and len(r["parallel"][0]) == 2
    assert all(any("in parallel with" in w for w in c["warnings"]) for c in r["converters"])
    normal = evaluate(project, aux["modes"][0], aux["cases"][0])
    assert not normal["parallel"]


def test_api_aux_info(project):
    r = api.aux_info(project, "aux1_out", "summer")
    assert r["mode"] == "aux1_out" and len(r["summary"]) == 9 and not r["warnings"]
    assert math.isclose(sum(c["P_W"] for c in r["evaluation"]["converters"]),
                        sum(row["P_total_W"] for row in r["evaluation"]["rows"]), rel_tol=1e-3)


# ---------------------------------------------------------------- K_AUX anywhere (REQ-AUX-021, REQ-AUX-024)
def _status(ev, load_name, car):
    row = next(r for r in ev["rows"] if r["name"] == load_name)
    return row["cars"][car - 1]["network"]


def _conv_P(ev, name):
    return next(c for c in ev["converters"] if c["name"] == name)["P_W"]


def test_kaux_defaults_coupler_open_others_closed(project):
    from simtool.auxiliaries.model import coupler_closed
    m = {"couplers": {}}
    assert not coupler_closed(m, {"id": "K1", "a": "BUS1", "b": "BUS2"})
    assert coupler_closed(m, {"id": "K9", "kind": "feeder", "bus": "SOCK1"})
    assert coupler_closed(m, {"id": "K8", "kind": "load", "load": "L1"})


def test_kaux_on_main_bus_between_cars(project):
    """An open K_AUX on BUS1 between cars 1 and 2: the loads of car 2 are cut from AUX 1 (disconnected, on purpose);
    with the coupler to BUS2 closed they are fed by AUX 2 instead."""
    aux = project["auxiliaries"]
    aux["couplers"].append({"id": "K2", "name": "K_AUX 2", "kind": "bus", "bus": "BUS1", "between": [1, 2]})
    m = {"id": "x", "name": "Split", "converters_out": [], "couplers": {"K1": "open", "K2": "open"}}
    c0 = case(project, aux["cases"][0]["id"])
    ref = evaluate(project, {**m, "couplers": {"K1": "open", "K2": "closed"}}, c0)
    ev = evaluate(project, m, c0)
    car2 = [r for r in ref["rows"] if r["cars"][1]["units"] and r["cars"][1]["network"] != "unfed"]
    assert car2 and all(_status(ev, r["name"], 2) == "disconnected" for r in car2)
    assert ev["disconnected"] and not [u for u in ev["unfed"] if u["car"] == 2]
    lost = sum(r["cars"][1]["units"] * r["P_W"] * r["cars"][1]["factor"] for r in car2)
    assert _conv_P(ev, "Auxiliary converter 1") == pytest.approx(_conv_P(ref, "Auxiliary converter 1") - lost, rel=1e-9)
    ev2 = evaluate(project, {**m, "couplers": {"K1": "closed", "K2": "open"}}, c0)
    assert all(_status(ev2, r["name"], 2) == "Auxiliary converter 2" for r in car2)


def test_kaux_on_subbus_and_load_feeders(project):
    aux = project["auxiliaries"]
    sub = next(b for b in aux["buses"] if b.get("parent"))
    under = [l for l in aux["loads"] if (l.get("bus") or {}).get(str(sub.get("car", 1))) == sub["id"]]
    assert under
    aux["couplers"] += [{"id": "K3", "name": "K_AUX 3", "kind": "feeder", "bus": sub["id"]},
                        {"id": "K4", "name": "K_AUX 4", "kind": "load", "load": "L1", "car": 3}]
    c0 = case(project, aux["cases"][0]["id"])
    base = {"id": "n", "name": "N", "converters_out": [], "couplers": {}}
    ev_on = evaluate(project, base, c0)
    ev = evaluate(project, {**base, "couplers": {"K3": "open", "K4": "open"}}, c0)
    car = int(sub.get("car", 1))
    for l in under:
        assert _status(ev_on, l["name"], car) != "disconnected" and _status(ev, l["name"], car) == "disconnected"
    l1 = next(l for l in aux["loads"] if l["id"] == "L1")
    assert _status(ev, l1["name"], 3) == "disconnected" and _status(ev, l1["name"], 1) != "disconnected"
    assert not validate(project)


def test_unfed_is_a_warning_disconnected_is_not(project):
    aux = project["auxiliaries"]
    c0 = case(project, aux["cases"][0]["id"])
    ev = evaluate(project, {"id": "o", "name": "O", "converters_out": ["aux2"], "couplers": {"K1": "open"}}, c0)
    assert ev["unfed"] and all(u["reason"] == "it reaches only converters out of service" for u in ev["unfed"]
                               if u["bus"])
    assert not ev["disconnected"]
