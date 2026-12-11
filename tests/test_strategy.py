"""Energy management strategies as state machines (REQ-VEH-052…054, Appendix B of the vehicle requirements)."""
from __future__ import annotations

import copy
import math
from pathlib import Path

import numpy as np
import pytest

from simtool.strategy import StrategyError, check, dump, parse
from simtool.strategy.engine import share, no_catenary
from simtool.strategy.requirements import rows, to_csv, to_markdown

from test_battery import _project

EXAMPLE = Path(__file__).parent / "data" / "strategy_illustrative.yaml"


def _example():
    return parse(EXAMPLE.read_bytes())


def _case_project(gap=True, **kw):
    """Example project with a small battery, the illustrative strategy chosen in its case and a section without
    catenary in the middle of the route."""
    p = _project(n_packs=40, soc0_pct=70, **kw)
    s = _example()
    p["vehicle"]["energy_strategies"] = [s]
    c = p["performance"]["cases"][0]
    c["energy_strategy"] = s["name"]
    if gap:
        c["no_catenary_km"] = "2.25-4.5"
    return p, c


# ------------------------------------------------------------------------------------------------------- the file
def test_example_is_valid_and_survives_export_and_import():
    s = _example()
    assert s["initial"] == "LINE_CHARGE" and len(s["states"]) == 5 and len(s["transitions"]) == 9
    assert all(st["sysfd"] for st in s["states"].values()) and all(t["sysfd"] for t in s["transitions"])
    assert parse(dump(s)) == s
    # the one shipped with simtool («New from the example») is the same
    from simtool import strategy
    assert (Path(strategy.__file__).parent / "example.yaml").read_bytes() == EXAMPLE.read_bytes()


def test_every_problem_is_listed_together():
    d = parse(EXAMPLE.read_text(encoding="utf-8"))
    bad = copy.deepcopy(dump(d))
    import yaml
    y = yaml.safe_load(bad)
    y["format"] = "other"
    y["colour"] = "red"
    y["states"]["LINE_ONLY"]["sysfd"] = ""
    y["states"]["LINE_ONLY"]["battery"] = "boost"
    y["states"]["LINE_CHARGE"].pop("charge_kW")
    y["states"]["HYBRID_BOOST"]["line_limit_kW"] = "p_unknown"
    y["transitions"][0]["when"] = "soc >= soc_hihg"
    y["transitions"][1]["when"] = "__import__('os').system('x')"
    y["transitions"][2]["to"] = "NOWHERE"
    y["transitions"][3]["sysfd"] = ""
    y["transitions"][4]["id"] = y["transitions"][5]["id"]
    with pytest.raises(StrategyError) as e:
        check(y)
    txt = "\n".join(e.value.problems)
    for part in ("format must be", "unknown key «colour»", "state LINE_ONLY: the SysFD reference", "battery must be one of",
                 "charge_kW is needed", "«p_unknown» is not a number or a parameter", "«soc_hihg» is not a signal, a parameter or a condition",
                 "call not allowed", "«NOWHERE» (to) does not exist", "transition T04: the SysFD reference", "the id is repeated"):
        assert part in txt, part
    assert len(e.value.problems) >= 11


@pytest.mark.parametrize("formula", ["os.system", "soc.real > 1", "[soc][0] > 1", "'a' == 'a'", "lambda: 1", "soc if soc else 1",
                                     "__builtins__", "soc >"])
def test_formulas_are_only_names_numbers_and_operators(formula):
    y = {"format": "simtool-strategy-1", "name": "x", "initial": "A",
         "states": {"A": {"sysfd": "1"}, "B": {"sysfd": "2"}},
         "transitions": [{"id": "T1", "from": "A", "to": "B", "when": formula, "sysfd": "3"}]}
    with pytest.raises(StrategyError):
        check(y)


def test_true_false_comparison_chains_and_any_state():
    y = {"format": "simtool-strategy-1", "name": "x", "initial": "A",
         "states": {"A": {"sysfd": "1"}, "B": {"sysfd": "2"}},
         "transitions": [{"id": "T1", "from": "*", "to": "B", "when": "line_available == false and 20 < soc <= 80", "sysfd": "3"},
                         {"id": "T2", "from": ["B"], "to": "A", "when": "true", "sysfd": "4"}]}
    s = check(y)
    assert s["transitions"][0]["from"] == ["*"] and s["states"]["A"]["battery"] == "idle"


def test_unreachable_state_and_duplicated_key_and_not_utf8():
    y = {"format": "simtool-strategy-1", "name": "x", "initial": "A", "states": {"A": {"sysfd": "1"}, "B": {"sysfd": "2"}},
         "transitions": []}
    with pytest.raises(StrategyError, match="B cannot be reached"):
        check(y)
    with pytest.raises(StrategyError, match="repeated"):
        parse("format: simtool-strategy-1\nname: a\nname: b\n")
    with pytest.raises(StrategyError, match="UTF-8"):
        parse(b"\xff\xfe\x00name")


# ------------------------------------------------------------------------------------------------- the sharing
def _st(**kw):
    s = {"line": True, "line_limit_kW": None, "battery": "idle", "priority": "line", "battery_limit_kW": None,
         "charge_kW": None, "regen": "battery_then_line"}
    s.update(kw)
    return s


VAL = lambda v: {"pmax": 600.0}.get(v, v)


@pytest.mark.parametrize("st, D, ok, expected", [
    (_st(battery="discharge", line_limit_kW="pmax"), 1000, True, (600, 400, 0)),       # line first, battery above it
    (_st(battery="discharge", line_limit_kW="pmax", battery_limit_kW=300), 1000, True, (600, 300, 100)),
    (_st(battery="discharge", priority="battery", battery_limit_kW=300), 1000, True, (700, 300, 0)),
    (_st(battery="discharge", line_limit_kW="pmax"), 1000, False, (0, 1000, 0)),         # no catenary
    (_st(battery="charge", line_limit_kW="pmax", charge_kW=150), 500, True, (600, -100, 0)),   # charge within the line limit
    (_st(battery="charge", charge_kW=150), 500, True, (650, -150, 0)),
    (_st(battery="charge", line_limit_kW=400, charge_kW=150), 500, True, (400, 0, 100)),
    (_st(battery="idle", line_limit_kW=400), 500, True, (400, 0, 100)),
    (_st(regen="battery", battery_limit_kW=200), -500, True, (0, -200, -300)),          # rest to the rheostat
    (_st(regen="battery_then_line", battery_limit_kW=200), -500, True, (-300, -200, 0)),
    (_st(regen="line_then_battery"), -500, True, (-500, 0, 0)),
    (_st(regen="line_then_battery"), -500, False, (0, -500, 0)),
    (_st(regen="line"), -500, False, (0, 0, -500)),
    (_st(regen="none"), -500, True, (0, 0, -500)),
])
def test_sharing_of_one_step(st, D, ok, expected):
    got = share(st, D, ok, VAL)
    assert got == pytest.approx(expected)
    line, bat, left = got
    assert line + bat + left == pytest.approx(D)          # nothing is lost


def test_sections_without_catenary():
    assert no_catenary(" 8-14; 20.5-21 ,1-2") == [(1, 2), (8, 14), (20.5, 21)]
    assert no_catenary("") == [] and no_catenary(None) == []
    for bad in ("8", "14-8", "a-b"):
        with pytest.raises(ValueError, match="Sections without catenary"):
            no_catenary(bad)


# ------------------------------------------------------------------------------------------- in a Performance case
def test_case_with_strategy_runs_the_state_machine_with_the_battery():
    from simtool.performance import batch
    p, c = _case_project()
    r = batch.run_case(p, c)
    b = r["batteries"][0]
    st = b["strategy"]
    tr = st["transitions"]
    # the section without catenary switches to the battery at its start and back at its end, with the SysFD reference
    into = [x for x in tr if x["id"] == "T05"]
    back = [x for x in tr if x["id"] == "T06"]
    assert into and back and 2.25 <= into[0]["x_km"] < 2.3 and 4.5 < back[0]["x_km"] < 4.55
    assert into[0]["sysfd"] == "§4.4.2" and into[0]["from"] != "BATTERY_ONLY" and into[0]["to"] == "BATTERY_ONLY"
    per = {q["state"]: q for q in st["per_state"]}
    assert per["BATTERY_ONLY"]["E_line_kWh"] == 0 and per["BATTERY_ONLY"]["E_battery_out_kWh"] > 0
    assert per["LINE_CHARGE"]["E_battery_in_kWh"] > 0
    # the line never gives power inside the section without catenary
    x = np.interp(b["t"], r["t"] - r["t"].min(), r["x"]) / 1e3
    inside = (x > 2.26) & (x < 4.49)
    assert inside.any() and np.all(st["P_line"][inside] <= 0) and np.all(st["P_line"][inside] == 0)
    # energies per state add up to those of the battery; times to the run
    s = b["summary"]
    assert sum(q["E_battery_out_kWh"] for q in st["per_state"]) == pytest.approx(s["E_discharged_kWh"], rel=.02)
    assert sum(q["E_battery_in_kWh"] for q in st["per_state"]) == pytest.approx(s["E_charged_kWh"], rel=.02)
    assert sum(q["time_s"] for q in st["per_state"]) == pytest.approx(b["t"][-1] - b["t"][0], rel=.01)
    # the battery charges from the line: its SOC ends higher than with no strategy (it would follow the whole demand)
    q = copy.deepcopy(p)
    q["performance"]["cases"][0]["energy_strategy"] = ""
    q["performance"]["cases"][0]["no_catenary_km"] = ""
    plain = batch.run_case(q, q["performance"]["cases"][0])["batteries"][0]
    assert "strategy" not in plain and s["soc_end"] > plain["summary"]["soc_end"]


def test_case_without_strategy_is_unchanged():
    from simtool.performance import batch
    p = _project()
    a = batch.run_case(p, p["performance"]["cases"][0])["batteries"][0]
    p["vehicle"]["energy_strategies"] = [_example()]           # kept in the project but not chosen
    b = batch.run_case(p, p["performance"]["cases"][0])["batteries"][0]
    assert a["summary"] == b["summary"] and np.array_equal(a["soc"], b["soc"])


def test_protection_by_temperature_has_priority():
    from simtool.performance import batch
    p, c = _case_project(gap=False)
    s = p["vehicle"]["energy_strategies"][0]
    s["parameters"]["t_batt_max"]["value"] = 25.0              # the cells start at 25 °C: protection as soon as they warm
    b = batch.run_case(p, c)["batteries"][0]
    tr = b["strategy"]["transitions"]
    assert tr and any(x["id"] == "T08" and x["to"] == "DEGRADED" for x in tr)
    deg = next(q for q in b["strategy"]["per_state"] if q["state"] == "DEGRADED")
    assert deg["time_s"] > 0 and deg["E_battery_out_kWh"] == 0


def test_strategy_errors_stop_the_case_with_a_clear_message():
    from simtool.performance import batch
    p, c = _case_project()
    c["energy_strategy"] = "Nope"
    assert "«Nope» is not in the project" in batch.run_cases(p)[0]["error"]
    p, c = _case_project()
    c["no_catenary_km"] = "9-3"
    assert "Sections without catenary" in batch.run_cases(p)[0]["error"]
    p, c = _case_project()
    p["architecture"]["nodes"] = [n for n in p["architecture"]["nodes"] if n["type"] != "traction_battery"]
    assert "no traction battery" in batch.run_cases(p)[0]["error"]
    p, c = _case_project()
    p["vehicle"]["energy_strategies"][0]["initial"] = "NOWHERE"     # a stored strategy edited by hand
    assert "is not valid" in batch.run_cases(p)[0]["error"]
    p, c = _case_project(gap=False)
    c["energy_strategy"] = ""
    c["no_catenary_km"] = "1-2"
    assert any("not used" in n for n in batch.run_case(p, c)["batteries"][0]["notes"])


def test_division_by_zero_names_the_transition():
    from simtool.performance import batch
    p, c = _case_project(gap=False)
    s = p["vehicle"]["energy_strategies"][0]
    s["transitions"][0]["when"] = "soc / (soc - soc) > 1"
    assert "transition T01: division by zero" in batch.run_cases(p)[0]["error"]


def test_esc_chopper_limits_the_power_asked_by_the_strategy():
    from simtool.performance import batch
    p, c = _case_project(esc={"type": "chopper", "P_kW": 100, "efficiency": 1.0})
    b = batch.run_case(p, c)["batteries"][0]
    assert np.abs(b["P_demand"]).max() > 100e3 and np.abs(b["P"]).max() <= 100e3 * 1.001
    assert b["summary"]["E_esc_cut_kWh"] > 0 and "strategy" in b


def test_results_and_pdf_show_the_strategy():
    from simtool.app import api
    from simtool.performance import batch
    p, c = _case_project()
    r = batch.run_case(p, c)
    d = api._case_detail(r)["batteries"][0]
    st = d["strategy"]
    assert st["name"] == p["vehicle"]["energy_strategies"][0]["name"] and st["n_transitions"] == len(st["transitions"])
    assert set(st["states"]) == set(p["vehicle"]["energy_strategies"][0]["states"])
    assert len(d["series"]["state"]) == len(d["series"]["t"]) == len(d["series"]["P_line_strategy"])
    import json
    json.dumps(d)                                            # the page receives it as JSON
    pdf = batch.pdf_report(p, [r])
    assert pdf[:4] == b"%PDF" and len(pdf) > 20000


def test_project_keeps_the_strategies_and_older_projects_get_an_empty_list():
    from simtool.core.project import empty_project, normalize
    assert empty_project()["vehicle"]["energy_strategies"] == []
    old = empty_project()
    del old["vehicle"]["energy_strategies"]
    assert normalize(old)["vehicle"]["energy_strategies"] == []


# ---------------------------------------------------------------------------------------- functional requirements
def test_requirements_one_per_initial_state_state_and_transition():
    s = _example()
    r = rows(s)
    assert len(r) == 1 + len(s["states"]) + len(s["transitions"])
    assert [x["id"] for x in r[:3]] == ["FUN-ENE-001", "FUN-ENE-002", "FUN-ENE-003"]
    assert all(x["sysfd"] != "—" for x in r)
    t03 = next(x for x in r if x["source"] == "transition:T03")
    assert t03["text"] == ("The energy management shall change from LINE_CHARGE or LINE_ONLY to HYBRID_BOOST when "
                           "p_demand > p_line_max (600 kW) and soc > soc_low (30 %).") and t03["sysfd"] == "§4.3.2"
    t08 = next(x for x in r if x["source"] == "transition:T08")
    assert "from any state" in t08["text"] and r.index(t08) == 1 + len(s["states"])    # priority 0 comes first
    st = next(x for x in r if x["source"] == "state:LINE_CHARGE")
    assert "charged from the line with p_charge (150 kW)" in st["text"] and "up to p_line_max (600 kW)" in st["text"]
    csv = to_csv(s)
    assert csv.startswith("﻿id;type;text;sysfd;source\n") and csv.count("\n") == len(r) + 1
    md = to_markdown(s)
    assert "SysFD-ENERGY (illustrative), version A" in md and "| p_line_max | parameter | kW | 600 |" in md
    assert "| soc | signal | % |" in md


def test_api_check_import_example_and_exports():
    import base64
    from simtool.app import api
    ex = api.strategy_example()
    assert ex["strategy"]["name"] == _example()["name"] and len(ex["requirements"]) == 15
    bad = api.strategy_check("format: simtool-strategy-1\nname: x\n")
    assert "problems" in bad and any("at least one state" in x for x in bad["problems"])
    imp = api.strategy_import(base64.b64encode(EXAMPLE.read_bytes()).decode())
    assert imp["strategy"] == ex["strategy"]
    assert api.strategy_export(ex["strategy"]).decode() == ex["yaml"]
    assert api.strategy_requirements(ex["strategy"], "csv").decode().startswith("﻿id;")
    assert api.strategy_requirements(ex["strategy"], "md").decode().startswith("# Functional requirements")
    with pytest.raises(api.UserError, match="not valid"):
        api.strategy_export({**ex["strategy"], "initial": "X"})
    with pytest.raises(api.UserError):
        api.strategy_requirements(None)
