"""Compare with the cycles of another software pasted from Excel (REQ-PERF-095)."""
import math

import numpy as np
import pytest

from simtool.app import api
from simtool.performance import batch, external
from simtool.thermal.run import profile_from_run


def _p():
    return api.load_example("example_project.yaml")["project"]


# ------------------------------------------------------------------ reading what is pasted
def test_excel_spanish_with_headers_and_decimal_comma():
    txt = "Tiempo (s)\tVelocidad (rpm)\tPar (Nm)\r\n0\t0\t2.450,5\r\n0,5\t38,2\t2450\r\n1\t77\t-1.200\r\n"
    r = external.read(txt)
    assert r["kind"] == "motor" and r["roles"] == ["time", "speed", "torque"]
    assert r["units"] == {"time": "s", "speed": "rpm", "torque": "N·m"}
    assert r["cycle"]["t"] == [0, 0.5, 1] and r["cycle"]["speed"] == [0, 38.2, 77]
    assert r["cycle"]["load"] == [2450.5, 2450, -1200]
    assert r["header_rows"] == 1 and r["rows"] == 3


def test_no_headers_guessed_from_order_and_size():
    r = external.read("0\t0\t0\n1\t800\t1000\n2\t1600\t900\n")
    assert r["kind"] == "motor" and r["roles"] == ["time", "speed", "torque"] and r["units"]["torque"] == "N·m"
    r = external.read("0;0;0\n1;20;150\n2;40;140\n")                  # km/h and kN: vehicle level
    assert r["kind"] == "vehicle" and r["roles"] == ["time", "speed", "effort"]
    assert r["units"] == {"time": "s", "speed": "km/h", "effort": "kN"}
    r = external.read("0 0 0\n1 20 150000\n2 40 140000\n")           # effort in N
    assert r["units"]["effort"] == "N" and r["cycle"]["load"][1] == 150


def test_columns_in_any_order_units_two_header_rows_and_rows_left_out():
    txt = ("Torque\tSpeed\tTime\n[kNm]\t[1/min]\t[min]\n2,4\t0\t0\n2,4\t100\t0,5\n\t\t\nend\t\t\n")
    r = external.read(txt)
    assert r["roles"] == ["torque", "speed", "time"] and r["header_rows"] == 2
    assert r["units"] == {"time": "min", "speed": "rpm", "torque": "kN·m"}
    assert r["cycle"]["t"] == [0, 30] and r["cycle"]["load"] == [2400, 2400]
    assert r["skipped"] == 1                                         # the «end» row; the empty one is not counted
    v = external.read("Time [s]\tv [km/h]\tF [kN]\tNotes\n0\t0\t200\t1\n1\t3,6\t190\t2\n")
    assert v["kind"] == "vehicle" and v["roles"] == ["time", "speed", "effort", "ignore"]


def test_user_choices_win_and_clear_errors():
    txt = "0\t0\t0\n1\t20\t150\n2\t40\t140\n"
    r = external.read(txt, kind="motor")
    assert r["roles"] == ["time", "speed", "torque"] and r["units"]["speed"] == "rpm"
    r = external.read(txt, kind="vehicle", roles=["time", "speed", "effort"], units={"speed": "m/s"})
    assert r["cycle"]["speed"] == [0, 72, 144]
    r = external.read(txt, kind="vehicle", roles=["time", "ignore", "effort"])
    assert "speed" in r["error"] and "cycle" not in r
    r = external.read("0\t0\t0\n2\t1\t1\n1\t2\t2\n", kind="vehicle", roles=["time", "speed", "effort"])
    assert "time decreases" in r["error"]
    with pytest.raises(ValueError, match="empty"):
        external.read("  \n")
    with pytest.raises(ValueError, match="two rows"):
        external.read("0\t1\t2\n")
    with pytest.raises(api.UserError):
        api.perf_external_read("abc\ndef\n")


def test_numbers_of_every_locale():
    assert external._num("1.234,5", ",") == 1234.5 and external._num("1,234.5") == 1234.5
    assert external._num("−12,5", ",") == -12.5 and external._num("1e3") == 1000 and external._num("1 234,5", ",") == 1234.5
    assert external._num("abc") is None and math.isnan(external._num(""))
    assert external._decimal([["0,5", "1"]]) == "," and external._decimal([["1,234.5"]]) == "."
    assert external._decimal([["1.5", "2"]]) == "." and external._decimal([["1.234,5"]]) == ","


def test_long_cycles_are_thinned_keeping_the_peaks():
    t = np.arange(0, 20000) * 0.1
    y = np.sin(t / 30)
    y[12345] = 9.0
    txt = "\n".join(f"{a}\t{1000 * b}\t{1000 * b}" for a, b in zip(t, y))
    cy = external.read(txt)["cycle"]
    assert len(cy["t"]) <= external.MAX_POINTS * 1.05 and max(cy["load"]) == 9000 and cy["rows"] == 20000
    assert cy["t"][0] == 0 and cy["t"][-1] == pytest.approx(t[-1])


# ------------------------------------------------------------------ conversion and comparison
def test_motor_cycle_to_vehicle_effort():
    cy = {"kind": "motor", "t": [0, 1], "speed": [1000, 1000], "load": [1000, -1000]}
    out = external.to_vehicle(cy, {"ratio": 5, "eta_gear": 0.98, "wheel_mm": 900, "motors": 4})
    r = 0.45
    assert out["v"][0] == pytest.approx(1000 * 2 * math.pi / 60 / 5 * r * 3.6)
    assert out["F"][0] == pytest.approx(1000 * 5 * 0.98 * 4 / r / 1e3)
    assert out["F"][1] == pytest.approx(-1000 * 5 * 4 / (0.98 * r) / 1e3)
    with pytest.raises(ValueError, match="Gear efficiency"):
        external.to_vehicle(cy, {"ratio": 5, "eta_gear": 1.5, "wheel_mm": 900, "motors": 4})
    # missing data: those of the SimTool vehicle
    fb = {"ratio": 5, "eta_gear": 0.98, "wheel_mm": 900, "motors": 4}
    assert external.to_vehicle(cy, {}, fb)["F"][0] == pytest.approx(out["F"][0])


def _motor_cycle_text(res, decimal_comma=True):
    p = profile_from_run(res)
    t = np.asarray(p["t"]) - p["t"][0]
    rows = ["Time [s]\tSpeed [rpm]\tTorque [Nm]"] + [f"{a:.3f}\t{b:.3f}\t{c:.3f}" for a, b, c in zip(t, p["n"], p["T"])]
    txt = "\n".join(rows)
    return txt.replace(".", ",") if decimal_comma else txt


def test_own_motor_cycle_pasted_back_matches_simtool():
    """The motor cycle of a case, pasted back with the gear and wheel of the vehicle, gives the same figures."""
    p = _p()
    case = p["performance"]["cases"][0]
    res = batch.run_case(p, case)
    cy = external.read(_motor_cycle_text(res))["cycle"]
    assert cy["kind"] == "motor"
    out = external.compare(res, {**cy, "case": case["id"], "params": {}})
    assert out["motor"] and out["params"]["ratio"] == res["drive"]["ratio"]
    rows = {x["key"]: x for x in out["rows"]}
    for k in ("duration_s", "v_max_kmh", "n_max_rpm", "T_max_Nm", "T_min_Nm", "F_max_kN", "distance_km"):
        assert rows[k]["pct"] is None or abs(rows[k]["pct"]) < 0.5, k
    # efforts: the SimTool effort of the motors at the wheel is shared by all the traction motors
    assert abs(rows["E_trac_kWh"]["pct"]) < 2


def test_vehicle_level_cycle_and_api_with_time_shift():
    p = _p()
    case = p["performance"]["cases"][0]
    res = batch.run_case(p, case)
    s = external.from_run(res)
    txt = "Time\tSpeed (km/h)\tEffort (kN)\n" + "\n".join(f"{a:.2f}\t{b:.3f}\t{c * 1.1:.3f}" for a, b, c in zip(s["t"], s["v"], s["F"]))
    got = api.perf_external_read(txt)
    assert got["kind"] == "vehicle"
    out = api.perf_external_compare(p, {**got["cycle"], "case": case["id"], "shift_s": 5})
    rows = {x["key"]: x for x in out["rows"]}
    assert rows["F_max_kN"]["pct"] == pytest.approx(10, abs=0.2) and "n_max_rpm" not in rows
    assert out["other"]["t"][0] == pytest.approx(5) and out["case"]["id"] == case["id"]
    with pytest.raises(api.UserError, match="not found"):
        api.perf_external_compare(p, {**got["cycle"], "case": "nope"})


def test_pasted_cycles_kept_in_the_project_are_not_inputs():
    p = _p()
    k0 = api._perf_key(p)
    p["performance"]["external_cycles"] = [{"id": "ext1", "name": "X", "kind": "vehicle", "t": [0, 1], "speed": [0, 1], "load": [0, 1]}]
    assert api._perf_key(p) == k0
    from simtool.core.project import empty_project, normalize
    assert empty_project()["performance"]["external_cycles"] == []
    q = normalize({k: v for k, v in empty_project().items()})
    q["performance"].pop("external_cycles")
    assert normalize(q)["performance"]["external_cycles"] == []


def test_motor_and_vehicle_speed_columns_together():
    """Several speed columns: a motor cycle takes the rpm one (never the km/h one as rpm), vehicle level the km/h one."""
    txt = ("Time [s]\tVehicle speed [km/h]\tMotor speed [rpm]\tTorque [Nm]\tEffort [kN]\n"
           "0\t0\t0\t1000\t40\n10\t80,04\t3000\t500\t20\n")
    r = external.read(txt)
    assert r["kind"] == "motor" and r["roles"] == ["time", "ignore", "speed", "torque", "ignore"]
    assert r["cycle"]["speed"] == [0, 3000]
    v = external.to_vehicle(r["cycle"], {"ratio": 6.5, "eta_gear": 0.98, "wheel_mm": 920, "motors": 4})["v"]
    assert v[1] == pytest.approx(3000 * 2 * math.pi / 60 / 6.5 * 0.46 * 3.6) == pytest.approx(80.04, abs=0.01)
    r = external.read(txt, kind="vehicle")
    assert r["roles"] == ["time", "speed", "ignore", "ignore", "effort"] and r["units"]["speed"] == "km/h"
    assert r["cycle"]["speed"] == [0, 80.04]
    # the user picks another column as speed: its own unit (from its header) is used
    r = external.read(txt, kind="motor", roles=["time", "speed", "ignore", "torque", "ignore"], units={})
    assert r["cycle"]["speed"] == [0, 80.04] and r["units"]["speed"] == "rpm"


def test_thousands_with_dots_in_a_spanish_excel():
    r = external.read("0\t0\t1.200\n10\t3.000\t500\n")
    assert r["cycle"]["speed"] == [0, 3000] and r["cycle"]["load"] == [1200, 500]
    r = external.read("0\t0\t1.200\n10.5\t3.000\t500\n")              # a clear decimal point: dots are decimals
    assert r["cycle"]["speed"] == [0, 3]
