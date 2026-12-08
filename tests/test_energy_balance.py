"""Energy balance per component and service profile (REQ-PERF-080/081)."""
import pytest

from simtool.app import api
from simtool.performance import batch, energy, exports


def _p():
    return api.load_example("example_project.yaml")["project"]


def test_balance_closes_and_matches_the_summary():
    p = _p()
    for r in batch.run_cases(p):
        if "error" in r:
            continue
        s, b = r["summary"], r["summary"]["energy_balance"]
        tin = b["line_in"] + b["other_in"]
        assert abs(b["residual"]) < 0.01 * tin
        assert b["line_in"] == pytest.approx(s["E_line_in_kWh"]) and b["aux"] == pytest.approx(s["E_aux_kWh"])
        assert b["friction"] == pytest.approx(s["E_friction_kWh"])
        chain = b["loss_converter"] + b["loss_motor"] + b["loss_gearbox"]
        assert chain > 0 and b["loss_motor"] > b["loss_gearbox"]


def test_chain_split_against_hand_calculation():
    class D:
        eta_inv, eta_motor, eta_gear = 0.98, 0.95, 0.97
    sp = energy.chain_split([D()], traction=True)
    g, m, i = 1 / .97 - 1, (1 / .95 - 1) / .97, (1 / .98 - 1) / (.97 * .95)
    assert sp["gearbox"] == pytest.approx(g / (g + m + i)) and sum(sp.values()) == pytest.approx(1)


def test_multiple_traction_scales_the_balance():
    p = _p()
    c = dict(p["performance"]["cases"][0])
    one = batch.run_case(p, c)["summary"]["energy_balance"]
    two = batch.run_case(p, {**c, "vehicles": 2})["summary"]["energy_balance"]
    assert two["aux"] == pytest.approx(2 * one["aux"], rel=1e-6)


def test_service_profile_and_exports():
    p = _p()
    res = batch.run_cases(p)
    ids = [r["case"]["id"] for r in res if "error" not in r][:2]
    cfg = {"weights": {ids[0]: 3, ids[1]: 1}, "stabling_h": 6, "stabling_kW": 10, "yearly_km": 100000}
    pr = energy.profile(res, cfg)
    a, b = (next(x for x in pr["cases"] if x["id"] == i)["kWh_per_km"] for i in ids)
    assert pr["kWh_per_km"] == pytest.approx((3 * a + b) / 4)
    assert pr["stabling_kWh_day"] == 60 and pr["total_MWh_year"] == pytest.approx(pr["kWh_per_km"] * 100 + 21.9)
    p["performance"]["service_profile"] = cfg
    assert exports.results_excel(p, res)[:2] == b"PK"
    assert api.perf_profile(p)["n_used"] == 2
    p["performance"]["cases"] = p["performance"]["cases"][:1]
    assert batch.pdf_report(p, batch.run_cases(p))[:4] == b"%PDF"
