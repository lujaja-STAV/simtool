"""Energy strategies edited in the application (REQ-VEH-079…086): named conditions, one state machine for the vehicle
with the signals of each battery, line voltage by section, auxiliaries fed by one source, templates, check and «Try it»."""
from __future__ import annotations

import copy

import numpy as np
import pytest

from simtool.strategy import StrategyError, check, dump, parse
from simtool.strategy.engine import Controller, line_voltage, share_all
from simtool.strategy.requirements import rows
from simtool.strategy.review import review, sentence, try_step
from simtool.strategy.templates import TEMPLATES, catalogue, make

from test_battery import _project


def _two_states(**cond):
    """Line + charging ↔ Line only on a named condition of battery «b1»."""
    return check({
        "format": "simtool-strategy-1", "name": "Two", "parameters": {"soc_hi": {"value": 80, "unit": "%"}},
        "conditions": {"C1": {"name": "Full", "items": [{"signal": "soc", "of": "b1", "op": ">=", "value": "soc_hi"}], **cond},
                       "C2": {"name": "Needs charge", "items": [{"signal": "soc", "of": "b1", "op": "<", "value": 75}]}},
        "initial": "CHARGE",
        "states": {"CHARGE": {"sysfd": "§1", "battery": "charge", "charge_kW": 100},
                   "IDLE": {"sysfd": "§2", "battery": "idle"}},
        "transitions": [{"id": "T01", "from": "CHARGE", "to": "IDLE", "when": "C1", "sysfd": "§3"},
                        {"id": "T02", "from": "IDLE", "to": "CHARGE", "when": "C2", "sysfd": "§4", "returns": "T01"}]})


# ------------------------------------------------------------------------------------------------- the file
def test_conditions_layout_and_returns_survive_export_and_import():
    s = _two_states(hold_s=3)
    s["layout"] = {"CHARGE": [10, 20], "IDLE": [300, 20]}
    s["states"]["IDLE"]["aux_from"] = "battery"
    t = parse(dump(check(s)))
    assert t["conditions"]["C1"] == {"name": "Full", "match": "all", "hold_s": 3.0,
                                     "items": [{"signal": "soc", "op": ">=", "value": "soc_hi", "of": "b1"}]}
    assert t["layout"]["IDLE"] == [300.0, 20.0] and t["transitions"][1]["returns"] == "T01"
    assert t["states"]["IDLE"]["aux_from"] == "battery" and t["states"]["CHARGE"]["aux_from"] == "traction"


def test_every_problem_of_the_conditions_is_listed():
    s = copy.deepcopy(_two_states())
    s["conditions"]["C3"] = {"name": "x", "match": "some", "hold_s": -1,
                             "items": [{"signal": "volts", "op": "<", "value": 1}, {"signal": "v_kmh", "of": "b1", "op": "<", "value": 1},
                                       {"signal": "line_available", "op": "<", "value": True}, {"signal": "soc", "op": "~", "value": "nope"}]}
    s["conditions"]["soc"] = {"name": "clash", "items": [{"signal": "soc", "op": "<", "value": 1}]}
    s["transitions"][0]["returns"] = "T99"
    s["states"]["IDLE"]["aux_from"] = "solar"
    with pytest.raises(StrategyError) as e:
        check(s)
    txt = "\n".join(e.value.problems)
    for part in ("match must be all or any", "hold_s must be", "«volts» is not a signal", "«of» is only for the signals of a battery",
                 "«line_available» is yes or no", "the comparison «~»", "the value «nope»", "condition soc: the id is the name of a signal",
                 "returns «T99» is not a transition", "aux_from must be one of"):
        assert part in txt, part


# ------------------------------------------------------------------------------------------------- the engine
def _run(s, socs, n=10, **kw):
    """Steps of 1 s with the SOC of each battery given by a function of the step."""
    ids = list(socs)
    t = np.arange(n + 1, dtype=float)
    c = Controller(s, t, np.full(n + 1, 200e3), np.zeros(n + 1), np.zeros(n + 1), batteries=ids, **kw)
    out = []
    for k in range(n):
        out.append(c.step(k, k + 0.5, {b: f(k) for b, f in socs.items()}, {b: 25.0 for b in ids}))
    return c, out


def test_one_machine_reads_one_battery_by_its_id():
    s = _two_states()
    # b1 reaches 80 % at step 4; b2 never matters
    c, out = _run(s, {"b1": lambda k: 0.5 + 0.08 * k, "b2": lambda k: 0.1})
    assert [x["id"] for x in c.log][:1] == ["T01"] and c.log[0]["t_s"] == pytest.approx(4.5)
    # one state for the vehicle: both batteries charge together, then both are idle; equal shares of the power
    assert out[0]["b1"] == pytest.approx(out[0]["b2"]) and out[0]["b1"] < 0
    assert out[5]["b1"] == pytest.approx(0, abs=1e-9) or out[5]["b1"] > 0


def test_held_for_time_delays_the_condition():
    c0, _ = _run(_two_states(), {"b1": lambda k: 0.9})
    c3, _ = _run(_two_states(hold_s=3), {"b1": lambda k: 0.9})
    assert c0.log[0]["t_s"] == pytest.approx(0.5) and c3.log[0]["t_s"] == pytest.approx(3.5)


def test_unknown_battery_in_a_condition_is_a_clear_error():
    with pytest.raises(ValueError, match="traction battery «b1» is not in the architecture"):
        _run(_two_states(), {"other": lambda k: 0.5})


def test_limits_of_the_state_are_shared_by_the_shares_of_the_batteries():
    st = check({"format": "simtool-strategy-1", "name": "x", "initial": "A",
                "states": {"A": {"sysfd": "§", "line_limit_kW": 300, "battery": "discharge"}}, "transitions": []})["states"]["A"]
    whole = share_all(st, 500, True, lambda v: v)
    parts = [share_all(st, 500 * w, True, lambda v: v, w=w) for w in (0.25, 0.75)]
    assert sum(p["line"] for p in parts) == pytest.approx(whole["line"]) == pytest.approx(300)
    assert sum(p["battery"] for p in parts) == pytest.approx(whole["battery"]) == pytest.approx(200)
    assert parts[1]["battery"] == pytest.approx(3 * parts[0]["battery"])


def test_auxiliaries_from_the_battery_and_fallback_to_traction():
    st = check({"format": "simtool-strategy-1", "name": "x", "initial": "A",
                "states": {"A": {"sysfd": "§", "battery": "idle", "aux_from": "battery", "line": True}}, "transitions": []})["states"]["A"]
    r = share_all(st, 300, True, lambda v: v, aux=50)                # 250 kW traction + 50 kW auxiliaries
    assert r["battery"] == pytest.approx(50) and r["line"] == pytest.approx(250) and r["aux_given"] == 50
    st2 = {**st, "aux_from": "diesel"}                                 # no diesel: the auxiliaries go with traction
    r2 = share_all(st2, 300, True, lambda v: v, aux=50)
    assert r2["line"] == pytest.approx(300) and r2["battery"] == 0 and r2["aux_given"] == 0
    st3 = {**st, "aux_from": "traction"}                              # the default: as before
    assert share_all(st3, 300, True, lambda v: v, aux=50)["line"] == pytest.approx(300)


def test_line_voltage_by_section_is_a_signal():
    assert line_voltage("8-14: 600; 0-8:750") == [(0.0, 8.0, 750.0), (8.0, 14.0, 600.0)]
    for bad in ("8-14", "14-8: 600", "a-b: 1"):
        with pytest.raises(ValueError, match="Line voltage by section"):
            line_voltage(bad)
    s = check({"format": "simtool-strategy-1", "name": "x", "initial": "A",
               "conditions": {"C1": {"name": "Low voltage", "items": [{"signal": "u_line", "op": "<", "value": 550}]}},
               "states": {"A": {"sysfd": "§"}, "B": {"sysfd": "§"}},
               "transitions": [{"id": "T1", "from": "A", "to": "B", "when": "C1", "sysfd": "§"}]})
    t = np.arange(11.0)
    c = Controller(s, t, np.zeros(11), np.zeros(11), t * 1000.0, batteries=["b"], u_sections=line_voltage("4-6: 500"), u_nominal=750)
    for k in range(10):
        c.step(k, k + 0.5, {"b": 0.5}, {"b": 25.0})
    assert c.log and c.log[0]["x_km"] == pytest.approx(4.5)


# ------------------------------------------------------------------------------------------------- with the battery model
def test_one_battery_gives_the_results_of_before():
    """REQ-VEH-085: with one battery the joint run equals the run of the battery alone with the strategy."""
    from simtool.battery import run as brun
    from simtool.battery.model import build
    from simtool.performance import batch
    from test_strategy import _case_project
    p, c = _case_project()
    r = batch.run_case(p, c)
    joint = r["batteries"][0]
    n = brun.nodes(p)[0]
    esc, _ = brun.esc_of(p, n)
    bat, s = build(n["params"]["model"], n["params"], esc)
    strategy, gaps = brun.strategy_of(p, c)
    alone = bat.from_run(r, share=s["share"], soc0=s["soc0"], T0=s["T0"], T_amb=s["T_amb"], strategy=strategy,
                         gaps=sorted(set(gaps) | {(a / 1e3, b / 1e3) for a, b in r.get("no_catenary_m") or []}))
    assert np.allclose(joint["soc"], alone["soc"]) and joint["summary"] == pytest.approx(alone["summary"])
    assert [x["id"] for x in joint["strategy"]["transitions"]] == [x["id"] for x in alone["strategy"]["transitions"]]


def test_two_batteries_run_together_under_one_state():
    from simtool.performance import batch
    from test_strategy import _case_project
    p, c = _case_project()
    nodes = p["architecture"]["nodes"]
    b1 = next(n for n in nodes if n["type"] == "traction_battery")
    b2 = copy.deepcopy(b1)
    b2["id"], b2["name"] = "bat2", "Traction battery 2"
    b1["params"]["share_pct"] = b2["params"]["share_pct"] = 50
    b2["params"]["soc0_pct"] = 40                                     # the second one starts lower
    nodes.append(b2)
    r = batch.run_case(p, c)
    a, b = r["batteries"]
    assert a["strategy"] is b["strategy"]                             # one state machine for the vehicle
    assert np.array_equal(a["strategy"]["state"], b["strategy"]["state"])
    # the same command for both: their powers are equal (equal shares, same model)
    assert np.allclose(a["P_demand"], b["P_demand"])
    # «soc» is the lowest SOC: the transitions log the SOC of the lower battery
    tr = a["strategy"]["transitions"]
    assert tr and all(x["soc_pct"] <= 70 for x in tr)


def test_case_with_line_voltage_by_section_and_a_wrong_text():
    from simtool.performance import batch
    from test_strategy import _case_project
    p, c = _case_project(gap=False)
    c["line_voltage_km"] = "1-2: oops"
    with pytest.raises(ValueError, match="Line voltage by section"):
        batch.run_case(p, c)


# ------------------------------------------------------------------------------------------------- templates, check, try it
@pytest.mark.parametrize("kind", list(TEMPLATES))
def test_every_template_is_valid_and_has_no_errors(kind):
    s = make(kind)
    assert check(s) and review(s)["errors"] == []
    t = parse(dump(s))
    assert t["states"] == s["states"] and t["conditions"] == s["conditions"]


def test_template_values_become_parameters_and_catalogue_puts_fitting_first():
    s = make("catenary_battery", {"soc_high": 90, "hyst": 10, "p_line_max": 500})
    assert s["parameters"]["soc_high"]["value"] == 90 and s["parameters"]["soc_again"]["value"] == 80
    assert s["parameters"]["p_line_max"]["value"] == 500
    cat = catalogue({"line": True, "battery": True, "diesel": False})
    assert cat[0]["fits"] and not cat[-2]["fits"] and cat[-1]["id"] == "empty"
    with pytest.raises(ValueError):
        make("rocket")


def test_review_finds_switching_back_and_forth_unused_and_no_exit():
    s = copy.deepcopy(_two_states())
    s["conditions"]["C2"]["items"][0]["value"] = 80                 # «< 80» back, «≥ 80» forth: no gap
    s["conditions"]["C9"] = {"name": "Unused", "items": [{"signal": "v_kmh", "op": ">", "value": 1}]}
    s["states"]["DEAD"] = {"sysfd": "§9"}
    s["transitions"].append({"id": "T03", "from": "IDLE", "to": "DEAD", "when": "C9 and C2", "sysfd": "§"})
    s["conditions"]["C9"]["name"] = "Moving"
    r = review(s, {"b1": "Traction battery 1"})
    txt = [w["text"] for w in r["warnings"]]
    assert any("switch back and forth" in w for w in txt)
    fix = next(w["fix"] for w in r["warnings"] if "back and forth" in w["text"])
    assert fix["kind"] == "hysteresis" and fix["condition"] == "C2"
    assert any("«DEAD» has no exit" in w for w in txt)
    assert r["errors"] == [] and r["sentences"]["C1"] == "SOC of Traction battery 1 at least soc_hi (80 %)"
    r2 = review(s, {"other": "x"})
    assert any("«b1» is not in the architecture" in e for e in r2["errors"])
    s["conditions"]["C5"] = {"name": "Not used", "items": [{"signal": "v_kmh", "op": ">", "value": 1}]}
    assert any(w.get("fix", {}).get("kind") == "delete_condition" for w in review(s)["warnings"])


def test_try_it_says_which_transition_holds():
    s = make("catenary_battery")
    r = try_step(s, "Line only", {"soc": 60, "p_demand": 100}, ["b1"])
    assert r["transition"] == "T02" and r["to"] == "Line + charging" and r["conditions"]["C2"]
    r = try_step(s, "Line only", {"soc": {"b1": 90, "b2": 20}, "line_available": False}, ["b1", "b2"])
    assert r["transition"] == "T05" and r["to"] == "Battery only" and r["soc_lowest"] == 20
    assert try_step(s, "Line only", {"soc": 78}, ["b1"])["transition"] is None


def test_requirements_read_the_conditions_as_sentences():
    s = make("catenary_battery")
    txt = " ".join(r["text"] for r in rows(s))
    assert "«Battery full» (Lowest SOC of the batteries at least soc_high (80 %))" in txt
    assert sentence(s["conditions"]["C6"], s) == "Catenary available: no, held for 1 s"


def test_api_review_templates_template_and_try():
    from simtool.app import api
    t = api.strategy_templates({"line": True, "battery": True})["templates"]
    assert {x["id"] for x in t} == set(TEMPLATES)
    s = api.strategy_template("battery_only", {"p_charge": 300})["strategy"]
    assert s["parameters"]["p_charge"]["value"] == 300
    r = api.strategy_review(s, {"bat1": "B"})
    assert r["errors"] == [] and r["requirements"]
    bad = copy.deepcopy(s)
    bad["states"]["Degraded"]["sysfd"] = ""
    assert any("SysFD" in e for e in api.strategy_review(bad)["errors"])
    assert "error" in api.strategy_try(bad, "Degraded", {}, [])
    assert api.strategy_try(s, "Battery traction", {"line_available": True}, ["bat1"])["to"] == "Charging under catenary"
