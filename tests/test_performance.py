"""Performance module against analytical solutions: static requirements, routes and cases."""
import numpy as np
import pytest

from simtool.performance import evaluate, simulate
from simtool.performance.track import from_rows, read_xlsx, reverse_rows, template_xlsx, validate
from simtool.vehicle import capability

G = 9.81
FAST = {"jerk_mps3": 1e4, "a_max_mps2": 10, "decel_mps2": 1.0, "aux_P_kW": 0, "dx_m": 0.5,
        "U_traction_V": 1000, "U_regen_V": 1000, "U_rheostatic_V": 1000}


def flat(L=2000.0, v=72, stops=None):
    return validate({"name": "flat", "gradients": [], "curves": [], "speed_limits": [[0, L, v]],
                     "stops": stops or [[0, "A", "station", None, None], [L, "B", "station", None, None]],
                     "settings": {"station_dwell_s": 20, "traffic_light_dwell_s": 5, "terminal_dwell_s": 100}})


def test_constant_force_kinematics(simple):
    p = simple()                                    # 50 kN on 50 t: a = 1 m/s²
    ev = lambda **r: evaluate(p, {"load": "AW0", "limit": 0, **r})
    assert ev(type="acc_initial")["value"] == pytest.approx(1.0)
    v = 60 / 3.6
    assert ev(type="time_to_speed", v1_kmh=0, v2_kmh=60)["value"] == pytest.approx(v, rel=1e-3)
    assert ev(type="distance_to_speed", v1_kmh=0, v2_kmh=60)["value"] == pytest.approx(v ** 2 / 2, rel=1e-3)
    assert ev(type="acc_mean", v1_kmh=0, v2_kmh=60)["value"] == pytest.approx(1.0, rel=1e-3)


def test_time_to_distance_matches_kinematics(simple):
    """REQ-PERF-033: constant 1 m/s² from rest, t = sqrt(2 d / a); from a speed v1, d = v1 t + t²/2."""
    p = simple()
    ev = lambda **r: evaluate(p, {"load": "AW0", "limit": 100, **r})
    assert ev(type="time_to_distance", distance_m=200)["value"] == pytest.approx(20.0, rel=2e-3)
    v1 = 36 / 3.6                                   # 10 m/s: 200 = 10 t + t²/2 -> t = 12.37 s
    assert ev(type="time_to_distance", distance_m=200, v1_kmh=36)["value"] == pytest.approx(-10 + (100 + 400) ** 0.5, rel=2e-3)
    r = ev(type="time_to_distance", distance_m=200, limit=15)
    assert r["pass"] is False and r["unit"] == "s"


def test_rotating_mass_and_gradient(simple):
    p = simple(rot_t=5)
    r = evaluate(p, {"type": "acc_initial", "load": "AW0", "gradient_permil": 20, "limit": 0})
    assert r["value"] == pytest.approx((50e3 - 50e3 * G * 0.02) / 55e3, rel=1e-4)


def test_power_limit_and_balancing_speed(simple):
    p = simple(F_motor_kN=50, P_motor_kW=250, v_max_kmh=200)
    v_eq = 500e3 / (50e3 * G * 0.02) * 3.6          # F·v = P and F = m·g·i
    r = evaluate(p, {"type": "balancing_speed", "load": "AW0", "gradient_permil": 20, "limit": 0})
    assert r["value"] == pytest.approx(v_eq, rel=5e-3)


def test_degraded_mode_requirement_fails(simple):
    p = simple()
    r = evaluate(p, {"type": "acc_initial", "load": "AW0", "mode": "inv1_out", "limit": 0.8})
    assert r["value"] == pytest.approx(0.5) and not r["pass"]


def test_example_requirements_run():
    from simtool.app import api
    p = api.load_example("example_project.yaml")["project"]
    res = [evaluate(p, r) for r in p["performance"]["requirements"]]
    assert all("error" not in r for r in res)
    assert any(not r["pass"] for r in res)          # P-05 fails on purpose


def test_flat_run_matches_kinematics(simple):
    """Level track, a = 1 m/s² up to 72 km/h, cruise, braking at 1 m/s²: analytical time."""
    p = simple()
    res = simulate(capability(p, "AW0"), flat(), FAST)
    v = 20.0
    t_exp = 2 * v / 1.0 + (2000 - v ** 2) / v
    s = res["summary"]
    assert s["time_running_s"] == pytest.approx(t_exp, rel=3e-3)
    assert s["E_regenerated_kWh"] == pytest.approx(s["E_wheel_traction_kWh"], rel=2e-2)   # no losses
    assert s["time_total_s"] == pytest.approx(s["time_running_s"] + 100, rel=1e-6)      # end-of-route dwell


def test_dwell_and_traffic_lights(simple):
    p = simple()
    t = flat(3000, stops=[[0, "A", "station", None, None], [1000, "TL", "traffic_light", None, None],
                          [2000, "S", "station", None, None], [3000, "B", "station", None, None]])
    res = simulate(capability(p, "AW0"), t, FAST)
    assert [s["dwell_s"] for s in res["sections"]] == [5, 20, 100]
    assert len(res["sections"]) == 3


def test_line_current_limit(simple):
    p = simple()
    res = simulate(capability(p, "AW0"), flat(), {**FAST, "I_catenary_max_A": 100})
    assert res["summary"]["P_line_max_kW"] <= 100 * 1000 / 1e3 + 1.0
    assert res["summary"]["I_line_max_A"] <= 101


def test_catenary_current_limit_only_in_traction(simple):
    """REQ-PERF-092: the catenary current limit of the train limits the traction only; the regeneration is limited
    by the pantographs alone."""
    p = simple()
    cap = capability(p, "AW0")
    c = {**FAST, "braking": "regenerative", "regen_fraction": 1.0}
    free = simulate(cap, flat(), c)
    lim = simulate(cap, flat(), {**c, "I_catenary_max_A": 100})
    assert free["summary"]["I_line_min_A"] < -150
    assert lim["summary"]["I_line_max_A"] <= 101
    assert lim["summary"]["I_line_min_A"] == pytest.approx(free["summary"]["I_line_min_A"], rel=0.05)
    assert lim["summary"]["I_limit_A"] == pytest.approx(100) and lim["summary"]["I_limit_regen_A"] > 100
    pant = simulate(cap, flat(), {**c, "I_catenary_max_A": 1000, "I_pantograph_max_A": 120})
    assert pant["summary"]["I_line_min_A"] >= -121 and pant["summary"]["I_limit_regen_A"] == pytest.approx(120 * cap.n_pant)


def test_jerk_limit_on_start(simple):
    p = simple()
    res = simulate(capability(p, "AW0"), flat(), {**FAST, "jerk_mps3": 0.5, "dx_m": 0.2})
    t, v = res["t"], res["v_kmh"] / 3.6
    run = v > 0                        # the step samples; the exact stop points (v = 0) are not steps
    t, v = t[run], v[run]
    a = np.diff(v) / np.diff(t)
    tm = (t[1:] + t[:-1]) / 2
    early = tm < 1.5
    assert np.all(a[early] <= 0.5 * tm[early] + 0.15)       # a(t) ≤ j·t during the ramp
    assert a.max() == pytest.approx(1.0, abs=0.05)


@pytest.mark.parametrize("strategy", ["coasting", "reduced_effort"])
def test_scheduled_meets_the_time(simple, strategy):
    p = simple()
    t = flat(stops=[[0, "A", "station", None, None], [2000, "B", "station", None, 150.0]])
    res = simulate(capability(p, "AW0"), t, {**FAST, "dx_m": 1.0, "driving": "scheduled", "scheduled_strategy": strategy})
    sec = res["sections"][0]
    assert sec["time_s"] == pytest.approx(150, abs=1.5) and sec["all_out_s"] < 125
    assert res["summary"]["late_sections"] == 0


def test_timetable_is_absolute_and_dwells_count(simple):
    """REQ-PERF-032: the target is the arrival from the start of the route (dwell included), not a running time."""
    p = simple()
    t = flat(L=4000, stops=[[0, "A", "station", None, None], [2000, "B", "station", None, 150.0],
                            [4000, "C", "station", None, 330.0]])
    res = simulate(capability(p, "AW0"), t, {**FAST, "dx_m": 1.0, "driving": "scheduled"})
    a, b = res["sections"]
    assert a["arrival_s"] == pytest.approx(150, abs=1.5) and b["arrival_s"] == pytest.approx(330, abs=1.5)
    assert b["scheduled_s"] == pytest.approx(330 - 150 - 20, abs=1.5)         # 20 s dwell at B inside the 330 s
    assert b["arrival_diff_s"] == pytest.approx(0, abs=1.5) and res["summary"]["late_sections"] == 0


def test_timetable_delay_is_recovered(simple):
    """A late arrival leaves less time for the next section, which runs faster than its own share would need."""
    p = simple()
    L = 2000
    stops = [[0, "A", "station", None, None], [L, "B", "station", None, 100.0], [2 * L, "C", "station", None, 235.0]]
    cap = capability(p, "AW0")
    on_time = simulate(cap, flat(L=2 * L, stops=stops), {**FAST, "dx_m": 1.0, "driving": "scheduled"})
    assert on_time["sections"][0]["arrival_diff_s"] > 0.5 or on_time["sections"][0]["all_out_s"] > 100   # B is tight
    b_late = on_time["sections"][0]["arrival_s"]
    assert on_time["sections"][1]["scheduled_s"] == pytest.approx(235 - b_late - 20, abs=0.5)   # less than 115 s


def test_section_without_target_shares_the_time(simple):
    p = simple()
    stops = [[0, "A", "station", None, None], [2000, "B", "station", None, None], [4000, "C", "station", None, 330.0]]
    res = simulate(capability(p, "AW0"), flat(L=4000, stops=stops), {**FAST, "dx_m": 1.0, "driving": "scheduled"})
    a, b = res["sections"]
    assert a["scheduled_s"] == pytest.approx((330 - 20) / 2, abs=1.0) and b["arrival_s"] == pytest.approx(330, abs=2.0)


def test_old_run_times_are_converted():
    from simtool.performance import track as T
    tr = validate({"name": "x", "gradients": [], "curves": [], "speed_limits": [[0, 3000, 72]],
                   "stops": [[0, "A", "station", None, None], [1000, "B", "station", None, 100.0],
                             [2000, "C", "station", 30.0, 80.0], [3000, "D", "station", None, 90.0]],
                   "settings": {"station_dwell_s": 20, "traffic_light_dwell_s": 8, "terminal_dwell_s": 100}})
    assert T.convert_run_times(tr) == 0
    assert [s[4] for s in tr["stops"]] == [None, 100.0, 200.0, 320.0]          # 100, +20+80, +30+90 = 100, 200, 320
    tr2 = validate({"name": "y", "gradients": [], "curves": [], "speed_limits": [[0, 3000, 72]],
                    "stops": [[0, "A", "station", None, None], [1000, "B", "station", None, None],
                              [2000, "C", "station", None, 80.0]],
                    "settings": {"station_dwell_s": 20, "traffic_light_dwell_s": 8, "terminal_dwell_s": 100}})
    assert T.convert_run_times(tr2) == 1 and tr2["stops"][2][4] is None         # chain broken: cannot convert


def test_old_track_excel_and_project_are_converted():
    import io
    from openpyxl import Workbook
    from simtool.core.project import migrate
    from simtool.performance import track as T
    wb = Workbook()
    ws = wb.active
    ws.title = "R"
    ws.append(["distance_m", "gradient_permil", "curve_radius_m", "speed_limit_kmh", "stop", "stop_type", "dwell_s",
               "scheduled_run_time_s"])
    ws.append([0, 0, 0, 70, "A", "station", None, None])
    ws.append([1000, None, None, None, "B", "station", None, 100])
    ws.append([2000, None, None, None, "C", "station", None, 80])
    buf = io.BytesIO()
    wb.save(buf)
    tr = T.read_xlsx(buf.getvalue())[0]
    assert [s[4] for s in tr["stops"]] == [None, 100.0, 200.0] and "converted" in tr["notice"]
    new = T.read_xlsx(T.template_xlsx())
    assert all("notice" not in t for t in new)
    d, notes = migrate({"format_version": 5, "performance": {"tracks": [
        {"id": "r", "name": "R", "gradients": [], "curves": [], "speed_limits": [[0, 2000, 70]],
         "stops": [[0, "A", "station", None, None], [1000, "B", "station", None, 100.0], [2000, "C", "station", None, 80.0]],
         "settings": {}}]}})
    assert [s[4] for s in d["performance"]["tracks"][0]["stops"]] == [None, 100.0, 200.0] and notes


def test_reverse_route_timetable():
    from simtool.performance import track as T
    rows = [[0, 0, 0, 70, "A", "station", None, None], [1000, 0, 0, None, "B", "station", None, 100],
            [2000, 0, 0, None, "C", "station", None, 230]]
    rev = T.reverse_rows(rows)
    stops = [r for r in rev if r[4]]
    assert [r[4] for r in stops] == ["C", "B", "A"] and [r[7] for r in stops] == [None, 230 - 100 - 20, None]


def test_scheduled_too_tight_reports_delay(simple):
    p = simple()
    t = flat(stops=[[0, "A", "station", None, None], [2000, "B", "station", None, 60.0]])
    res = simulate(capability(p, "AW0"), t, {**FAST, "driving": "scheduled"})
    assert res["sections"][0]["delay_s"] == pytest.approx(120 - 60, rel=5e-3)


def test_brake_blending_with_a_converter_out(simple):
    p = simple()
    cap = capability(p, "AW0", "inv1_out")
    e = simulate(cap, flat(), {**FAST, "decel_mps2": 0.5, "blending": "electric_priority"})["summary"]
    f = simulate(cap, flat(), {**FAST, "decel_mps2": 0.5, "blending": "friction_substitutes"})["summary"]
    assert f["E_friction_kWh"] > e["E_friction_kWh"] + 1
    assert f["E_regenerated_kWh"] < e["E_regenerated_kWh"]


def test_rheostatic_braking_returns_nothing(simple):
    p = simple()
    s = simulate(capability(p, "AW0"), flat(), {**FAST, "braking": "rheostatic"})["summary"]
    assert s["E_regenerated_kWh"] == pytest.approx(0, abs=1e-6) and s["E_rheostatic_kWh"] > 1


def test_variable_auxiliaries(simple):
    p = simple()
    c = simulate(capability(p, "AW0"), flat(), {**FAST, "aux_P_kW": 10})["summary"]
    v = simulate(capability(p, "AW0"), flat(), {**FAST, "aux_P_kW": 10, "aux_mode": "variable", "aux_k": 0.05})["summary"]
    assert v["E_aux_kWh"] > c["E_aux_kWh"]


def test_impossible_gradient_reports_position(simple):
    p = simple(F_motor_kN=5)                         # 10 kN cannot climb 30 ‰ with 50 t
    t = validate({"gradients": [[100, 1900, 30]], "speed_limits": [[0, 2000, 60]],
                  "stops": [[0, "A", "station", None, None], [2000, "B", "station", None, None]]})
    with pytest.raises(ValueError, match="cannot run"):
        simulate(capability(p, "AW0"), t, FAST)


def test_curve_resistance_rockl(simple):
    cap = capability(simple(), "AW0")
    F = cap.curve_force(np.array([500.0, 0.0]))
    assert F[0] == pytest.approx(50e3 * G * (650 / 445) / 1000) and F[1] == 0


def test_track_template_has_four_routes_and_settings():
    tracks = read_xlsx(template_xlsx())
    assert len(tracks) == 4
    assert len(tracks[2]["stops"]) == 27 and tracks[2]["stops"][-1][0] == 36010
    out, back = tracks[:2]
    assert out["stops"][0][1] == back["stops"][-1][1]
    assert any(s[2] == "traffic_light" for s in out["stops"])
    assert out["settings"]["terminal_dwell_s"] > 0
    g_out = sum((b - a) * g for a, b, g in out["gradients"])
    g_back = sum((b - a) * g for a, b, g in back["gradients"])
    assert g_out == pytest.approx(-g_back)          # reverse route: same altitude difference, opposite sign


def test_single_table_rows_keep_previous_values():
    t = from_rows("r", [[0, 10, 0, 50, "A", None, None, None], [500, None, None, None, "B", None, None, None],
                        [800, -5, None, 30, None, None, None, None], [1000, None, None, None, None, None, None, None]])
    assert t["gradients"] == [[0, 800, 10], [800, 1000, -5]]
    assert t["speed_limits"] == [[0, 800, 50], [800, 1000, 30]]
    assert [s[1] for s in t["stops"]] == ["A", "B", "End"]


def test_track_errors():
    with pytest.raises(ValueError, match="overlap"):
        validate({"gradients": [[0, 100, 0], [50, 200, 1]], "speed_limits": [[0, 200, 50]],
                  "stops": [[0, "a", 0], [200, "b", 0]]})
    with pytest.raises(ValueError, match="Excel"):
        read_xlsx(b"not an excel file")
    assert reverse_rows([[0, 0, 0, 50, "A", "station", None, None], [100, None, None, None, "B", "station", None, 30]])[-1][4] == "A"


def test_speed_reaches_zero_at_every_stop_and_during_dwell(simple):
    """The output profile has v = 0 at the arrival and departure of every stop and stays at 0 during the dwell
    (REQ-PERF-026)."""
    p = simple()
    stops = [[0, "A", "station", None, None], [1500, "B", "station", None, None], [3000, "C", "station", None, None]]
    tr = flat(3000, stops=stops)
    res = simulate(capability(p, "AW0"), tr, FAST)
    x, v, t = res["x"], res["v_kmh"], res["t"]
    assert len(x) == len(v) == len(t) == len(res["F_trac"]) == len(res["P_line"])
    for xs in (0.0, 1500.0, 3000.0):
        at = np.isclose(x, xs)
        assert at.any() and np.allclose(v[at], 0.0)
    sec = res["sections"][0]
    arr = sec["time_s"]
    dep = arr + sec["dwell_s"]
    at_b = np.isclose(x, 1500.0)
    assert np.isclose(t[at_b].min(), arr) and np.isclose(t[at_b].max(), dep)       # at rest for the whole dwell
    inside = (t > arr + 1e-6) & (t < dep - 1e-6)
    assert not inside.any() or np.allclose(v[inside], 0.0)
    assert np.all(np.diff(t) >= -1e-9)


def _sec(frm, to, typ, dist, t0, run, dwell, sched=None):
    return {"from": frm, "to": to, "to_type": typ, "distance_m": dist, "time_s": run, "departure_s": t0,
            "arrival_s": t0 + run, "dwell_s": dwell, "scheduled_s": None, "scheduled_arrival_s": sched}


def test_timetable_tables():
    """REQ-PERF-034/036: only stations; the target comes from the timetable; times are hh:mm:ss."""
    from simtool.performance import batch
    # A -(station, scheduled 120 s)-> B -(traffic light, 8 s)-> L -> C (station, scheduled 330 s)
    r = {"sections": [_sec("A", "B", "station", 1000, 0.0, 117.4, 20, 120),
                      _sec("B", "L", "traffic_light", 500, 137.4, 61, 8),
                      _sec("L", "C", "station", 700, 206.4, 100, 180, 330)]}
    a = batch.arrival_rows(r)
    assert [x[0] for x in a] == ["A", "B", "C"]                       # the traffic light is not listed
    assert a[1][1:] == ["00:02:00", "00:01:57", "-00:00:03", "00:02:17", 20]
    assert a[2][2] == "00:05:06" and a[2][3] == "-00:00:24" and a[2][4] == "—"
    s = batch.section_rows(r)
    assert [x[:2] for x in s] == [["A", "B"], ["B", "C"]]             # station to station
    assert s[0][3:] == ["00:02:00", "00:01:57", "-00:00:03"]
    # B -> C: departure at 137.4 s, standstill at the light included; target 330 − (120 + 20) = 190 s
    assert s[1][2] == 1200 and s[1][3] == "00:03:10" and s[1][4] == "00:02:49" and s[1][5] == "-00:00:21"


def test_timetable_rows_span_stations_without_time():
    """REQ-PERF-034: a station without a scheduled time does not end a row; without a timetable every station does."""
    from simtool.performance import batch
    r = {"sections": [_sec("A", "B", "station", 1000, 0.0, 100, 20),
                      _sec("B", "C", "station", 1000, 120.0, 100, 20, 260),
                      _sec("C", "D", "station", 1000, 240.0, 100, 180)]}
    s = batch.section_rows(r)
    assert [x[:2] for x in s] == [["A", "C"], ["C", "D"]]
    assert s[0][3] == "00:04:20" and s[0][4] == "00:03:40" and s[1][3] == "—" and s[1][5] == "—"
    r2 = {"sections": [_sec("A", "B", "station", 1000, 0.0, 100, 20), _sec("B", "C", "station", 1000, 120.0, 100, 180)]}
    assert [x[:2] for x in batch.section_rows(r2)] == [["A", "B"], ["B", "C"]]
    assert all(x[3] == "—" for x in batch.section_rows(r2))


def test_clock_format():
    """REQ-PERF-036: hh:mm:ss with two digits everywhere; differences keep their sign."""
    from simtool.performance import batch
    assert batch._clock(124) == "00:02:04" and batch._clock(3725) == "01:02:05" and batch._clock(None) == "—"
    assert batch._clock(890, True) == "+00:14:50" and batch._clock(-3, True) == "-00:00:03" and batch._clock(0.2, True) == "±00:00:00"


def test_simulation_report_has_fixed_sections(monkeypatch):
    """REQ-PERF-021: the report always has the same sections in the same order; only the cases change."""
    from simtool.app import api
    from simtool.core import pdfreport
    from simtool.performance import batch
    p = api.load_example("example_project.yaml")["project"]
    seen = {}
    monkeypatch.setattr(pdfreport.PdfReport, "build", lambda self: seen.setdefault("items", self.items) and b"%PDF")
    batch.pdf_report(p, batch.run_cases(p, ["C-02"]))
    items = seen["items"]
    heads = [i["title"] for i in items if i["kind"] == "heading" and i["level"] == 1]
    assert heads == ["Overview", "Vehicle", "Vehicle performance", "Static requirements", "Track data",
                     "Simulation overview", "Results", "Thermal validation of the traction motor"]
    assert not any(i.get("landscape") for i in items if i["kind"] == "table")          # A4 portrait throughout
    caps = [i["caption"] for i in items if i["kind"] == "table"]
    assert any("Arrival at each stop" in c for c in caps) and any("target, actual" in c for c in caps)


def test_track_excel_old_chainage_column_still_read():
    """REQ-GEN-033: the template says distance_m; files with the old chainage_m column are still read."""
    import io
    from openpyxl import load_workbook
    from simtool.performance import track
    raw = track.template_xlsx()
    wb = load_workbook(io.BytesIO(raw))
    sheets = [ws for ws in wb.worksheets if ws.cell(1, 1).value == "distance_m"]
    assert sheets
    new = track.read_xlsx(raw)
    for ws in sheets:
        ws.cell(1, 1).value = "chainage_m"
    buf = io.BytesIO()
    wb.save(buf)
    old = track.read_xlsx(buf.getvalue())
    assert [t["stops"] for t in old] == [t["stops"] for t in new]


def test_no_traction_brake_chattering():
    """REQ-PERF-031: the braking curve joins a decelerating profile once (example case C-02 used to chatter)."""
    from simtool.app import api
    from simtool.performance import batch
    p = api.load_example("example_project.yaml")["project"]
    for r in batch.run_cases(p):
        x, F = np.asarray(r["x"]), np.asarray(r["F"])
        stops = batch.find_track(p, r["case"]["track"])["stops"]
        for a, b in zip(stops, stops[1:]):
            m = (x > a[0] + 1) & (x < b[0] - 1)
            s = np.sign(np.where(abs(F[m]) < 50, 0, F[m]))
            s = s[s != 0]
            assert int(np.sum(s[1:] != s[:-1])) <= 6, (r["case"]["id"], a[1], b[1])


# ----------------------------------------------------------------------------- stops (REQ-PERF-037/038)
def _track_with(stop_type):
    rows = [[0, 0, 0, 60, "A", "station", None, None], [1000, None, None, None, "X", stop_type, None, None],
            [2000, None, None, None, "B", "station", None, None]]
    return from_rows("T", rows)


def test_crossing_stop_type_and_defaults():
    """REQ-PERF-038: crossing is a stop type with its own default standstill (equal to the traffic light's)."""
    import io

    from openpyxl import load_workbook

    from simtool.performance import track
    t = _track_with("crossing")
    assert t["stops"][1][2] == "crossing" and track.dwell(t, 1) == 8.0
    t["settings"]["crossing_dwell_s"] = 12.0
    assert track.dwell(t, 1) == 12.0
    t["stops"][1][3] = 5.0
    assert track.dwell(t, 1) == 5.0                                     # dwell_s of the row wins
    t["stops"][1][3] = None
    del t["settings"]["crossing_dwell_s"]
    t["settings"]["traffic_light_dwell_s"] = 9.0
    assert track.dwell(t, 1) == 9.0                                     # routes of earlier versions
    with pytest.raises(ValueError, match="station, traffic_light or crossing"):
        _track_with("bridge")
    wb = load_workbook(io.BytesIO(track.template_xlsx()))
    assert any(r[0] == "crossing_dwell_s" for r in wb["Settings"].iter_rows(values_only=True))
    assert any(s[2] == "crossing" for t_ in track.read_xlsx(track.template_xlsx()) for s in t_["stops"])


def test_workbook_without_crossing_setting_takes_the_traffic_light_dwell():
    import io

    from openpyxl import load_workbook

    from simtool.performance import track
    wb = load_workbook(io.BytesIO(track.template_xlsx()))
    ws = wb["Settings"]
    for row in list(ws.iter_rows(min_row=2)):
        if row[0].value == "crossing_dwell_s":
            ws.delete_rows(row[0].row)
    for row in ws.iter_rows(min_row=2):
        if row[0].value == "traffic_light_dwell_s":
            row[1].value = 11
    buf = io.BytesIO()
    wb.save(buf)
    assert track.read_xlsx(buf.getvalue())[0]["settings"]["crossing_dwell_s"] == 11.0


def test_case_options_stop_at_traffic_lights_and_crossings():
    """REQ-PERF-037: unchecked, the stops of that type are ignored (no braking, no standstill); checked by default."""
    from simtool.app import api
    from simtool.performance import batch
    from simtool.performance.run import case_settings
    p = api.load_example("example_project.yaml")["project"]
    base = dict(p["performance"]["cases"][0])
    base.pop("stop_traffic_lights", None)
    base.pop("stop_crossings", None)
    cs = case_settings(base)
    assert cs["stop_traffic_lights"] is True and cs["stop_crossings"] is True       # earlier projects: both checked
    trk = batch.find_track(p, base.get("track"))
    for typ, key in (("traffic_light", "stop_traffic_lights"), ("crossing", "stop_crossings")):
        if not any(s[2] == typ for s in trk["stops"]):
            trk["stops"].insert(1, [(trk["stops"][0][0] + trk["stops"][1][0]) / 2, f"{typ} test", typ, None, None])
        r_all = batch.run_case(p, base)
        r_off = batch.run_case(p, {**base, key: False})
        n = sum(1 for s in trk["stops"] if s[2] == typ)
        assert len(r_off["sections"]) == len(r_all["sections"]) - n
        assert r_off["summary"]["time_total_s"] < r_all["summary"]["time_total_s"]
        assert not any(s["to_type"] == typ for s in r_off["sections"])
        assert any(s["to_type"] == typ for s in r_all["sections"])
        # the timetable tables list stations only, in both cases
        assert [a[0] for a in batch.arrival_rows(r_all)] == [a[0] for a in batch.arrival_rows(r_off)]
        # the standstill at the stop is part of the actual station-to-station time
        assert sum(x["actual_s"] for x in batch.section_times(r_all)) > sum(x["actual_s"] for x in batch.section_times(r_off))


def test_target_from_timetable_in_all_out_case():
    """REQ-PERF-034: the target is the timetable one also when the case drives all-out."""
    from simtool.app import api
    from simtool.performance import batch
    p = api.load_example("example_project.yaml")["project"]
    c = {**p["performance"]["cases"][0], "driving": "all_out"}
    r = batch.run_case(p, c)
    s = batch.section_times(r)
    assert s and s[0]["target_s"] is not None and s[0]["diff_s"] == pytest.approx(s[0]["actual_s"] - s[0]["target_s"])


def test_report_static_requirements_section(monkeypatch):
    """REQ-PERF-035: the report evaluates every static requirement, independent of the cases chosen."""
    from simtool.app import api
    from simtool.core import pdfreport
    from simtool.performance import batch
    p = api.load_example("example_project.yaml")["project"]
    seen = {}
    monkeypatch.setattr(pdfreport.PdfReport, "build", lambda self: seen.setdefault("items", self.items) and b"%PDF")
    batch.pdf_report(p, batch.run_cases(p, ["C-02"]))
    items = seen["items"]
    k = next(i for i, it in enumerate(items) if it.get("title") == "Static requirements")
    tab = next(it for it in items[k:] if it["kind"] == "table")
    assert len(tab["rows"]) == len(p["performance"]["requirements"]) and tab["status_cols"] == {7}
    assert {r[-1] for r in tab["rows"]} <= {"Pass", "Fail", "Error"}


# ----------------------------------------------------------------------------- report of 0.5.0 (PERF-040…042)
def _report_tables(project, ids=None):
    """Captions and columns of the tables of the performance PDF, captured from the common template."""
    from simtool.core import pdfreport
    from simtool.performance import batch
    seen = []
    orig = pdfreport.PdfReport.table

    def spy(self, columns, rows, caption, *a, **k):
        seen.append((caption, columns, k))
        return orig(self, columns, rows, caption, *a, **k)
    pdfreport.PdfReport.table = spy
    try:
        batch.pdf_report(project, batch.run_cases(project, ids), ["track", "results"])
    finally:
        pdfreport.PdfReport.table = orig
    return seen


def _example():
    import pathlib
    import yaml
    import simtool
    return yaml.safe_load((pathlib.Path(simtool.__file__).parent / "examples" / "example_project.yaml").read_text())


def test_report_track_section_only_stations_and_stops_that_matter():
    p = _example()
    cases = p["performance"]["cases"]
    first = cases[0]
    first["stop_traffic_lights"], first["stop_crossings"] = True, False
    seen = _report_tables(p, [first["id"]])
    caps = [c for c, _, _ in seen]
    assert any(c.startswith("Stations and timetable of") for c in caps)
    assert not any(c.startswith(("Speed limits of", "Gradients of", "Curves of")) for c in caps)
    assert not any(c.startswith("Crossings of") for c in caps)
    st = next(cols for c, cols, _ in seen if c.startswith("Stations and timetable of"))
    assert st == ["Distance (m)", "Station", "Scheduled time from the start (hh:mm:ss)", "Dwell (s)"]
    tl = [cols for c, cols, _ in seen if c.startswith("Traffic lights of")]
    assert tl and tl[0] == ["Distance (m)", "Stop", "Dwell (s)"]
    first["stop_traffic_lights"] = False
    caps = [c for c, _, _ in _report_tables(p, [first["id"]])]
    assert not any(c.startswith("Traffic lights of") for c in caps)


def test_report_timetable_differences_coloured():
    from simtool.core.pdfreport import _sign_color
    assert _sign_color("+00:00:14") == "#B42318"
    assert _sign_color("-00:00:03") == "#1A7F37"
    assert _sign_color("±00:00:00") == "#1A7F37"
    assert _sign_color("—") not in ("#B42318", "#1A7F37")
    seen = _report_tables(_example())
    arr = [k for c, _, k in seen if c.startswith("Arrival at each stop")]
    assert arr and all(k.get("sign_col") == 3 for k in arr)


def test_part_of_a_route_from_station_to_station():
    """REQ-PERF-044: a case runs only between two stations; its timetable counts from the departure at «From»."""
    import copy
    import yaml
    from simtool.core import project as pj
    from simtool.performance import batch
    from simtool.performance.track import route_part, stations
    from pathlib import Path
    ex = Path(__file__).resolve().parents[1] / "src" / "simtool" / "examples" / "example_project.yaml"
    p = pj.migrate(yaml.safe_load(ex.read_text(encoding="utf-8")))[0]
    t = p["performance"]["tracks"][0]
    ns = stations(t)
    assert route_part(t)[1] is None and route_part(t, ns[0], ns[-1])[0] is t
    part, label = route_part(t, ns[1], ns[3])
    assert label.startswith(f"{ns[1]} → {ns[3]}") and part["stops"][0][1] == ns[1] and part["stops"][-1][1] == ns[3]
    c = copy.deepcopy(p["performance"]["cases"][0])
    c.update(track=t["id"], from_station=ns[1], to_station=ns[3])
    r = batch.run_case(p, c)
    assert r["sections"][0]["from"] == ns[1] and r["sections"][-1]["to"] == ns[3] and r["case"]["range"] == label
    # timetable: target at a stop = full-route target − (scheduled time at «From» + its dwell)
    full = {s[1]: s[4] for s in t["stops"]}
    i_from = next(i for i, s in enumerate(t["stops"]) if s[1] == ns[1])
    from simtool.performance.track import dwell
    dep = full[ns[1]] + dwell(t, i_from)
    for s in part["stops"][1:]:
        if full[s[1]] is not None:
            assert abs(s[4] - (full[s[1]] - dep)) < 1e-9
    c.update(from_station=ns[3], to_station=ns[1])                # «From» after «To»: not run
    out = batch.run_cases({**p, "performance": {**p["performance"], "cases": [c]}})
    assert "must come before" in out[0]["error"]


def test_revision_codes_changes_and_deletion(tmp_path):
    """REQ-PERF-048: codes --, A0 … Z0, AA0; changes against the previous revision; deleting frees or keeps codes."""
    from simtool.performance import revisions as rv
    assert [rv.code_of(i) for i in (0, 1, 2, 26, 27, 28)] == ["--", "A0", "B0", "Z0", "AA0", "AB0"]
    assert all(rv.code_index(rv.code_of(i)) == i for i in range(60))
    assert rv.next_code([]) == "--" and rv.next_code(["--", "A0", "C0"]) == "D0"
    a = {"cases": {"C-01": {"load": "AW2"}}, "results": {"C-01": {"time_running_s": 100.0}}}
    b = {"cases": {"C-01": {"load": "AW4"}, "C-02": {"load": "AW2"}}, "results": {"C-01": {"time_running_s": 104.5}}}
    ch = rv.changes(a, b)
    groups = {g["group"]: g["items"] for g in ch}
    assert groups["Cases added"] == ["C-02"] and groups["Case C-01 modified"] == ["load: AW2 → AW4"]
    assert "Running time: 100 → 104.5 (Δ +4.5 s)" in groups["Results of C-01"]
    assert rv.changes(None, b)[0]["group"] == "First issue" and rv.same_results(b, b) and not rv.same_results(a, b)
    assert "1 cases added" in rv.summary(ch)
    path = str(tmp_path / "p.yaml")
    revs = []
    for code, snap in (("--", a), ("A0", b), ("B0", a)):
        files = rv.write(path, code, {"pdf": b"%PDF"}, snap)
        prev = rv.load_snapshot(path, revs[-1]["code"]) if revs else None
        revs.append({"code": code, "files": files, "changes": rv.changes(prev, snap)})
    assert (tmp_path / "p_revisions" / "Rev A0" / "SimulationReport_A0.pdf").exists()
    out = rv.delete({"performance": {"revisions": revs}}, path, "A0")        # B0 now compared with --
    assert [r["code"] for r in out] == ["--", "B0"] and out[1]["compared_with"] == "--"
    assert out[1]["changes"][0]["group"] == "No change"
    assert not (tmp_path / "p_revisions" / "Rev A0" / "SimulationReport_A0.pdf").exists()
    assert rv.next_code([r["code"] for r in out]) == "C0"                    # a gap stays
    assert rv.next_code([r["code"] for r in rv.delete({"performance": {"revisions": out}}, path, "B0")]) == "A0"
    import pytest
    with pytest.raises(ValueError, match="Save the project"):
        rv.folder(None)


def test_motor_cycles_and_full_results_exports():
    """REQ-PERF-047 and REQ-PERF-049: one sheet per case; cycles with three columns; results with every quantity."""
    import io
    import openpyxl
    import yaml
    from pathlib import Path
    from simtool.core import project as pj
    from simtool.performance import batch, exports
    ex = Path(__file__).resolve().parents[1] / "src" / "simtool" / "examples" / "example_project.yaml"
    p = pj.migrate(yaml.safe_load(ex.read_text(encoding="utf-8")))[0]
    res = batch.run_cases(p, ["C-01"])
    wb = openpyxl.load_workbook(io.BytesIO(exports.motor_cycles(p, res, "A0")), read_only=True)
    assert wb.sheetnames == ["Cover", "Cases", "C-01"]
    rows = [r for r in wb["C-01"].iter_rows(values_only=True) if r and r[0] is not None]
    head = next(i for i, r in enumerate(rows) if r[0] == "Time [s]")
    assert list(rows[head][:3]) == ["Time [s]", "Speed [rpm]", "Torque [Nm]"]
    torques = [r[2] for r in rows[head + 1:]]
    times = [r[0] for r in rows[head + 1:]]
    assert times[0] == 0 and all(abs(b - a - 2.0) < 1e-9 for a, b in zip(times[:-2], times[1:-1]))   # REQ-PERF-052
    assert max(torques) > 0 > min(torques)                                   # traction and braking
    assert any("A0" in str(c) for r in wb["Cover"].iter_rows(values_only=True) for c in r if c)
    rows = exports.result_rows(res[0])
    assert len(rows[0]) == len(exports.COLUMNS) and rows[0][6] == "standstill"
    assert [r[0] for r in rows[:3]] == [0, 4, 8] and abs(rows[-1][0] - (max(res[0]["t"]) - min(res[0]["t"]))) < 1e-3
    full = exports.result_rows(res[0], None)
    assert len(full) > len(rows) and abs(full[-1][26] - rows[-1][26]) < 1e-3          # same energy at the end
    phases = {r[6] for r in full}
    assert {"traction", "braking", "standstill"} <= phases and {r[6] for r in rows} <= phases
    assert rows[-1][26] > 0 and all(rows[i][26] <= rows[i + 1][26] + 1e-9 for i in range(len(rows) - 1))


def test_revisions_without_a_project_path_go_to_the_user_folder(tmp_path, monkeypatch):
    """REQ-PERF-050: in the browser there is no path of the project file: the revisions go to the user folder."""
    from simtool.performance import revisions as rv
    monkeypatch.setenv("SIMTOOL_USER_DIR", str(tmp_path))
    f = rv.folder("user:My project.yaml")
    assert f == tmp_path / "report_revisions" / "My project"
    files = rv.write("user:My project.yaml", "--", {"pdf": b"%PDF"}, {"cases": {}})
    assert (f / "Rev --" / files["pdf"]).is_file() and rv.load_snapshot("user:My project.yaml", "--") == {"cases": {}}
    assert rv.folder("/x/p.yaml").name == "p_revisions"


def test_full_results_of_a_revision_are_written_in_the_background(tmp_path):
    """REQ-PERF-051: the file appears only when complete; while writing its state is «writing»."""
    import threading
    import time
    from simtool.performance import revisions as rv
    path = str(tmp_path / "p.yaml")
    go = threading.Event()

    def make():
        go.wait(5)
        return b"PK-data"
    rv.write_later(path, "A0", "results", make)
    assert rv.file_state(path, "A0", "results") == "writing"
    assert not (tmp_path / "p_revisions" / "Rev A0" / "SimulationResults_A0.xlsx").exists()
    go.set()
    for _ in range(50):
        if rv.file_state(path, "A0", "results") == "ready":
            break
        time.sleep(0.05)
    assert (tmp_path / "p_revisions" / "Rev A0" / "SimulationResults_A0.xlsx").read_bytes() == b"PK-data"
    rv.write_later(path, "B0", "results", lambda: 1 / 0)
    for _ in range(50):
        if rv.file_state(path, "B0", "results") == "error":
            break
        time.sleep(0.05)
    assert rv.file_state(path, "B0", "results") == "error"


def test_a_revision_writes_only_the_chosen_files(tmp_path, monkeypatch):
    """REQ-PERF-053: the PDF always; the motor cycles and full results only when chosen."""
    import yaml
    from pathlib import Path
    from simtool.app import api as _api
    from simtool.core import project as pj
    monkeypatch.setenv("SIMTOOL_USER_DIR", str(tmp_path))
    ex = Path(__file__).resolve().parents[1] / "src" / "simtool" / "examples" / "example_project.yaml"
    p = pj.migrate(yaml.safe_load(ex.read_text(encoding="utf-8")))[0]
    path = str(tmp_path / "p.yaml")
    r = _api.perf_revision_create(p, path, ["C-01"], {"thermal": False, "diagram": False}, None, "pdf only")
    assert set(r["revisions"][-1]["files"]) == {"pdf"}
    p["performance"]["revisions"] = r["revisions"]
    r = _api.perf_revision_create(p, path, ["C-01"], {"thermal": False, "diagram": False}, None, "", ["cycles"])
    assert set(r["revisions"][-1]["files"]) == {"pdf", "cycles"} and r["code"] == "A0"
    assert sorted(f.name for f in (tmp_path / "p_revisions").rglob("*.xlsx")) == ["MotorCycles_A0.xlsx"]


def test_one_folder_per_revision_and_older_flat_files(tmp_path):
    """REQ-PERF-054: «Rev <code>» folders; files of older revisions in the folder itself are still found."""
    from simtool.performance import revisions as rv
    path = str(tmp_path / "p.yaml")
    rv.write(path, "--", {"pdf": b"%PDF"}, {"cases": {}})
    assert (tmp_path / "p_revisions" / "Rev --" / "SimulationReport_--.pdf").is_file()
    (tmp_path / "p_revisions" / "SimulationReport_Z0.pdf").write_bytes(b"old")
    assert rv.file_path(path, "Z0", "pdf").read_bytes() == b"old" and rv.file_state(path, "Z0", "pdf") == "ready"
    rv.delete({"performance": {"revisions": [{"code": "--"}]}}, path, "--")
    assert not (tmp_path / "p_revisions" / "Rev --").exists()


def test_multiple_traction_static_and_simulation():
    """REQ-PERF-056: n vehicles coupled: effort, mass and the whole running resistance n times, so the motion is that
    of one vehicle and the line quantities are those of the train; traction above 1 p.u. is refused."""
    from simtool.app import api
    from simtool.performance import batch
    p = api.load_example("example_project.yaml")["project"]
    q = {"id": "X", "type": "acc_at_speed", "limit": 0.1, "load": "AW2", "mode": "normal", "gradient_permil": 20,
         "traction_fraction": 1.0, "v_kmh": 40}
    a1 = evaluate(p, q)["value"]
    assert evaluate(p, {**q, "vehicles": 2})["value"] == pytest.approx(a1)
    assert "between 0 and 1" in evaluate(p, {**q, "traction_fraction": 2})["error"]
    assert "whole number" in evaluate(p, {**q, "vehicles": 1.5})["error"]
    c = {**p["performance"]["cases"][0], "I_catenary_max_A": 0}
    r1, r2 = batch.run_case(p, c), batch.run_case(p, {**c, "vehicles": 2})
    s1, s2 = r1["summary"], r2["summary"]
    assert s2["time_total_s"] == pytest.approx(s1["time_total_s"])
    assert np.allclose(r2["v_kmh"], r1["v_kmh"])
    for k in ("E_line_net_kWh", "I_line_max_A", "mass_t", "F_rms_kN"):
        assert s2[k] == pytest.approx(2 * s1[k])
    assert s2["I_pantograph_max_A"] == pytest.approx(s1["I_pantograph_max_A"])
    assert np.allclose(r2["F_trac"], 2 * r1["F_trac"]) and r2["case"]["vehicles"] == 2
    assert r2["drive"]["n_traction"] == 2 * r1["drive"]["n_traction"]
    # the catenary limit is of the train: 2 vehicles under a train limit of 2·I behave as 1 vehicle under I
    I = 0.6 * s1["I_line_max_A"]
    ra = batch.run_case(p, {**c, "I_catenary_max_A": I})
    rb = batch.run_case(p, {**c, "I_catenary_max_A": 2 * I, "vehicles": 2})
    assert rb["summary"]["time_total_s"] == pytest.approx(ra["summary"]["time_total_s"])
    assert rb["summary"]["I_line_max_A"] == pytest.approx(2 * ra["summary"]["I_line_max_A"])
    with pytest.raises(ValueError, match="whole number"):
        batch.run_case(p, {**c, "vehicles": 0})


def test_effort_curves_limited_by_line_current():
    """REQ-PERF-062: F ≤ (I·U − P_aux)·η / v per voltage; lower voltage, less effort at speed; requirements marked."""
    from simtool.app import api
    from simtool.performance import curves
    p = api.load_example("example_project.yaml")["project"]
    cap = capability(p, "AW2", "normal")
    v = np.linspace(1, cap.v_max, 50)
    I = 0.3 * float(np.max(cap.traction(v) * v)) / cap.eta_traction / 750
    p["performance"]["curves"] = {"I_catenary_max_A": I, "aux_P_kW": 50, "vehicles": 1, "voltages": "900, 600"}
    cv = curves.compute(p, cap, "AW2", "normal")
    assert cv["voltages"] == [600.0, 900.0]
    I_v = curves.current_limit(cap, curves.settings(p))
    F600 = curves.limited_traction(cap, v, 600, I_v, 50e3)
    expected = np.minimum(cap.traction(v), (I_v * 600 - 50e3) * cap.eta_traction / v)
    assert np.allclose(F600, expected)
    assert np.all(F600 <= curves.limited_traction(cap, v, 900, I_v, 50e3) + 1e-9)
    assert cv["rows"][0]["limit_from_kmh"] is not None and cv["rows"][0]["limit_from_kmh"] < cv["rows"][1]["limit_from_kmh"]
    # two vehicles under twice the train limit: same limit per vehicle, efforts of the train doubled
    p["performance"]["curves"].update(vehicles=2, I_catenary_max_A=2 * I)
    cv2 = curves.compute(p, cap, "AW2", "normal")
    assert np.allclose(cv2["limited"][600.0], 2 * cv["limited"][600.0])
    # acceleration requirements of the load and mode are marked, grouped by gradient and traction
    p["performance"]["requirements"] = [
        {"id": "A", "type": "acc_initial", "limit": 1.0, "load": "AW2", "mode": "normal", "gradient_permil": 0},
        {"id": "B", "type": "acc_at_speed", "limit": 0.3, "load": "AW2", "mode": "normal", "gradient_permil": 30, "v_kmh": 50},
        {"id": "C", "type": "acc_initial", "limit": 1.0, "load": "AW3", "mode": "normal"}]
    g = curves.requirement_points(p, "AW2", "normal")
    assert g == {(0.0, 1.0): [(0.0, 1.0, "A")], (30.0, 1.0): [(50.0, 0.3, "B")]}
    r = api.perf_curves(p, "AW2", "normal")
    assert len(r["figures"]) == 3 and r["summary"]["vehicles"] == 2
    with pytest.raises(api.UserError, match="not a number"):
        api.perf_curves({**p, "performance": {**p["performance"], "curves": {"voltages": "abc"}}}, "AW2", "normal")


# ------------------------------------------------------------------------------------------ towed load (REQ-PERF-064)
def _towed(p, A=0.0, B=0.0, C=0.0):
    p["vehicle"]["towed_davis"] = {"A_N_per_kN": A, "B_N_per_kN_per_kmh": B, "C_N_per_kN_per_kmh2": C}
    return p


def test_towed_load_masses_and_gradient(simple):
    """REQ-PERF-064: 50 kN on a 50 t vehicle; the towed static mass acts on the gradient, the dynamic one on the inertia."""
    p = _towed(simple())
    q = {"type": "acc_initial", "load": "AW0", "limit": 0}
    assert evaluate(p, q)["value"] == pytest.approx(1.0)                               # no towed load: unchanged
    assert evaluate(p, {**q, "towed_static_t": 50})["value"] == pytest.approx(50e3 / 100e3)
    r = evaluate(p, {**q, "towed_static_t": 50, "towed_dynamic_t": 55})
    assert r["value"] == pytest.approx(50e3 / 105e3)                                   # empty dynamic = static above
    r = evaluate(p, {**q, "towed_static_t": 50, "towed_dynamic_t": 55, "gradient_permil": 20})
    assert r["value"] == pytest.approx((50e3 - 100e3 * G * 0.02) / 105e3)


def test_towed_load_own_davis_multiplied_by_the_weight(simple):
    p = _towed(simple(), A=2.0, B=0.1, C=0.001)
    cap = capability(p, "AW0", towed_static_t=50, towed_dynamic_t=50)
    w = 50e3 * G / 1e3                                  # weight of the towed load, kN
    v = 20.0                                            # m/s = 72 km/h
    assert cap.resistance(v) == pytest.approx(w * (2.0 + 0.1 * 72 + 0.001 * 72 ** 2))
    # the locomotive keeps its own Davis (kN); both add up
    p["vehicle"]["davis"]["A_kN"] = 1.5
    cap = capability(p, "AW0", towed_static_t=50)
    assert cap.resistance(0.0) == pytest.approx(1.5e3 + 2.0 * w)
    # same constants whatever the tonnes: double the load, double the resistance (they multiply the weight)
    assert capability(p, "AW0", towed_static_t=100).resistance(0.0) - 1.5e3 == pytest.approx(4.0 * w)
    # the towed load adds no adhesion
    assert capability(p, "AW0", towed_static_t=100).drives_tr[0][1] == capability(p, "AW0").drives_tr[0][1]


def test_towed_load_shared_by_vehicles_in_multiple_traction(simple):
    """Two vehicles pull the whole load once: 2·50 kN on 2·50 t + 100 t = one vehicle on 50 t + 50 t."""
    p = _towed(simple(), A=2.0)
    q = {"type": "acc_initial", "load": "AW0", "limit": 0}
    a1 = evaluate(p, {**q, "towed_static_t": 50})["value"]
    a2 = evaluate(p, {**q, "towed_static_t": 100, "vehicles": 2})["value"]
    assert a2 == pytest.approx(a1) == pytest.approx((50e3 - 2.0 * 50e3 * G / 1e3) / 100e3)
    cap = capability(p, "AW0", vehicles=2, towed_static_t=100, towed_dynamic_t=110)
    assert 2 * cap.m == pytest.approx(2 * 50e3 + 100e3) and 2 * cap.m_eq == pytest.approx(2 * 50e3 + 110e3)
    assert 2 * cap.resistance(0.0) == pytest.approx(2.0 * 100e3 * G / 1e3)            # resistance of the load once


def test_towed_load_errors(simple):
    p = simple()
    q = {"type": "acc_initial", "load": "AW0", "limit": 0}
    assert "running resistance is not defined" in evaluate(p, {**q, "towed_static_t": 50})["error"]
    p = _towed(p)
    assert "0 or more" in evaluate(p, {**q, "towed_static_t": -1})["error"]
    assert "not a number" in evaluate(p, {**q, "towed_static_t": "abc"})["error"]
    assert "cannot be lower" in evaluate(p, {**q, "towed_static_t": 50, "towed_dynamic_t": 40})["error"]
    assert evaluate(p, {**q, "towed_static_t": 0})["value"] == pytest.approx(1.0)


def test_towed_load_in_the_simulation(simple):
    """Constant 50 kN on 50 t + 50 t towed (static = dynamic): a = 0.5 m/s², v = sqrt(2·a·x)."""
    p = _towed(simple())
    res = simulate(capability(p, "AW0", towed_static_t=50), flat(), FAST)
    assert np.interp(100.0, res["x"], res["v_kmh"]) == pytest.approx(10.0 * 3.6, rel=0.02)
    s = res["summary"]
    assert s["mass_t"] == pytest.approx(100.0) and s["towed_static_t"] == pytest.approx(50.0)
    assert s["towed_dynamic_t"] == pytest.approx(50.0)


def test_towed_load_in_the_cases(simple):
    """Case fields: towed masses are validated, shown in the summary and shared by the vehicles of the train."""
    from simtool.performance import batch
    from simtool.performance.run import case_settings
    p = _towed(simple(), A=2.0)
    p["performance"]["tracks"] = [{**flat(), "id": "T1"}]
    c = {"id": "C-T", "name": "towed", "track": "T1", "load": "AW0", "mode": "normal", **FAST}
    r0 = batch.run_case(p, c)
    r1 = batch.run_case(p, {**c, "towed_static_t": 50})
    r2 = batch.run_case(p, {**c, "towed_static_t": 100, "towed_dynamic_t": 100, "vehicles": 2})
    assert r1["summary"]["time_total_s"] > r0["summary"]["time_total_s"]
    assert r1["case"]["towed_static_t"] == 50 and r1["summary"]["mass_t"] == pytest.approx(100.0)
    assert r2["summary"]["mass_t"] == pytest.approx(2 * 50 + 100)                   # whole train
    assert r2["summary"]["time_total_s"] == pytest.approx(r1["summary"]["time_total_s"], rel=1e-6)
    assert np.allclose(r2["F_trac"], 2 * r1["F_trac"])
    with pytest.raises(ValueError, match="cannot be lower"):
        case_settings({**c, "towed_static_t": 50, "towed_dynamic_t": 10})
    with pytest.raises(ValueError, match="not a number"):
        case_settings({**c, "towed_static_t": "x"})


def test_towed_load_in_the_effort_curves(simple):
    from simtool.app import api
    p = _towed(simple(), A=2.0)
    p["performance"]["curves"] = {"vehicles": 1, "towed_static_t": 50, "towed_dynamic_t": 55}
    r = api.perf_curves(p, "AW0", None)
    assert r["summary"]["mass_t"] == pytest.approx(100.0)
    assert r["summary"]["a0"] == pytest.approx((50e3 - 2.0 * 50e3 * G / 1e3) / 105e3, abs=0.01)


def _example_project():
    import yaml
    from pathlib import Path
    from simtool.core import project as pj
    ex = Path(__file__).resolve().parents[1] / "src" / "simtool" / "examples" / "example_project.yaml"
    return pj.migrate(yaml.safe_load(ex.read_text(encoding="utf-8")))[0]


def test_the_draft_report_is_marked_and_stores_nothing(tmp_path, monkeypatch):
    """REQ-PERF-069: the preview is the same PDF with «DRAFT» on its pages and no revision; nothing is written."""
    from simtool.app import api as _api
    monkeypatch.setenv("SIMTOOL_USER_DIR", str(tmp_path))
    p = _example_project()
    pdf = _api.perf_pdf(p, ["C-01"], {"thermal": False, "diagram": False}, None, draft=True)
    assert pdf[:4] == b"%PDF"
    assert list(tmp_path.rglob("*.pdf")) == [] and not p["performance"].get("revisions")
    plain = _api.perf_pdf(p, ["C-01"], {"thermal": False, "diagram": False}, None)
    assert len(pdf) > len(plain)                  # the watermark and the footer text on every page


def test_notes_go_to_the_report_and_the_excel(tmp_path, monkeypatch):
    """REQ-PERF-070: notes of requirements and cases are listed in the PDF and the Excel export."""
    import io
    import openpyxl
    from simtool.app import api as _api
    from simtool.core.pdfreport import PdfReport
    monkeypatch.setenv("SIMTOOL_USER_DIR", str(tmp_path))
    p = _example_project()
    p["performance"]["requirements"][0]["notes"] = "Customer specification, rev. B"
    p["performance"]["cases"] = p["performance"]["cases"][:1]
    p["performance"]["cases"][0]["notes"] = "Worst case of the line"
    seen = []
    orig = PdfReport.table
    monkeypatch.setattr(PdfReport, "table", lambda self, cols, rows, cap, *a, **k: (seen.append((cols, rows)), orig(self, cols, rows, cap, *a, **k))[1])
    _api.perf_pdf(p, None, {"thermal": False, "diagram": False}, None)
    assert (["Id", "Notes"], [[p["performance"]["requirements"][0]["id"], "Customer specification, rev. B"]]) in seen
    assert (["Case", "Notes"], [[p["performance"]["cases"][0]["id"], "Worst case of the line"]]) in seen
    wb = openpyxl.load_workbook(io.BytesIO(_api.perf_export(p)))
    text = " ".join(str(c.value) for ws in wb.worksheets for row in ws.iter_rows() for c in row if c.value is not None)
    assert "Customer specification, rev. B" in text and "Worst case of the line" in text


def test_compare_with_a_revision(tmp_path, monkeypatch):
    """REQ-PERF-071: the key results then and now with their difference, and what changed in the data."""
    from simtool.app import api as _api
    monkeypatch.setenv("SIMTOOL_USER_DIR", str(tmp_path))
    p = _example_project()
    path = str(tmp_path / "p.simtool")
    r = _api.perf_revision_create(p, path, ["C-01"], {"thermal": False, "diagram": False}, None, "base")
    p["performance"]["revisions"] = r["revisions"]
    same = _api.perf_compare_revision(p, path, r["code"])
    assert same["cases"] == ["C-01"] and all(x["diff"] in (None, 0) or abs(x["diff"]) < 1e-9 for x in same["rows"])
    c = next(x for x in p["performance"]["cases"] if x["id"] == "C-01")
    c["load"] = "AW3" if c.get("load") != "AW3" else "AW0"
    other = _api.perf_compare_revision(p, path, r["code"])
    t = next(x for x in other["rows"] if x["key"] == "E_line_net_kWh")
    assert t["then"] is not None and t["now"] is not None and abs(t["diff"]) > 0
    assert any(g["items"] for g in other["changes"])


def test_only_the_cases_that_changed_are_simulated_again(monkeypatch):
    """REQ-PERF-072: unchanged cases are reused; a change of a case, its route or the vehicle runs it again; a
    change of a name or a note does not; «fresh» runs everything."""
    import copy
    from simtool.app import api
    from simtool.performance import batch
    p = _example_project()
    ids = [c["id"] for c in p["performance"]["cases"][:2]]
    calls = []
    real = batch.run_case
    monkeypatch.setattr(batch, "run_case", lambda project, case: calls.append(case["id"]) or real(project, case))
    first = api.perf_run(p, ids)
    assert calls == ids and first["run"] == 2 and first["reused"] == 0
    calls.clear()
    again = api.perf_run(p, ids)
    assert calls == [] and again["reused"] == 2
    assert [c["E_line_net_kWh"] for c in again["cases"]] == [c["E_line_net_kWh"] for c in first["cases"]]
    q = copy.deepcopy(p)
    q["performance"]["cases"][0]["name"] = "Renamed"
    q["performance"]["cases"][0]["notes"] = "a note"
    r = api.perf_run(q, ids)
    assert calls == [] and r["cases"][0]["name"] == "Renamed"
    q["performance"]["cases"][1]["vehicles"] = 2
    api.perf_run(q, ids)
    assert calls == [ids[1]]
    calls.clear()
    q["vehicle"]["davis"]["A_kN"] = float(q["vehicle"]["davis"]["A_kN"]) + 0.5
    api.perf_run(q, ids)
    assert calls == ids
    calls.clear()
    api.perf_run(q, ids, fresh=True)
    assert calls == ids


def test_powerpoint_summary_is_a_valid_deck():
    """REQ-PERF-073: title, key results, static requirements (pass/fail in colours), plots; well-formed parts."""
    import io
    import zipfile
    from xml.etree import ElementTree as ET
    from simtool.app import api
    from simtool.core.pptx import png_size
    p = _example_project()
    b = api.perf_pptx(p)
    z = zipfile.ZipFile(io.BytesIO(b))
    names = z.namelist()
    for n in names:
        if n.endswith((".xml", ".rels")):
            ET.fromstring(z.read(n))                       # every part is well-formed XML
    slides = sorted(n for n in names if n.startswith("ppt/slides/slide"))
    assert len(slides) >= 6 and "ppt/presentation.xml" in names and "[Content_Types].xml" in names
    text = " ".join(z.read(n).decode() for n in slides)
    assert "Key results of the cases" in text and "Static requirements" in text and "Energy per case" in text
    assert p["performance"]["cases"][0]["id"] in text and "<a:tbl>" in text and "B42318" in text   # a failed requirement in red
    pics = [n for n in names if n.startswith("ppt/media/")]
    assert pics and all(png_size(z.read(n))[0] > 500 for n in pics)
    ct = z.read("[Content_Types].xml").decode()
    assert all(f"/{s}" in ct for s in slides)
    try:
        from pptx import Presentation                     # optional: read back with python-pptx when installed
    except ImportError:
        return
    assert len(Presentation(io.BytesIO(b)).slides) == len(slides)


def test_sweep_values_and_apply_leave_the_project_unchanged():
    """REQ-PERF-074: values evenly spaced, applied to a copy only."""
    import copy
    from simtool.app import api
    from simtool.performance import sweep
    assert sweep.values(80, 120, 5) == [80.0, 90.0, 100.0, 110.0, 120.0]
    with pytest.raises(ValueError):
        sweep.values(1, 2, sweep.MAX_VALUES + 1)
    with pytest.raises(ValueError):
        sweep.values(3, 3, 4)
    p = api.load_example("example_project.yaml")["project"]
    before = copy.deepcopy(p)
    q = sweep.apply(p, "mass_pct", 110)
    ax0 = next(iter(p["vehicle"]["axles"].values()))
    ax1 = next(iter(q["vehicle"]["axles"].values()))
    for lc, m in ax0["mass_t"].items():
        assert ax1["mass_t"][lc] == pytest.approx(1.1 * m)
    q = sweep.apply(p, "case:U_traction_V", 1400)
    assert all(c["U_traction_V"] == 1400 for c in q["performance"]["cases"])
    ids = {x["id"] for x in sweep.parameters(p)}
    comp = next(i for i in ids if i.startswith("component:"))
    q = sweep.apply(p, comp, 0.5)
    typ, key = comp.split(":")[1:]
    assert all(n["params"][key] == 0.5 for n in q["architecture"]["nodes"] if n["type"] == typ)
    with pytest.raises(ValueError):
        sweep.apply(p, "nonsense", 1)
    assert p == before


def test_sweep_of_the_mass_raises_the_energy():
    """REQ-PERF-074: a heavier train needs more energy on the same route; one line per case and value."""
    from simtool.app import api
    from simtool.performance import sweep
    p = api.load_example("example_project.yaml")["project"]
    cid = p["performance"]["cases"][0]["id"]
    r = sweep.run(p, "mass_pct", 80, 120, 3, ids=[cid], thermal=False)
    assert r["values"] == [80.0, 100.0, 120.0]
    e = r["cases"][0]["metrics"]["E_line_net_kWh"]
    assert len(e) == 3 and e[0] < e[1] < e[2]
    fig = sweep.figure(r, "Mass (%)", 100.0)
    assert fig.axes


def test_speed_limit_is_one_continuous_line():
    """REQ-PERF-093: sections joined by vertical steps, in order."""
    from simtool.performance.plots import speed_limit_line
    x, v = speed_limit_line([[300, 600, 40], [0, 300, 60], [600, 900, 80]])
    assert x.tolist() == [0, 300, 300, 600, 600, 900] and v.tolist() == [60, 60, 40, 40, 80, 80]
