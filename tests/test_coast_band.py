"""Driving «All-out, coasting before braking»: before each braking the vehicle coasts down to one speed given by the
user, then brakes normally (REQ-PERF-091)."""
import numpy as np
import pytest

from simtool.app import api
from simtool.performance import batch, run, sweep


def _p():
    return api.load_example("example_project.yaml")["project"]


def _case(p, **kw):
    return {**p["performance"]["cases"][0], "driving": "all_out_coast", **kw}


def _phases(r):
    F, Fb = np.asarray(r["F_trac"]), np.asarray(r["F_el"]) + np.asarray(r["F_fric"])
    return np.where(F > 0.01, 1, np.where(Fb > 0.01, -1, 0))


def test_brakes_only_from_the_given_speed_after_coasting():
    p = _p()
    r = batch.run_case(p, _case(p, coast_to_kmh=45))
    v, ph = np.asarray(r["v_kmh"])[:-1], _phases(r)
    v = v[:len(ph)]
    # every start of a braking that follows coasting is at (about) the given speed or below
    starts = [i for i in range(1, len(ph)) if ph[i] == -1 and ph[i - 1] == 0]
    assert starts and all(v[i] <= 46.5 for i in starts)
    assert 0 < r["summary"]["coast_share"] < 1


def test_against_all_out_slower_cheaper_and_no_chattering():
    p = _p()
    a = batch.run_case(p, {**_case(p), "driving": "all_out"})
    r = batch.run_case(p, _case(p, coast_to_kmh=45))
    s, sa = r["summary"], a["summary"]
    assert s["time_all_out_s"] == pytest.approx(sa["time_running_s"], rel=1e-6)
    assert s["time_running_s"] > sa["time_running_s"]
    assert s["E_line_net_kWh"] < sa["E_line_net_kWh"]
    assert s["E_coast_saved_kWh"] == pytest.approx(sa["E_line_net_kWh"] - s["E_line_net_kWh"], rel=0.3)
    changes = lambda ph: int((np.diff(ph[ph != 0]) != 0).sum())                 # noqa: E731
    assert changes(_phases(r)) <= changes(_phases(a))                           # REQ-PERF-031: no extra alternation
    lower = batch.run_case(p, _case(p, coast_to_kmh=30))["summary"]
    assert lower["E_line_net_kWh"] < s["E_line_net_kWh"] and lower["time_running_s"] > s["time_running_s"]


def test_no_traction_while_coasting():
    p = _p()
    r = batch.run_case(p, _case(p, coast_to_kmh=45))
    assert r["summary"]["coast_share"] > 0.1
    F = np.asarray(r["F_trac"])
    assert np.isclose(F, 0).sum() > 0                                            # exact zeros, not residuals


def test_speed_at_or_above_every_braking_start_is_all_out():
    p = _p()
    a = batch.run_case(p, {**_case(p), "driving": "all_out"})["summary"]
    s = batch.run_case(p, _case(p, coast_to_kmh=300))["summary"]
    assert s["time_running_s"] == pytest.approx(a["time_running_s"], rel=1e-9)
    assert s["coast_share"] == 0


@pytest.mark.parametrize("vc", [0, -5])
def test_check(vc):
    with pytest.raises(ValueError, match="Coast down to"):
        run.case_settings({"driving": "all_out_coast", "coast_to_kmh": vc})
    run.case_settings({"driving": "all_out", "coast_to_kmh": vc})                # ignored otherwise


def test_choice_report_and_sweep():
    p = _p()
    assert ["all_out_coast", "All-out, coasting before braking"] in run.CHOICES["driving"]
    assert any(x["id"] == "case:coast_to_kmh" for x in sweep.parameters(p))
    q = sweep.apply(p, "case:coast_to_kmh", 55)
    assert all(c["coast_to_kmh"] == 55 for c in q["performance"]["cases"])


def test_multiple_traction_scales_the_saving():
    p = _p()
    one = batch.run_case(p, _case(p, coast_to_kmh=45))["summary"]
    two = batch.run_case(p, _case(p, coast_to_kmh=45, vehicles=2))["summary"]
    assert two["E_coast_saved_kWh"] == pytest.approx(2 * one["E_coast_saved_kWh"])
    assert two["coast_share"] == pytest.approx(one["coast_share"])
