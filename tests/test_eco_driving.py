"""Energy-efficient driving with a running-time supplement (REQ-PERF-078/079)."""
import pytest

from simtool.app import api
from simtool.performance import batch, run, sweep


def _p():
    return api.load_example("example_project.yaml")["project"]


def test_allocate_takes_the_steepest_savings_first():
    hulls = [[(100, 10.0), (110, 6.0), (120, 5.0)],         # 0.4 then 0.1 per s
             [(50, 5.0), (60, 4.0)]]                         # 0.1 per s
    assert run.allocate(hulls, 10) == [110, 50]
    t = run.allocate(hulls, 15)
    assert t[0] + t[1] == pytest.approx(165) and t[0] >= 110


def test_hull_is_convex_and_decreasing():
    pts = [(10, 9.0), (11, 7.0), (12, 6.5), (13, 6.4), (11.5, 8.0), (14, 6.6)]
    h = run._hull([(t, e) for t, e in pts])
    assert [p[0] for p in h] == sorted(p[0] for p in h)
    assert all(b[1] < a[1] for a, b in zip(h, h[1:]))
    slopes = [(a[1] - b[1]) / (b[0] - a[0]) for a, b in zip(h, h[1:])]
    assert all(s1 >= s2 - 1e-9 for s1, s2 in zip(slopes, slopes[1:]))


def test_supplement_meets_the_time_and_saves_energy():
    p = _p()
    c = {**p["performance"]["cases"][0], "driving": "all_out"}
    a = batch.run_case(p, c)["summary"]
    r = batch.run_case(p, {**c, "driving": "supplement", "time_supplement_pct": 6})
    s = r["summary"]
    assert s["time_running_s"] == pytest.approx(a["time_running_s"] * 1.06, rel=0.01)
    assert s["E_line_net_kWh"] < a["E_line_net_kWh"]
    more = batch.run_case(p, {**c, "driving": "supplement", "time_supplement_pct": 10})["summary"]
    assert more["E_line_net_kWh"] <= s["E_line_net_kWh"] + 0.05
    zero = batch.run_case(p, {**c, "driving": "supplement", "time_supplement_pct": 0})["summary"]
    assert zero["time_running_s"] == pytest.approx(a["time_running_s"], rel=1e-3)


def test_energy_optimal_schedule_is_not_worse_than_coasting():
    p = _p()
    sched = [c for c in p["performance"]["cases"] if c.get("driving") == "scheduled"]
    if not sched:
        pytest.skip("no scheduled case in the example")
    c = sched[0]
    co = batch.run_case(p, {**c, "scheduled_strategy": "coasting"})["summary"]
    eo = batch.run_case(p, {**c, "scheduled_strategy": "energy_optimal"})["summary"]
    assert eo["E_line_net_kWh"] <= co["E_line_net_kWh"] + 0.1
    assert abs(eo["time_running_s"] - co["time_running_s"]) < 0.02 * co["time_running_s"]


def test_supplement_is_a_sweep_parameter():
    p = _p()
    assert any(x["id"] == "case:time_supplement_pct" for x in sweep.parameters(p))
