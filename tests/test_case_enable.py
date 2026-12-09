"""Cases switched off are not simulated anywhere (REQ-PERF-082, REQ-THERM-046); sweep of the maximum speed of a mode
(REQ-PERF-083)."""
import copy

from simtool.performance import batch, sweep
from test_battery import _project


def _two_cases(p):
    cs = p["performance"]["cases"]
    c2 = copy.deepcopy(cs[0])
    c2["id"], c2["enabled"] = "C-OFF", False
    cs.append(c2)
    return p


def test_switched_off_case_is_not_run():
    p = _two_cases(_project())
    assert [c["id"] for c in batch.active_cases(p)] == [p["performance"]["cases"][0]["id"]]
    res = batch.run_cases(p)
    assert [r["case"]["id"] for r in res] == [p["performance"]["cases"][0]["id"]]
    assert batch.run_cases(p, ["C-OFF"]) == []
    # a case without the field is simulated; switching it does not change its result key
    c = dict(p["performance"]["cases"][0], enabled=True)
    assert batch.case_key(p, c) == batch.case_key(p, p["performance"]["cases"][0])


def test_thermal_lists_only_simulated_cases():
    from simtool.app import api
    p = _two_cases(_project())
    assert "C-OFF" not in [c["id"] for c in api.thermal_battery_info(p)["cases"]]
    assert "C-OFF" not in [r["id"] for r in api.thermal_battery_run(p)["cases"]]


def test_sweep_of_the_maximum_speed_of_a_mode():
    p = _project()
    ps = {x["id"]: x for x in sweep.parameters(p)}
    mid = "mode:normal:v_max_kmh"
    assert mid in ps and ps[mid]["base"] and ps[mid]["unit"] == "km/h"
    q = sweep.apply(p, mid, 40)
    assert q["vehicle"]["modes"][0]["v_max_kmh"] == 40 and p["vehicle"].get("modes", [{}])[0].get("v_max_kmh") != 40
    out = sweep.run(_two_cases(p), mid, 30, 60, 2, thermal=False)
    assert [c["id"] for c in out["cases"]] == [p["performance"]["cases"][0]["id"]]
    v = out["cases"][0]["metrics"]["v_max_kmh"]
    assert v[0] <= 30 + 0.5 and v[1] > v[0]


def test_sweep_gives_winding_and_rotor_temperatures():
    p = _project()
    out = sweep.run(p, "mass_pct", 90, 110, 2, thermal=True)
    assert {"winding_max_C", "rotor_avg_max_C"} <= set(out["metrics"])
    m = out["cases"][0]["metrics"]
    assert all(v is not None and v > 0 for v in m["winding_max_C"] + m["rotor_avg_max_C"])
    assert "rotor_avg_max_C" not in sweep.run(p, "mass_pct", 90, 110, 2, thermal=False)["metrics"]
