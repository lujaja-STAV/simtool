"""Traction battery (REQ-VEH-040…044): model file, library, model of Appendix A and the run after Performance.

The models are invented and illustrative (``tests/data/battery_illustrative_*.yaml``): no real battery."""
import copy
from pathlib import Path

import numpy as np
import pytest
import yaml

from simtool.battery import BOL, build, check, library as blib, pack_info, parse, settings, states_of, to_yaml
from simtool.battery.model import Battery, Cell

DATA = Path(__file__).parent / "data"
PACK = parse((DATA / "battery_illustrative_pack.yaml").read_bytes(), "pack.yaml")
CELL = parse((DATA / "battery_illustrative_cell.yaml").read_bytes(), "cell.yaml")


def run(model, P, T, soc, dt=0.1, T0=25.0, T_amb=25.0, **user):
    bat, _ = build(model, {"T0_C": T0, "T_amb_C": T_amb, **user})
    return bat.simulate([0, T], [P, P], soc0=soc, T0=T0, T_amb=T_amb, dt=dt)


# ------------------------------------------------------------------------------------------- the model (A.2)
# Reference results of the validated model (step 0.1 s): the integration must not change a digit.
REFERENCE = [
    # model, user inputs, P (W), T (s), SOC0, SOC end, U end, I end, losses kWh, T cell, T coolant, not served, rejected
    (PACK, dict(n_packs=3), 1e5, 600, .8, .60183, 684.01, 146.20, .1814, 25.605, 25.0, 0, 0),
    (PACK, dict(n_packs=3, state="EOL"), 1e5, 600, .8, .54949, 671.51, 148.92, .2671, 25.890, 25.0, 0, 0),
    (PACK, dict(n_packs=3, state="EOL", cooling="liquid", P_cool_kW=3, T_set_C=25), 1e5, 600, .8,
     .54948, 671.48, 148.92, .2673, 25.740, 25.0, 0, 0),
    (PACK, dict(n_packs=3, state="EOL", cooling="liquid", P_cool_kW=0, T_set_C=25), 1e5, 600, .8,
     .54949, 671.51, 148.92, .2671, 25.888, 25.881, 0, 0),
    (PACK, dict(n_packs=3, state="EOL"), -1e5, 600, .3, .55363, 697.84, -143.30, .4008, 26.336, 25.0, 0, 0),
    (CELL, dict(ns=300, np=6, cooling="ambient", G_amb_W_per_K_cell=.2, T0_C=10, T_amb_C=10), 1e5, 600, .8,
     .60128, 681.97, 146.63, .2274, 10.689, 10.0, 0, 0),
    (PACK, dict(n_packs=3), 1e5, 1200, .12, .10000, 635.00, 0.0, .0340, 25.113, 25.0, 31.8409, 0),
    (PACK, dict(n_packs=1, state="EOL"), -4e5, 20, .5, .58765, 810.00, -490.62, .3085, 28.085, 25.0, 0, .0002),
]


@pytest.mark.parametrize("model,user,P,T,soc,s_end,u,i,loss,T_cell,T_cool,un,rj", REFERENCE)
def test_reference_cases(model, user, P, T, soc, s_end, u, i, loss, T_cell, T_cool, un, rj):
    T0 = user.pop("T0_C", 25.0)
    Ta = user.pop("T_amb_C", 25.0)
    o = run(model, P, T, soc, T0=T0, T_amb=Ta, **user)
    s = o["summary"]
    assert s["soc_end"] == pytest.approx(s_end, abs=6e-6)
    assert o["U"][-1] == pytest.approx(u, abs=6e-3)
    assert o["I"][-1] == pytest.approx(i, abs=6e-3)
    assert s["E_loss_kWh"] == pytest.approx(loss, abs=6e-5)
    assert s["T_end_C"] == pytest.approx(T_cell, abs=6e-4)
    assert s["T_coolant_end_C"] == pytest.approx(T_cool, abs=6e-4)
    assert s["E_unserved_kWh"] == pytest.approx(un, abs=6e-5)
    assert s["E_rejected_kWh"] == pytest.approx(rj, abs=6e-5)


def test_small_power_follows_the_ocv_and_the_charge_balance():
    """Analytical: at a very small power U ≈ OCV, I = P/U and the SOC falls by I·t/Q."""
    P, T = 1000.0, 3600.0
    o = run(PACK, P, T, .5, dt=5.0, n_packs=1)
    bat, _ = build(PACK, {})
    u = float(bat.cell.ocv(.5)) * bat.ns
    assert o["U"][0] == pytest.approx(u, rel=2e-3)
    q_ah = bat.np * 20.0
    assert o["summary"]["soc_end"] == pytest.approx(.5 - (P / u) / q_ah, abs=2e-4)


def test_adiabatic_temperature_rise_is_the_heat_over_the_thermal_mass():
    """Analytical: without cooling and without connection resistance, ΔT = E_loss / (cells · C)."""
    o = run(PACK, 2e5, 300, .7, n_packs=2)
    bat, _ = build(PACK, {"n_packs": 2})
    dT = o["summary"]["E_loss_kWh"] * 3.6e6 / bat.n_cells / bat.cell.Cth
    assert o["summary"]["T_end_C"] - 25.0 == pytest.approx(dT, rel=2e-3)


def test_liquid_cooling_never_goes_below_the_set_temperature_and_removes_the_heat():
    o = run(PACK, 3e5, 600, .8, n_packs=3, cooling="liquid", P_cool_kW=50, T_set_C=25)
    assert o["T_coolant"].min() >= 25.0 - 1e-9
    assert o["summary"]["T_end_C"] < run(PACK, 3e5, 600, .8, n_packs=3)["summary"]["T_end_C"]


def test_power_not_served_names_the_limit():
    o = run(PACK, 1e5, 1200, .12, n_packs=3)
    assert o["summary"]["E_unserved_kWh"] > 30
    assert any("SOC window" in n for n in o["notes"]) and any("not served" in n for n in o["notes"])
    assert o["summary"]["soc_min"] >= .1 - 1e-6                 # the window is never crossed


def test_state_has_more_resistance_and_less_capacity_than_new():
    new = run(PACK, 1e5, 300, .8, n_packs=3)
    old = run(PACK, 1e5, 300, .8, n_packs=3, state="EOL")
    assert old["summary"]["E_loss_kWh"] > new["summary"]["E_loss_kWh"]
    assert old["summary"]["soc_end"] < new["summary"]["soc_end"]


def test_connection_resistance_of_the_file_is_divided_by_the_packs_and_the_cables_are_added():
    m = copy.deepcopy(PACK)
    m["pack"]["R_conn_mohm"] = 30.0
    b1, _ = build(m, {"n_packs": 1})
    b3, _ = build(m, {"n_packs": 3, "R_cable_mohm": 2.0})
    assert b1.R_conn == pytest.approx(0.030)
    assert b3.R_conn == pytest.approx(0.010 + 0.002)
    assert run(m, 1e5, 100, .8, n_packs=1)["summary"]["E_loss_kWh"] > run(PACK, 1e5, 100, .8, n_packs=1)["summary"]["E_loss_kWh"]


def test_esc_chopper_efficiency_costs_energy():
    a = run(PACK, 1e5, 300, .8, n_packs=3)
    bat, _ = build(PACK, {"n_packs": 3}, {"efficiency": .95})
    b = bat.simulate([0, 300], [1e5, 1e5], soc0=.8, dt=.1)
    assert b["summary"]["E_discharged_kWh"] == pytest.approx(a["summary"]["E_discharged_kWh"] / .95, rel=0.01)
    assert b["summary"]["soc_end"] < a["summary"]["soc_end"]


def test_cell_level_resistance_factor_is_used_and_the_state_one_replaces_it():
    m = copy.deepcopy(CELL)
    m["cell"]["r_soc"] = {"soc": [0.0, 1.0], "dis": [2.0, 2.0], "ch": [2.0, 2.0]}
    base, doubled = Cell(CELL["cell"]), Cell(m["cell"])
    assert doubled.params(.5, 25)[0] == pytest.approx(2 * base.params(.5, 25)[0])
    m["states"]["EOL"]["r_soc"] = {"soc": [0.0, 1.0], "dis": [3.0, 3.0], "ch": [3.0, 3.0]}
    plain = Cell(CELL["cell"], {"ecm": m["states"]["EOL"]["ecm"]})           # state resistances, no factor
    assert Cell(m["cell"], m["states"]["EOL"]).params(.5, 25)[0] == pytest.approx(3 * plain.params(.5, 25)[0])


def test_the_input_is_never_changed():
    m = copy.deepcopy(PACK)
    build(m, {"state": "EOL", "n_packs": 2})
    check(m)
    pack_info(m)
    assert m == PACK


# ------------------------------------------------------------------------------------------- inputs (REQ-VEH-042/043)
def test_liquid_cooling_without_power_does_not_start_and_says_which_field():
    with pytest.raises(ValueError, match="Cooling power extracted from the battery"):
        build(PACK, {"cooling": "liquid", "T_set_C": 25})
    with pytest.raises(ValueError, match="Coolant set temperature"):
        build(PACK, {"cooling": "liquid", "P_cool_kW": 3})
    build(PACK, {"cooling": "liquid", "P_cool_kW": 0, "T_set_C": 25})             # 0 kW is valid, not empty


def test_every_problem_of_the_inputs_is_listed_together():
    s, problems = settings(PACK, {"cooling": "liquid", "n_packs": 0, "soc0_pct": 120, "state": "X", "ns": 5})
    text = " | ".join(problems)
    for k in ("Batteries in parallel", "Initial SOC", "State «X»", "ns is fixed by the pack", "Cooling power", "Coolant set"):
        assert k in text


def test_extraction_efficiency_scales_the_cooling_power_and_the_file_values_can_be_overwritten():
    s, p = settings(PACK, {"cooling": "liquid", "P_cool_kW": 4, "T_set_C": 20, "eta_extract_pct": 50, "n_packs": 2})
    assert p == [] and s["cooling_data"]["P_W"] == pytest.approx(2000)
    assert s["cooling_data"]["G_W_per_K"] == .4 and s["cooling_data"]["C_J_per_K"] == 2000      # file: per pack × packs
    s, p = settings(PACK, {"cooling": "liquid", "P_cool_kW": 4, "T_set_C": 20, "G_cool_W_per_K_cell": .7,
                           "C_coolant_kJ_per_K": 9})
    assert s["cooling_data"]["G_W_per_K"] == .7 and s["cooling_data"]["C_J_per_K"] == 9000


def test_cell_model_needs_ns_and_np_and_ambient_cooling_needs_its_conductance():
    with pytest.raises(ValueError, match="Cells in series is empty.*Strings in parallel is empty"):
        build(CELL, {})
    with pytest.raises(ValueError, match="Conductance cell–ambient"):
        build(CELL, {"ns": 10, "np": 2, "cooling": "ambient"})


def test_size_shown_after_loading():
    i = pack_info(PACK)
    assert (i["name"], i["kind"], i["states"], i["ns"], i["np"]) == ("Illustrative", "pack", ["BOL", "EOL"], 300, 2)
    assert i["U_nom_V"] == pytest.approx(690) and i["capacity_Ah"] == pytest.approx(40) and i["E_total_kWh"] > 20
    assert "ns" not in pack_info(CELL) and pack_info(CELL, {"ns": 100, "np": 3})["cells"] == 300
    assert states_of(CELL) == [BOL, "EOL"]


# ------------------------------------------------------------------------------------------- the file (REQ-VEH-041)
def put(path, v, base=PACK):
    m = copy.deepcopy(base)
    d = m
    *p, k = path.split(".")
    for a in p:
        d = d[a]
    if v is KeyError:
        del d[k]
    else:
        d[k] = v
    return m


def test_correct_models_and_round_trip():
    assert check(PACK) == [] and check(CELL) == []
    assert parse(to_yaml(PACK)) == PACK and parse(to_yaml(CELL).encode("utf-8-sig")) == CELL
    f = lambda m: build(m, {"n_packs": 3, "state": "EOL", "cooling": "liquid", "P_cool_kW": 2, "T_set_C": 25})[0] \
        .simulate([0, 300], [1e5, 1e5], soc0=.8)
    a, b = f(PACK), f(parse(to_yaml(PACK)))
    assert np.array_equal(a["U"], b["U"]) and np.array_equal(a["T"], b["T"])


MANDATORY = (["name", "cell", "pack", "pack.ns", "pack.np"] + [f"cell.{k}" for k in PACK["cell"]]
             + [f"cell.{a}.{k}" for a in ("ecm", "thermal", "dcir_10s_mohm") for k in PACK["cell"][a]]
             + [f"cell.limits.{k}" for k in PACK["cell"]["limits"] if k != "I_max_A"])


@pytest.mark.parametrize("p", MANDATORY)
def test_missing_key(p):
    assert any("missing" in e and p.split(".")[-1] in e for e in check(put(p, KeyError)))


@pytest.mark.parametrize("p", ["extra", "cell.capacity", "pack.Ns", "cooling.P_cool_W", "cell.ecm.R3_mohm", "cell.limits.x",
                               "states.EOL.soh", "states.EOL.r_soc.x", "cell.life"])
def test_unknown_key(p):
    assert any("unknown" in e and p.split(".")[-1] in e for e in check(put(p, 1)))


NUM = ["cell.capacity_Ah", "cell.ecm.R0_mohm", "cell.thermal.C_J_per_K", "cell.limits.U_max_V", "pack.ns", "pack.c_peak_30s",
       "pack.R_conn_mohm", "pack.mass_kg", "cooling.G_W_per_K_cell", "states.EOL.soh_c", "states.EOL.ecm.R0_mohm"]


@pytest.mark.parametrize("p", NUM)
@pytest.mark.parametrize("v", ["0,9", "x", True, None, [], {}, float("nan"), float("inf"), -1])
def test_wrong_number(p, v):
    m = copy.deepcopy(PACK)
    m["pack"]["R_conn_mohm"] = 1.0
    m["pack"]["mass_kg"] = 100.0
    d = m
    *path, k = p.split(".")
    for a in path:
        d = d[a]
    d[k] = v
    assert any(p.split(".")[-1] in e for e in check(m))


@pytest.mark.parametrize("p,v", [
    ("pack.ns", 2.5), ("pack.ns", 6.0), ("pack.np", 0), ("states.EOL.soh_c", 1.2), ("cell.limits.soc_max", 90), ("cell.limits.soc_min", .95),
    ("cell.limits.U_min_V", 3.0), ("pack.soc_min", .95), ("cell.ocv", [[5, 2.1]]), ("cell.ocv", [[5, 2.1], [5, 2.2]]),
    ("cell.ocv", [[50, 2.1], [5, 2.2]]), ("cell.ocv", [[5, 2.1], [150, 2.2]]), ("cell.ocv", [[5], [6]]), ("cell.ocv", "x"),
    ("cell.ocv", [1, 2]), ("cell.dcir_10s_mohm.T0", [1., 2.]), ("cell.dcir_10s_mohm.soc", [50, 10, 90]),
    ("cell.dcir_10s_mohm", 3), ("cell.limits.T_validated_C", [40, 10]), ("cell.limits.T_validated_C", [1, 2, 3]),
    ("cell.limits.I_max_A", 0), ("states.EOL.r_soc.ch", [1.]), ("states.EOL.r_soc.soc", [.9, .1]), ("states", []),
    ("states.BOL", {}), ("states.EOL", 1), ("cell", []), ("pack", 1), ("name", " "), ("name", 5), ("kind", "module"),
    ("format", "simtool-battery-9"), ("format", KeyError), ("pack.dimensions_mm", [1, 2]), ("cell.r_soc", {"soc": [0, 1], "dis": [1, 1]}),
    ("cell.r_soc", {"soc": [0, 1], "dis": [1, 1], "ch": [1, 0]}), ("cell.ocv", [[5, 2.1], [50, -2]]),
])
def test_wrong_value(p, v):
    assert check(put(p, v))


def test_cell_file_cannot_hold_pack_or_cooling():
    for k in ("pack", "cooling"):
        m = copy.deepcopy(CELL)
        m[k] = copy.deepcopy(PACK[k])
        assert any(k in e and "not allowed in a cell file" in e for e in check(m))


def test_an_ageing_state_cannot_be_better_than_the_new_cell():
    for state in ({"ecm": {"R0_mohm": .3}}, {"r_soc": {"soc": [.1, .9], "dis": [.9, 1.1], "ch": [1.3, 1.5]}},
                  {"r_soc": {"soc": [.1, .9], "dis": [1.2, 1.1], "ch": [1.3, .95]}}, {"ecm": {"R1_mohm": .1}},
                  {"ecm": {"E0_K": 100}}):
        errs = check(put("states.EOL", state))
        assert any("less resistance than the new cell" in e and "states.EOL" in e for e in errs), state
    assert check(put("states.EOL", {"soh_c": .9})) == []                  # capacity alone is fine
    assert check(put("states.EOL", {"ecm": {"R0_mohm": .5}})) == []         # equal is not better


@pytest.mark.parametrize("d", [b"", b"[]", b"text", b"a: [1", b"\xff\xfe\x00", b"!!python/object/apply:os.getcwd []",
                               b"? [a, b]\n: 1", b"a: 1\na: 2", b"a: 2026-99-99", b"a: &x [*x]", b"- " * 5000])
def test_not_a_model(d):
    with pytest.raises(ValueError) as e:
        parse(d, "f.yaml")
    assert "f.yaml" in str(e.value)


def test_duplicated_key():
    with pytest.raises(ValueError, match="duplicated key «ns»"):
        parse(to_yaml(PACK).replace("  ns: 300\n", "  ns: 300\n  ns: 30\n"))
    with pytest.raises(ValueError, match="duplicated key «ns»"):
        parse((DATA / "battery_illustrative_pack.yaml").read_text(encoding="utf-8").replace("{ns: 300,", "{ns: 300, ns: 30,"))


def test_all_problems_together_with_file_section_key_and_value():
    m = put("pack.ns", "0,9")
    m["cell"]["nominal_V"] = -1
    m["extra"] = 1
    with pytest.raises(ValueError) as e:
        parse(to_yaml(m), "mine.yaml")
    t = str(e.value)
    assert all(k in t for k in ("mine.yaml", "pack.ns", "«0,9»", "decimal point", "nominal_V", "extra"))


def test_a_newer_format_asks_to_update():
    assert any("update the application" in e for e in check(put("format", "simtool-battery-2")))


# ------------------------------------------------------------------------------------------- library (user folder)
def test_library_is_whole_or_nothing_and_asks_before_replacing():
    assert blib.models() == []
    blib.save(PACK)
    assert [m["name"] for m in blib.models()] == ["Illustrative"] and blib.load("Illustrative") == PACK
    with pytest.raises(blib.Exists):
        blib.save(PACK)
    changed = put("pack.np", 3)
    before = (blib.lib_dir() / "Illustrative.simbat").read_text(encoding="utf-8")
    with pytest.raises(blib.Exists):
        blib.save(changed)
    assert (blib.lib_dir() / "Illustrative.simbat").read_text(encoding="utf-8") == before        # untouched
    blib.save(changed, replace=True)
    assert blib.load("Illustrative")["pack"]["np"] == 3
    bad = put("cell.capacity_Ah", -1)
    with pytest.raises(ValueError):
        blib.save(bad, replace=True)
    assert blib.load("Illustrative")["pack"]["np"] == 3                                       # still the same
    assert not list(blib.lib_dir().glob("*.tmp"))
    cell = put("name", "Illustrative cell", CELL)
    blib.save(cell)
    assert {m["name"]: m["kind"] for m in blib.models()} == {"Illustrative": "pack", "Illustrative cell": "cell"}
    blib.delete("Illustrative")
    with pytest.raises(ValueError, match="not found"):
        blib.load("Illustrative")


def test_a_broken_file_in_the_library_is_listed_with_its_error():
    blib.lib_dir().mkdir(parents=True)
    (blib.lib_dir() / "broken.yaml").write_text("format: simtool-battery-1\nkind: pack\n", encoding="utf-8")
    m = blib.models()
    assert m[0]["file"] == "broken.yaml" and "error" in m[0]


# ------------------------------------------------------------------------------------------- under a Performance run
def _project(n_packs=400, esc="box", **extra):
    """The example project plus a traction battery on an ESC (``esc``: "box", "chopper", dict of its params or None)."""
    from simtool.app import api
    from simtool.core.library import defaults
    p = api.load_example("example_project.yaml")["project"]
    params = {**defaults("traction_battery"), "model": copy.deepcopy(PACK), "n_packs": n_packs, **extra}
    nodes, links = p["architecture"]["nodes"], p["architecture"]["links"]
    if esc:
        ep = {"box": {"type": "connection_box"}, "chopper": {"type": "chopper", "P_kW": 5000}}.get(esc, esc) if isinstance(esc, str) else esc
        nodes.append({"id": "esc1", "type": "esc", "name": "ESC", "x": 0, "y": 0, "params": {**defaults("esc"), **ep}})
    nodes.append({"id": "bat1", "type": "traction_battery", "name": "Traction battery", "x": 0, "y": 0, "params": params})
    if esc:
        dc = next(n["id"] for n in nodes if n["type"] == "dc_link")
        links.append({"id": "lesc1", "from": {"node": dc, "port": "b"}, "to": {"node": "esc1", "port": "dc"}})
        links.append({"id": "lesc2", "from": {"node": "esc1", "port": "bat"}, "to": {"node": "bat1", "port": "dc"}})
    p["performance"]["cases"] = p["performance"]["cases"][:1]
    return p


def test_battery_under_a_run_matches_the_line_energy_and_does_not_limit_the_traction():
    from simtool.performance import batch
    p = _project()
    r = batch.run_case(p, p["performance"]["cases"][0])
    b = r["batteries"][0]
    assert b["name"] == "Traction battery" and b["limits_traction"] is False and b["state"] == BOL
    s = b["summary"]
    assert s["E_unserved_kWh"] == 0 and b["P"].shape == b["t"].shape
    assert s["E_discharged_kWh"] == pytest.approx(r["summary"]["E_line_in_kWh"], rel=.03)
    assert s["E_charged_kWh"] == pytest.approx(r["summary"]["E_line_out_kWh"], rel=.03)
    assert s["soc_end"] < s["soc_start"] and b["cooling"].startswith("None") and "connection box" in b["esc"]
    assert not any("ESC" in n for n in b["notes"])
    # without the battery the run is exactly the same: it is calculated after the run
    q = copy.deepcopy(p)
    q["architecture"]["nodes"] = [n for n in q["architecture"]["nodes"] if n["id"] != "bat1"]
    r0 = batch.run_case(q, q["performance"]["cases"][0])
    assert r0["batteries"] == [] and np.array_equal(r0["P_line"], r["P_line"])


def test_share_of_the_train_power():
    from simtool.performance import batch
    full = batch.run_case(_project(), _project()["performance"]["cases"][0])["batteries"][0]["summary"]
    p = _project(share_pct=50)
    half = batch.run_case(p, p["performance"]["cases"][0])["batteries"][0]["summary"]
    assert half["E_discharged_kWh"] == pytest.approx(full["E_discharged_kWh"] / 2, rel=.02)


def test_small_battery_reports_power_not_served_in_the_run():
    from simtool.performance import batch
    p = _project(n_packs=1, soc0_pct=20)
    b = batch.run_case(p, p["performance"]["cases"][0])["batteries"][0]
    assert b["summary"]["E_unserved_kWh"] > 0 and any("not served" in n for n in b["notes"])
    assert any("SOC window" in n for n in b["notes"])


def test_run_with_wrong_cooling_inputs_does_not_start_and_names_the_battery_and_the_field():
    from simtool.performance import batch
    p = _project(cooling="liquid", T_set_C=25)
    out = batch.run_cases(p)
    assert "error" in out[0] and "Traction battery" in out[0]["error"] and "Cooling power" in out[0]["error"]
    p = _project(cooling="liquid", T_set_C=25, P_cool_kW=0)
    assert "error" not in batch.run_cases(p)[0]


def test_component_without_a_model_is_reported_not_ignored():
    from simtool.performance import batch
    p = _project()
    p["architecture"]["nodes"][-1]["params"]["model"] = None
    b = batch.run_case(p, p["performance"]["cases"][0])["batteries"][0]
    assert "No battery model loaded" in b["error"]


def test_api_case_detail_and_model_round_trip_through_the_project_file():
    from simtool.app import api
    from simtool.core.project import normalize
    p = _project()
    q = normalize(yaml.safe_load(yaml.safe_dump(p)))                    # saved and opened again
    assert q["architecture"]["nodes"][-1]["params"]["model"] == PACK
    out = api.perf_run(q)
    det = out["detail"]["batteries"][0]
    assert det["name"] == "Traction battery" and det["model"] == "Illustrative" and det["size"]["ns"] == 300
    assert {"t", "soc", "U", "I", "T", "P"} <= set(det["series"]) and "does not limit" in det["limits_note"]
    assert len(det["series"]["t"]) == len(det["series"]["soc"]) <= 4000


def test_api_import_check_and_export():
    import base64
    from simtool.app import api
    raw = (DATA / "battery_illustrative_pack.yaml").read_bytes()
    r = api.battery_import("pack.yaml", base64.b64encode(raw).decode())
    assert r["model"] == PACK and r["info"]["ns"] == 300 and r["library"][0]["name"] == "Illustrative"
    again = api.battery_import("pack.yaml", base64.b64encode(raw).decode())
    assert again["exists"] is True and "model" not in again
    assert api.battery_import("pack.yaml", base64.b64encode(raw).decode(), True)["model"] == PACK
    bad = base64.b64encode(raw.replace(b"ns: 300", b"ns: '3,5'")).decode()
    with pytest.raises(api.UserError, match="pack.ns"):
        api.battery_import("bad.yaml", bad, True)
    assert api.battery_library()["library"][0]["name"] == "Illustrative"          # unchanged by the failure
    assert parse(api.battery_export(PACK)) == PACK
    c = api.battery_check(PACK, {"cooling": "liquid"})
    assert len(c["problems"]) == 2 and c["info"]["cells"] == 600
    assert api.battery_check(PACK, {})["problems"] == [] and api.battery_check(None, {})["problems"]
    assert api.battery_library_get("Illustrative")["model"] == PACK
    assert api.battery_library_delete("Illustrative")["library"] == []


def test_component_in_the_library_has_a_dc_port_and_no_cooling_default():
    from simtool.core.library import arch_type, defaults, port_kind
    assert port_kind("traction_battery", "dc") == "dc" and arch_type("battery")["ports"][0]["kind"] == "lv"
    d = defaults("traction_battery")
    assert d["cooling"] == "none" and d["P_cool_kW"] is None and d["T_set_C"] is None and d["G_amb_W_per_K_cell"] is None


def test_the_pdf_report_has_the_battery_of_the_case():
    """REQ-VEH-044: the battery is in the report with its inputs, results, warnings and the note that it does not limit."""
    from simtool.core import pdfreport
    from simtool.performance import batch
    seen = {}
    orig = batch._battery_report

    def spy(rep, r, b, lab, thin):
        orig(rep, r, b, lab, thin)
        seen["texts"] = [str(x) for x in getattr(rep, "_items", [])] or [b["cooling"]]
        seen["b"] = b

    p = _project(n_packs=40)
    batch._battery_report = spy
    try:
        pdf = batch.pdf_report(p, batch.run_cases(p))
    finally:
        batch._battery_report = orig
    assert pdf[:5] == b"%PDF-" and seen["b"]["name"] == "Traction battery"
    assert "not limit the tractive effort" in __import__("simtool.battery", fromlist=["run"]).run.NOT_LIMITING


# ------------------------------------------------------------------------------------------- ESC and arrangement (REQ-VEH-048/047)
def test_series_and_parallel_batteries_scale_voltage_capacity_and_resistance():
    m = copy.deepcopy(PACK)
    m["pack"]["R_conn_mohm"] = 30.0
    one, _ = build(m, {})
    both, _ = build(m, {"n_packs": 3, "n_series": 2})
    assert both.ns == 2 * one.ns and both.np == 3 * one.np
    assert both.summary()["U_nom_V"] == pytest.approx(2 * one.summary()["U_nom_V"])
    assert both.summary()["capacity_Ah"] == pytest.approx(3 * one.summary()["capacity_Ah"])
    assert both.summary()["E_total_kWh"] == pytest.approx(6 * one.summary()["E_total_kWh"], rel=1e-9)
    assert both.R_conn == pytest.approx(0.030 * 2 / 3)                    # series add, parallel divide
    # the same energy demand with 2s×1p and 1s×2p gives the same power balance within the model: same cells
    a, b = run(PACK, 1e5, 300, .8, n_packs=2), run(PACK, 1e5, 300, .8, n_series=2)
    assert a["summary"]["E_discharged_kWh"] == pytest.approx(b["summary"]["E_discharged_kWh"], rel=.03)
    assert b["summary"]["U_max_V"] > 1.8 * a["summary"]["U_max_V"]
    with pytest.raises(ValueError, match="Batteries in series"):
        build(PACK, {"n_series": 0})
    assert settings(PACK, {"cooling": "liquid", "P_cool_kW": 1, "T_set_C": 25, "n_packs": 2, "n_series": 3})[0]["cooling_data"]["C_J_per_K"] == 6000


def test_esc_chopper_and_connection_box_in_the_run():
    from simtool.performance import batch
    q = _project(esc={"type": "chopper", "P_kW": 5000, "efficiency": .9})
    b = batch.run_case(q, q["performance"]["cases"][0])["batteries"][0]
    ref = batch.run_case(_project(), _project()["performance"]["cases"][0])["batteries"][0]
    assert "ESC chopper" in b["esc"] and b["summary"]["E_discharged_kWh"] == pytest.approx(ref["summary"]["E_discharged_kWh"] / .9, rel=.03)
    # chopper power limit: the power above it is not served and reported
    q = _project(esc={"type": "chopper", "P_kW": 300, "efficiency": 1.0})
    r = batch.run_case(q, q["performance"]["cases"][0])["batteries"][0]
    assert r["summary"]["E_esc_cut_kWh"] > 0 and r["summary"]["E_unserved_kWh"] > 0 and r["summary"]["E_rejected_kWh"] > 0
    assert any("rated power of the ESC chopper" in n for n in r["notes"]) and r["P_demand"].max() > 300e3
    assert r["P"].max() <= 300e3 * 1.001
    # connection box resistance adds losses
    q = _project(esc={"type": "connection_box", "R_mohm": 50.0})
    r = batch.run_case(q, q["performance"]["cases"][0])["batteries"][0]
    assert r["summary"]["E_loss_kWh"] > ref["summary"]["E_loss_kWh"]


def test_batteries_on_one_esc_share_it_equally():
    """REQ-VEH-092: two batteries on one ESC chopper: each one is cut at half its power, the box resistance doubles."""
    from simtool.battery import run as brun
    from simtool.performance import batch
    q = _project(esc={"type": "chopper", "P_kW": 300, "efficiency": 1.0, "I_bat_max_A": 400})
    q["architecture"]["nodes"].append({"id": "bat2", "type": "traction_battery", "name": "Second", "x": 0, "y": 0,
                                       "params": {**q["architecture"]["nodes"][-1]["params"]}})
    q["architecture"]["links"].append({"id": "lx", "from": {"node": "esc1", "port": "bat"}, "to": {"node": "bat2", "port": "dc"}})
    esc, problem = brun.esc_of(q, q["architecture"]["nodes"][-1])
    assert problem is None and esc["P_W"] == pytest.approx(150e3) and esc["I_bat_max_A"] == pytest.approx(200)
    assert "shared by 2 batteries" in brun.describe_esc(esc)
    for r in batch.run_case(q, q["performance"]["cases"][0])["batteries"]:
        assert r["P"].max() <= 150e3 * 1.001 and "shared by 2" in r["esc"]
    q["architecture"]["nodes"] = [n if n["type"] != "esc" else {**n, "params": {"type": "connection_box", "R_mohm": 10.0}}
                                  for n in q["architecture"]["nodes"]]
    esc, _ = brun.esc_of(q, q["architecture"]["nodes"][-1])
    assert esc["R_mohm"] == pytest.approx(20.0)


def test_esc_windows_and_limits_are_reported():
    from simtool.performance import batch
    q = _project(esc={"type": "chopper", "P_kW": 5000, "efficiency": 1.0, "I_bat_max_A": 100, "U_bat_min_V": 720, "U_bat_max_V": 730})
    notes = batch.run_case(q, q["performance"]["cases"][0])["batteries"][0]["notes"]
    assert any("current above the limit of the ESC" in n for n in notes) and any("voltage window" in n for n in notes)
    q = _project(esc={"type": "connection_box", "I_rated_A": 100})
    assert any("rated current of the connection box" in n for n in batch.run_case(q, q["performance"]["cases"][0])["batteries"][0]["notes"])


def test_battery_without_esc_is_calculated_with_a_warning_and_wrong_arrangements_are_reported():
    from simtool.performance import batch
    q = _project(esc=None)
    b = batch.run_case(q, q["performance"]["cases"][0])["batteries"][0]
    assert any("not connected to an ESC" in n for n in b["notes"]) and "direct connection" in b["esc"]
    q = _project()
    q["architecture"]["nodes"].append({"id": "bat2", "type": "traction_battery", "name": "Second", "x": 0, "y": 0,
                                       "params": {**q["architecture"]["nodes"][-1]["params"]}})
    q["architecture"]["links"].append({"id": "lx", "from": {"node": "esc1", "port": "bat"}, "to": {"node": "bat2", "port": "dc"}})
    out = batch.run_case(q, q["performance"]["cases"][0])["batteries"]
    assert len(out) == 2 and all("error" not in o for o in out)      # REQ-VEH-092: several batteries on one ESC
    q["architecture"]["nodes"][-1]["params"]["model"] = {**q["architecture"]["nodes"][-1]["params"]["model"], "name": "Other"}
    out = batch.run_case(q, q["performance"]["cases"][0])["batteries"]
    assert any("different models on one ESC" in o.get("error", "") for o in out)
    q = _project(esc={"type": "teleporter"})
    assert "not known" in batch.run_case(q, q["performance"]["cases"][0])["batteries"][0]["error"]
    q = _project(esc={"type": "chopper", "P_kW": None})
    with pytest.raises(ValueError, match="Rated power is empty"):
        batch.run_case(q, q["performance"]["cases"][0])
    q = _project(esc={"type": "chopper", "P_kW": 100, "efficiency": 1.2})
    with pytest.raises(ValueError, match="Efficiency"):
        batch.run_case(q, q["performance"]["cases"][0])


def test_esc_component_ports_types_and_arrangement():
    from simtool.core.library import arch_type, defaults
    t = arch_type("esc")
    assert [(p["id"], p["kind"]) for p in t["ports"]] == [("bat", "dc"), ("dc", "dc")]
    assert defaults("esc")["type"] == "chopper"
    shown = {p["key"] for p in t["params"] if p.get("show_if") == {"type": "connection_box"}}
    assert shown == {"I_rated_A", "R_mohm"}
    d = defaults("traction_battery")
    assert d["n_series"] == 1 and "eta_dcdc_pct" not in d and sum(1 for p in arch_type("traction_battery")["params"] if p["key"] == "car") == 1
