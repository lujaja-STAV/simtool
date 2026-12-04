"""Diesel gensets (REQ-VEH-055…058), power source conditions of cases and static requirements (REQ-PERF-065, 066),
catenary along the routes (REQ-PERF-067) and the file format 8 (REQ-VEH-059). Generic, illustrative data only."""
import copy
import io
import math
from pathlib import Path

import numpy as np
import pytest
import yaml
from openpyxl import load_workbook

from simtool.core.library import DEFAULT_NOTCHES, defaults
from simtool.core.project import FORMAT_VERSION, normalize
from simtool.performance import batch, track
from simtool.performance.static import evaluate
from simtool.strategy import check
from simtool.strategy.engine import run_alone, share_all
from simtool.vehicle import genset
from simtool.vehicle.model import capability
from simtool.vehicle.powertrain import Graph, availability

from conftest import simple_project

DATA = Path(__file__).parent / "data"
NOTCHES = [[0, 600, 0, 10], [1, 900, 200, 50], [2, 1200, 400, 90]]


def with_genset(p, eta_g=0.9, eta_c=0.95, P_gen=1e4, P_conv=1e4, notches=NOTCHES, pantograph=True):
    """Adds engine → generator → converter → DC link to a project of conftest (and removes the pantograph)."""
    arch = p["architecture"]
    node = lambda i, t, **kw: arch["nodes"].append({"id": i, "type": t, "name": i, "x": 0, "y": 0,
                                                    "params": {**defaults(t), **kw}})
    node("de", "diesel_engine", notches=notches)
    node("tg", "traction_generator", P_kW=P_gen, efficiency=eta_g)
    node("gc", "generator_converter", P_kW=P_conv, efficiency=eta_c)
    arch["links"] += [{"id": "g1", "from": {"node": "de", "port": "shaft"}, "to": {"node": "tg", "port": "shaft"}},
                      {"id": "g2", "from": {"node": "tg", "port": "ac"}, "to": {"node": "gc", "port": "ac"}},
                      {"id": "g3", "from": {"node": "gc", "port": "dc"}, "to": {"node": "dc", "port": "c"}}]
    if not pantograph:
        arch["nodes"] = [n for n in arch["nodes"] if n["id"] != "pt"]
        arch["links"] = [l for l in arch["links"] if "pt" not in (l["from"]["node"], l["to"]["node"])]
    return p


# ------------------------------------------------------------------------------------------- notch table, genset
def test_notch_table_lists_every_problem():
    assert len(genset.notch_table(DEFAULT_NOTCHES)) == 9
    with pytest.raises(ValueError) as e:
        genset.notch_table([[0, 700, 5, 10], [2, 900, 100, 30], [3, 800, 50, -1], ["a", 1, 2, 3]])
    msg = str(e.value)
    for part in ("row 3: no value can be negative", "row 4", "without gaps", "its power must be 0 kW"):
        assert part in msg
    with pytest.raises(ValueError, match="at least idle"):
        genset.notch_table([[0, 700, 0, 10]])
    with pytest.raises(ValueError, match="cannot be lower"):
        genset.notch_table([[0, 700, 0, 10], [1, 900, 300, 40], [2, 1000, 200, 50]])


def test_power_follow_and_fuel_are_analytical():
    g = Graph.from_architecture(with_genset(simple_project(), P_gen=350, P_conv=300)["architecture"])
    gs, problems = genset.gensets(g)
    assert problems == [] and len(gs) == 1
    x = gs[0]
    assert x.P_dc(1) == pytest.approx(200e3 * 0.9 * 0.95)                    # η_gen · η_conv
    assert x.P_dc(2) == pytest.approx(min(min(400e3 * 0.9, 350e3) * 0.95, 300e3))   # cut at the ratings
    assert x.follow(0) == 0 and x.follow(100e3) == 1 and x.follow(200e3) == 2 and x.follow(1e9) == 2
    P1 = x.P_dc(1)
    assert x.fuel_L_h(1, P1) == pytest.approx(50) and x.fuel_L_h(1, P1 / 2) == pytest.approx(30)   # linear from idle
    assert x.fuel_L_h(0, 0) == 10
    r = genset.follow_run(gs, [0, 10, 20], [P1, P1, P1])                     # 20 s at the point of notch 1
    assert r["summary"]["fuel_L"] == pytest.approx(50 * 20 / 3600) and r["summary"]["notch_max"] == 1
    assert r["summary"]["E_dc_kWh"] == pytest.approx(P1 * 20 / 3.6e6)


def test_incomplete_gensets_are_reported():
    p = with_genset(simple_project())
    p["architecture"]["links"] = [l for l in p["architecture"]["links"] if l["id"] != "g2"]
    p["architecture"]["links"].append({"id": "gx", "from": {"node": "tg", "port": "ac"}, "to": {"node": "dc", "port": "c"}})
    gs, problems = genset.gensets(Graph.from_architecture(p["architecture"]))
    assert not gs and any("straight to the DC link" in x for x in problems)
    p = with_genset(simple_project())
    p["architecture"]["links"] = [l for l in p["architecture"]["links"] if l["id"] != "g1"]
    gs, problems = genset.gensets(Graph.from_architecture(p["architecture"]))
    assert any("no traction generator" in x for x in problems) and any("not driven by a diesel engine" in x for x in problems)


# -------------------------------------------------------------------------------------- availability by condition
def test_motors_pull_from_the_sources_of_the_condition():
    p = with_genset(simple_project(), pantograph=False)
    g = Graph.from_architecture(p["architecture"])
    assert availability(g, set(), {"line"}).traction == set()
    av = availability(g, set(), {"diesel"})
    assert av.traction == {"m1", "m2"} and av.regen == set()            # never regenerates into the diesel
    assert availability(g, {"de"}, {"diesel"}).traction == set()         # engine failed in the mode
    with pytest.raises(ValueError, match="no motor can pull"):
        capability(p, "AW0", source="electric")


def test_static_requirement_limited_by_the_diesel_power():
    """REQ-PERF-066: F ≤ P_sources · η / v. Efficiencies 1 in the conftest vehicle, so a = P/(m·v) above the effort."""
    p = with_genset(simple_project(F_motor_kN=100), eta_g=1, eta_c=1, P_gen=1e4, P_conv=1e4)
    P = 400e3                                                               # highest notch at the DC link
    m = 50e3
    v = 40 / 3.6
    q = {"id": "a", "type": "acc_at_speed", "v_kmh": 40, "limit": 0.1, "load": "AW0", "mode": "normal"}
    r = evaluate(p, {**q, "power_source": "diesel"})
    assert r["value"] == pytest.approx(P / v / m, rel=1e-3) and r["P_sources_kW"] == pytest.approx(400)
    assert evaluate(p, q)["value"] == pytest.approx(200e3 / m, rel=1e-3)   # electric: the motors (2 × 100 kN)
    r = evaluate(p, {**q, "power_source": "ess"})
    assert r["error"].startswith("Condition ESS") and "no motor can pull" in r["error"]


# ------------------------------------------------------------------------------------- strategy with the diesel
STRAT = {
    "format": "simtool-strategy-1", "name": "Line and diesel", "initial": "LINE",
    "parameters": {"p_line": {"value": 300}},
    "states": {"LINE": {"sysfd": "§1", "line_limit_kW": "p_line", "diesel": "follow", "battery": "idle"},
               "DIESEL": {"sysfd": "§2", "line": False, "diesel": "notch", "diesel_notch": 2, "battery": "idle"}},
    "transitions": [{"id": "T1", "from": "LINE", "to": "DIESEL", "when": "not line_available", "sysfd": "§3"},
                    {"id": "T2", "from": "DIESEL", "to": "LINE", "when": "line_available", "sysfd": "§4"}]}


def test_strategy_file_checks_the_diesel_keys():
    s = check(STRAT)
    assert s["states"]["LINE"]["diesel"] == "follow" and s["states"]["DIESEL"]["diesel_notch"] == 2
    bad = copy.deepcopy(STRAT)
    bad["states"]["LINE"]["diesel"] = "turbo"
    bad["states"]["DIESEL"]["diesel_notch"] = None
    bad["states"]["DIESEL"]["sources"] = ["line", "line"]
    with pytest.raises(ValueError) as e:
        check(bad)
    assert "diesel must be one of" in str(e.value) and "diesel_notch is needed" in str(e.value)
    assert "each one once" in str(e.value)


def test_sharing_line_then_diesel_and_fixed_notch():
    gs = genset.gensets(Graph.from_architecture(with_genset(simple_project(), eta_g=1, eta_c=1)["architecture"]))[0]
    s = check(STRAT)
    val = lambda v: s["parameters"][v]["value"] if isinstance(v, str) else v
    r = share_all(s["states"]["LINE"], 450, True, val, gs, battery=False)
    assert (r["line"], r["diesel"], r["left"], r["notch"]) == (300, 150, 0, 1)       # line limit, then the diesel
    assert r["fuel_L_h"] == pytest.approx(10 + 40 * 150 / 200)
    r = share_all(s["states"]["DIESEL"], 100, False, val, gs, battery=False)        # the state has no line
    assert (r["line"], r["diesel"], r["notch"]) == (0, 100, 2)                       # runs in notch 2, gives 100
    r = share_all(s["states"]["DIESEL"], 500, False, val, gs, battery=False)
    assert r["diesel"] == 400 and r["left"] == 100
    r = share_all(s["states"]["LINE"], -200, True, val, gs, battery=False)
    assert r["line"] == -200 and r["diesel"] == 0 and r["notch"] == 0                 # braking: never to the diesel


def test_state_machine_without_battery_uses_the_diesel_where_there_is_no_catenary():
    gs = genset.gensets(Graph.from_architecture(with_genset(simple_project(), eta_g=1, eta_c=1)["architecture"]))[0]
    t = np.linspace(0, 100, 101)
    x = np.linspace(0, 2000, 101)                                     # m
    r = run_alone(check(STRAT), t, np.full(101, 200e3), np.full(101, 72.0), x, gaps=[(1.0, 1.5)], gensets=gs)
    assert [tr["id"] for tr in r["transitions"]] == ["T1", "T2"]
    assert r["diesel"]["summary"]["E_dc_kWh"] == pytest.approx(200 * 25 / 3600, rel=0.05)   # 25 s without catenary
    assert r["totals"]["E_not_supplied_kWh"] == pytest.approx(0, abs=1e-9)


# ----------------------------------------------------------------------------------------- cases by condition
def _route(length=2000.0, gaps=()):
    tr = track.validate({"id": "r", "name": "R", "gradients": [[0, length, 0]], "curves": [],
                         "speed_limits": [[0, length, 60]], "stops": [[0, "A", "station", None, None],
                                                                      [length, "B", "station", None, None]],
                         "no_catenary": [list(g) for g in gaps]})
    return tr


def _case(p, **kw):
    p["performance"]["tracks"] = [_route(gaps=kw.pop("gaps", ()))]
    c = {"id": "C1", "name": "c", "track": "r", "load": "AW0", "mode": "normal", "aux_P_kW": 0, "a_max_mps2": 5,
         "adhesion_traction": 1.0, "adhesion_brake": 1.0, "U_traction_V": 1000, "U_regen_V": 1000, "U_rheostatic_V": 1000,
         **kw}
    p["performance"]["cases"] = [c]
    return p, c


def test_diesel_case_follows_the_demand_and_burns_fuel():
    p, c = _case(with_genset(simple_project(F_motor_kN=100), eta_g=1, eta_c=1), power_source="diesel", aux_P_kW=20)
    r = batch.run_cases(p)[0]
    assert "error" not in r, r.get("error")
    g = r["gensets"]
    assert g["summary"]["fuel_L"] > 0 and g["summary"]["notch_max"] == 2
    assert r["summary"]["E_line_in_kWh"] == 0 and np.all(np.asarray(r["I_line"]) == 0)      # no catenary used
    assert r["summary"]["P_sources_kW"] == pytest.approx(400)
    assert np.max(r["P_sources"]) <= 400e3 * 1.001                                          # traction cut at the diesel
    assert g["summary"]["E_dc_kWh"] == pytest.approx(r["summary"]["E_sources_in_kWh"], rel=0.02)
    assert r["batteries"] == [] and r["summary"]["E_regenerated_kWh"] == pytest.approx(0, abs=1e-9)


def test_electric_case_cannot_cross_a_gap_that_needs_power():
    p = simple_project()
    p["performance"]["tracks"] = [_route()]
    p, c = _case(p, power_source="electric", gaps=[(0, 300)])
    r = batch.run_cases(p)[0]
    assert "no catenary from 0 m to 300 m" in r["error"]
    p, c = _case(simple_project(), power_source="electric", gaps=[(800, 1200)])       # coasts through it
    r = batch.run_cases(p)[0]
    assert "error" not in r
    x, P = np.asarray(r["x"]), np.asarray(r["P_line"])
    assert np.all(P[(x > 810) & (x < 1190)] <= 1e-9) and r["no_catenary_m"] == [[800.0, 1200.0]]


def test_hybrid_case_with_line_and_diesel_strategy():
    p = with_genset(simple_project(F_motor_kN=100), eta_g=1, eta_c=1)
    p["vehicle"]["energy_strategies"] = [check(STRAT)]
    p, c = _case(p, power_source="hybrid", energy_strategy="Line and diesel", gaps=[(600, 1400)])
    r = batch.run_cases(p)[0]
    assert "error" not in r, r.get("error")
    g = r["gensets"]
    assert g["strategy"]["name"] == "Line and diesel" and g["summary"]["fuel_L"] > 0
    assert {t["id"] for t in g["strategy"]["transitions"]} >= {"T1"}


def test_ess_and_electric_conditions_ignore_the_strategy():
    p = with_genset(simple_project())
    p["vehicle"]["energy_strategies"] = [check(STRAT)]
    p, c = _case(p, power_source="electric", energy_strategy="Line and diesel")
    r = batch.run_cases(p)[0]
    assert "error" not in r and r["gensets"] is None and r["batteries"] == []


# --------------------------------------------------------------------------------------- track data, catenary
def test_template_has_the_catenary_column_and_old_files_have_catenary_everywhere():
    wb = load_workbook(io.BytesIO(track.template_xlsx()))
    assert wb["Line 1 outbound"].cell(1, 9).value == "catenary"
    tr = {t["name"]: t for t in track.read_xlsx(track.template_xlsx())}
    assert tr["Line 1 outbound"]["no_catenary"] == [[4300.0, 6000.0]]
    L = tr["Line 1 outbound"]["stops"][-1][0]
    assert tr["Line 1 inbound"]["no_catenary"] == [[L - 6000.0, L - 4300.0]]                # reversed with its section
    old = [[0, 0, 0, 60, "A", "station", None, None], [1000, None, None, None, "B", "station", None, None]]
    assert track.from_rows("Old", old)["no_catenary"] == []
    with pytest.raises(ValueError, match="catenary must be yes or no"):
        track.from_rows("Bad", [[0, 0, 0, 60, "A", "station", None, None, "maybe"],
                                [1000, None, None, None, "B", "station", None, None, None]])


# ---------------------------------------------------------------------------------------------- file format 8
def test_project_of_format_7_opens_in_format_8():
    old = yaml.safe_load((DATA / "project_format7.yaml").read_text(encoding="utf-8"))
    assert old["format_version"] == 7
    p = normalize(copy.deepcopy(old))
    assert p["format_version"] == FORMAT_VERSION and FORMAT_VERSION >= 8
    rot = {n["type"]: n.get("rotation") for n in p["architecture"]["nodes"] if n["type"] in ("esc", "traction_battery")}
    assert rot == {"esc": 180, "traction_battery": 180}                   # ports swapped: drawn as before
    assert {c["power_source"] for c in p["performance"]["cases"]} == {"hybrid"}
    assert {q["power_source"] for q in p["performance"]["requirements"]} == {"electric"}
    assert not any("rotation" in n for n in p["architecture"]["nodes"] if n["type"] not in ("esc", "traction_battery"))
    r = {x["case"]["id"]: x for x in batch.run_cases(p, ["C-01", "C-ES"])}
    assert all("error" not in x for x in r.values()), [x.get("error") for x in r.values()]
    assert r["C-ES"]["batteries"][0]["strategy"]["name"]


def test_exports_show_the_diesel():
    from simtool.performance import exports
    from simtool.strategy.requirements import rows
    texts = [r["text"] for r in rows(check(STRAT))]
    assert any("lowest notch that covers" in t for t in texts) and any("in notch 2" in t for t in texts)
    p, c = _case(with_genset(simple_project(F_motor_kN=100), eta_g=1, eta_c=1), power_source="diesel")
    res = batch.run_cases(p)
    pdf = batch.pdf_report(p, res)
    assert pdf[:4] == b"%PDF" and len(pdf) > 10000
    wb = load_workbook(io.BytesIO(exports.results_excel(p, res)))
    assert "Diesel" in wb.sheetnames
    assert any("Power from the sources" in str(h) for row in wb["C1"].iter_rows(max_row=6, values_only=True) for h in row)
