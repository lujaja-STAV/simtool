"""Driving «All-out with coasting»: coast from a speed down to a lower one, then full effort again (REQ-PERF-091)."""
import numpy as np
import pytest

from simtool.app import api
from simtool.performance import batch, run, sweep


def _p():
    return api.load_example("example_project.yaml")["project"]


def _case(p, **kw):
    return {**p["performance"]["cases"][0], "driving": "all_out_coast", **kw}


def test_band_is_a_saw_tooth_with_no_traction_while_coasting():
    p = _p()
    r = batch.run_case(p, _case(p, coast_on_kmh=60, coast_off_kmh=50))
    v, F_trac = np.asarray(r["v_kmh"]), np.asarray(r["F_trac"])
    n = min(len(v), len(F_trac))
    v, F_trac = v[:n], F_trac[:n]
    s = r["summary"]
    assert 0 < s["coast_share"] < 1
    # once above the upper speed, traction is 0 until the speed has fallen to the lower one
    above = v > 60.5
    assert above.any() and np.all(F_trac[above] <= 0.01)
    # traction is used again below the lower speed after coasting (re-acceleration)
    mid = (v > 40) & (v < 49.5)
    assert (F_trac[mid] > 0.01).any()


def test_band_against_all_out_slower_and_cheaper():
    p = _p()
    a = batch.run_case(p, {**_case(p), "driving": "all_out"})["summary"]
    s = batch.run_case(p, _case(p, coast_on_kmh=60, coast_off_kmh=50))["summary"]
    assert s["time_all_out_s"] == pytest.approx(a["time_running_s"], rel=1e-6)
    assert s["time_running_s"] > a["time_running_s"]
    assert s["E_line_net_kWh"] < a["E_line_net_kWh"]
    assert s["E_coast_saved_kWh"] == pytest.approx(a["E_line_net_kWh"] - s["E_line_net_kWh"], rel=0.3)
    wider = batch.run_case(p, _case(p, coast_on_kmh=60, coast_off_kmh=35))["summary"]
    assert wider["E_line_net_kWh"] < s["E_line_net_kWh"] and wider["time_running_s"] > s["time_running_s"]


def test_band_above_the_speeds_reached_is_all_out():
    p = _p()
    a = batch.run_case(p, {**_case(p), "driving": "all_out"})["summary"]
    s = batch.run_case(p, _case(p, coast_on_kmh=300, coast_off_kmh=290))["summary"]
    assert s["time_running_s"] == pytest.approx(a["time_running_s"], rel=1e-9)
    assert s["coast_share"] == 0


@pytest.mark.parametrize("on,off", [(60, 60), (50, 60), (60, 0), (0, -5)])
def test_band_checks(on, off):
    with pytest.raises(ValueError, match="Accelerate again"):
        run.case_settings({"driving": "all_out_coast", "coast_on_kmh": on, "coast_off_kmh": off})
    run.case_settings({"driving": "all_out", "coast_on_kmh": on, "coast_off_kmh": off})    # ignored otherwise


def test_band_in_report_rows_and_sweep():
    p = _p()
    assert ["all_out_coast", "All-out with coasting"] in run.CHOICES["driving"]
    assert any(x["id"] == "case:coast_on_kmh" for x in sweep.parameters(p))
    q = sweep.apply({**p, "performance": {**p["performance"], "cases": [_case(p, coast_on_kmh=60, coast_off_kmh=50)]}},
                    "case:coast_on_kmh", 55)
    c = q["performance"]["cases"][0]
    assert c["coast_on_kmh"] == 55 and c["coast_off_kmh"] == pytest.approx(45)


def test_multiple_traction_scales_the_saving():
    p = _p()
    one = batch.run_case(p, _case(p, coast_on_kmh=60, coast_off_kmh=50))["summary"]
    two = batch.run_case(p, _case(p, coast_on_kmh=60, coast_off_kmh=50, vehicles=2))["summary"]
    assert two["E_coast_saved_kWh"] == pytest.approx(2 * one["E_coast_saved_kWh"])
    assert two["coast_share"] == pytest.approx(one["coast_share"])
