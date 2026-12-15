"""Thermal validation of the traction battery (REQ-THERM-038…043). Invented models only (tests/data/battery_*)."""
import json
import copy
import math

import numpy as np
import pytest

from simtool.battery.model import build
from simtool.thermal import battery as tb

from test_battery import CELL, PACK, _project


def _node(p):
    return next(n for n in p["architecture"]["nodes"] if n["type"] == "traction_battery")


def test_lumped_node_against_the_analytical_solution():
    """No current, ambient cooling, cell starting hot: T(t) = Ta + (T0 − Ta)·exp(−G·t/C) (REQ-THERM-043)."""
    bat, _ = build(CELL, dict(ns=10, np=1, cooling="ambient", G_amb_W_per_K_cell=0.5, T0_C=20, T_amb_C=20))
    C, G = bat.cell.Cth, 0.5
    tau = C / G
    t = np.array([0.0, 2 * tau])
    r = bat.simulate(t, np.zeros(2), soc0=0.5, T0=60, T_amb=20, dt=0.5)
    T_an = 20 + 40 * math.exp(-2)
    assert r["summary"]["T_end_C"] == pytest.approx(T_an, abs=0.01 * 40)
    assert r["state_end"]["T"] == pytest.approx(r["summary"]["T_end_C"])


def test_ambient_series_and_rc_state():
    bat, _ = build(CELL, dict(ns=10, np=1, cooling="ambient", G_amb_W_per_K_cell=5, T0_C=20, T_amb_C=20))
    t = np.array([0.0, 3600.0])
    r = bat.simulate(t, np.zeros(2), soc0=0.5, T0=20, T_amb=np.array([20.0, 40.0]), dt=1.0)
    assert r["T_coolant"][0] == pytest.approx(20, abs=0.01) and r["T_coolant"][-1] == pytest.approx(40, abs=0.01)
    assert 30 < r["summary"]["T_end_C"] < 40


def test_first_cycle_is_the_performance_result():
    """One time, same ambient: the thermal run is exactly the battery result of the case (REQ-THERM-039)."""
    from simtool.performance import batch
    p = _project()
    res = batch.run_case(p, p["performance"]["cases"][0])
    b = res["batteries"][0]
    run = tb.run_case(p, res, _node(p))
    assert run["cycles"] == 1
    assert run["max"]["cell"] == pytest.approx(b["summary"]["T_max_C"])
    assert run["max"]["cell_end"] == pytest.approx(b["summary"]["T_end_C"])
    assert np.allclose(run["T"], b["T"])


def test_cycles_carry_the_state_and_steady_state_converges():
    from simtool.performance import batch
    p = _project(n_packs=40, cooling="ambient", G_amb_W_per_K_cell=0.5)
    cid = p["performance"]["cases"][0]["id"]
    res = batch.run_case(p, p["performance"]["cases"][0])
    p["thermal"] = {"cases": {cid: {"repeat": "cycles", "cycles": 3}}}
    r3 = tb.run_case(p, res, _node(p))
    assert r3["cycles"] == 3 and len(r3["T"]) == 3 * len(res["batteries"][0]["T"])
    ends = [e["cell_C"] for e in r3["cycle_ends"]]
    assert ends[0] < ends[1] < ends[2]                       # warms up cycle after cycle
    assert np.all(np.diff(r3["time"]) > 0)
    p["thermal"] = {"cases": {cid: {"repeat": "steady"}}, "steady_tol_K": 0.5, "steady_max_cycles": 40}
    rs = tb.run_case(p, res, _node(p))
    assert rs["steady"] is not None
    if rs["steady"]["converged"]:
        assert rs["steady"]["max_diff_K"] < 0.5


def test_case_ambient_and_initial_temperature_and_limits():
    from simtool.performance import batch
    p = _project()
    cid = p["performance"]["cases"][0]["id"]
    res = batch.run_case(p, p["performance"]["cases"][0])
    p["thermal"] = {"cases": {cid: {"ambient_C": 5, "bat_T0_C": 40}}}
    run = tb.run_case(p, res, _node(p))
    assert run["ambient_C"] == 5 and run["T0_C"] == 40 and run["T"][0] == pytest.approx(40, abs=0.5)
    lim = tb.limits(_node(p))
    assert lim["cell"] == PACK["cell"]["limits"]["T_validated_C"][1] and lim["cell_origin"].startswith("model")
    _node(p)["params"]["T_cell_max_C"] = 30
    run = tb.run_case(p, res, _node(p))
    assert run["limits"]["cell"] == 30 and "cell" in run["over"]
    assert "0 of 1" in tb.check_text([run])


def test_soc_drift_is_never_silent():
    bat_p = _project(n_packs=10)
    node = _node(bat_p)
    prof = {"t": np.array([0.0, 600.0]), "P_W": np.array([2e5, 2e5]), "T_amb": np.array([np.nan, np.nan]), "name": "x"}
    bat_p["thermal"] = {"repeat": "cycles", "cycles": 2}
    run = tb.run_profile(bat_p, node, prof, {"repeat": "cycles", "cycles": 2})
    assert any("not charge-sustaining" in n for n in run["notes"])


def test_external_profile_template_round_trip(tmp_path):
    p = _project()
    raw = tb.profile_template(p)
    prof = tb.read_profile(raw, "t.xlsx")
    assert list(prof["t"][:2]) == [0, 10] and prof["P_W"][2] == pytest.approx(4e5)
    run = tb.run_profile(p, _node(p), prof, {"ambient_C": 30, "repeat": "duration", "duration_h": 0.1})
    assert run["time"][-1] == pytest.approx(360, abs=1)
    assert run["ambient_C"] == 30
    with pytest.raises(ValueError, match="time_s and power_kW"):
        from simtool.core import xlsx
        b = xlsx.Book("x", p)
        b.table("S", ["a", "b"], [[1, 2]])
        tb.read_profile(b.to_bytes(), "bad.xlsx")


def test_components_read_only_and_reports():
    from simtool.core.pdfreport import PdfReport
    from simtool.core import xlsx
    from simtool.performance import batch
    p = _project()
    c = tb.components(p)
    assert c[0]["model"] == PACK["name"] and not c[0]["problems"] and "cooling" in c[0]
    res = batch.run_cases(p)
    runs, errors = tb.run_results(p, res)
    assert runs and not errors
    rows, red = tb.table_rows(runs)
    assert len(rows[0]) == len(tb.TABLE_HEAD)
    book = xlsx.Book("t", p)
    tb.excel_sheets(book, runs)
    assert book.to_bytes()[:2] == b"PK"
    pdf = batch.pdf_report(p, res)
    assert pdf[:4] == b"%PDF"


def test_api_routes():
    import base64
    from simtool.app import api
    p = _project(T_cell_max_C=26)
    info = api.thermal_battery_info(p)
    assert info["batteries"][0]["limits"]["cell"] == 26 and info["cases"]
    th = info["batteries"][0]["thermal"]                       # shown in Component data (REQ-THERM-044)
    assert th["C_J_per_K"] > 0 and th["G_W_per_K"] >= 0 and th["cells"] == info["batteries"][0]["size"]["cells"]
    json.dumps(info)
    r = api.thermal_battery_run(p)
    assert r["cases"][0]["cell_max_C"] > 0 and r["detail"]["series"]["T"] and "within the limits" in r["limits_check"]
    raw = api.thermal_battery_profile_template(p)
    out = api.thermal_battery_profile_run(p, "t.xlsx", base64.b64encode(raw).decode(), {"repeat": "cycles", "cycles": 2})
    assert out["summary"]["cycles"] == 2 and len(out["cycle_ends"]) == 2
    assert api.thermal_export(p)[:2] == b"PK"


def _pdf_heads(monkeypatch, p, content):
    from simtool.core import pdfreport
    from simtool.performance import batch
    seen = {}
    monkeypatch.setattr(pdfreport.PdfReport, "build", lambda self: seen.setdefault("items", self.items) and b"%PDF")
    batch.pdf_report(p, batch.run_cases(p), content)
    return [i["title"] for i in seen["items"] if i["kind"] == "heading" and i["level"] == 1]


def test_report_has_its_own_check_box_for_the_battery(monkeypatch):
    """REQ-PERF-098 (1): the battery section is chosen on its own, independent of the motor section."""
    p = _project()
    bat, mot = "Thermal validation of the traction battery", "Thermal validation of the traction motor"
    heads = _pdf_heads(monkeypatch, p, None)
    assert bat in heads and mot in heads
    heads = _pdf_heads(monkeypatch, p, {"thermal": False})
    assert bat in heads and mot not in heads
    heads = _pdf_heads(monkeypatch, p, {"thermal": True, "thermal_battery": False})
    assert bat not in heads and mot in heads


def test_sweep_follows_the_battery_temperatures():
    """REQ-PERF-098 (2): «Battery temperatures» in the sweeps and the battery parameters that change them."""
    from simtool.performance import sweep
    p = _project()
    ids = {x["id"] for x in sweep.parameters(p)}
    assert {"component:traction_battery:T_amb_C", "component:traction_battery:T0_C", "component:traction_battery:share_pct"} <= ids
    out = sweep.run(p, "component:traction_battery:T0_C", 20, 30, 2, thermal=False, battery=True)
    cell = out["cases"][0]["metrics"]["cell_max_C"]
    assert "cell_max_C" in out["metrics"] and all(v is not None for v in cell) and cell[1] > cell[0]
    off = sweep.run(p, "component:traction_battery:T_amb_C", 10, 30, 2, thermal=False, battery=False)
    assert "cell_max_C" not in off["metrics"]


def test_battery_columns_of_another_software_are_read():
    """REQ-PERF-102: battery columns pasted from Excel: roles and units found, K to °C, p.u. to %."""
    from simtool.performance import external
    r = external.read("Time [s]\tP bat [kW]\tT cell [°C]\tSOC [%]\n0\t0\t25\t80\n1\t200\t25,1\t79,9\n2\t-100\t25,2\t79,95")
    assert r["kind"] == "battery" and r["roles"] == ["time", "power", "cell", "soc"] and "error" not in r
    r = external.read("0\t0\t298.15\t0.8\n10\t100000\t299.15\t0.79", kind="battery")
    cy = r["cycle"]
    assert r["units"] == {"time": "s", "power": "W", "cell": "K", "soc": "p.u."}
    assert cy["power"][1] == pytest.approx(100) and cy["cell"][0] == pytest.approx(25) and cy["soc"][1] == pytest.approx(79)
    r = external.read("0\t0\t0\n1\t1\t1", kind="battery", roles=["time", "ignore", "ignore"])
    assert "at least one" in r["error"]


def test_battery_compared_with_its_thermal_run():
    """REQ-PERF-102: the SimTool battery of the case against itself gives no difference; the figures are those of the run."""
    from simtool.app import api
    from simtool.performance import batch
    p = _project()
    res = batch.run_cases(p)[0]
    run = tb.run_case(p, res, tb.brun.nodes(p)[0])
    cycle = {"kind": "battery", "case": res["case"]["id"], "t": list(run["time"] - run["time"][0]),
             "power": list(run["P"] / 1e3), "cell": list(run["T"]), "soc": list(run["soc"] * 100)}
    out = api.perf_external_compare(p, cycle)
    keys = {x["key"] for x in out["rows"]}
    assert {"T_max_C", "soc_min_pct", "E_dis_kWh", "P_dis_kW"} <= keys
    assert all(abs(x["diff"]) < 1e-6 for x in out["rows"])
    assert out["battery"]["id"] == "bat1" and set(out["simtool"]) == {"t", "P", "T", "soc"}
    only_T = api.perf_external_compare(p, {**cycle, "power": None, "soc": None})
    assert {x["key"] for x in only_T["rows"]} == {"duration_s", "T_max_C", "T_end_C"}
