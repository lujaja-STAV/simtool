"""Running resistance formulas (REQ-VEH-098): Davis or extended, curve term instead of Röckl, never both."""
import copy

import numpy as np
import pytest

from simtool.vehicle import capability
from simtool.vehicle import resistance as R

G = 9.81
EXT = {"C_kN": 0.3, "C0": 0.0015, "C1_per_kmh": 2.5e-6, "C2_kN_per_kmh2": 0.0004, "C3_per_kmh2": 1e-7,
       "vo_kmh": 15.0, "Kb_m": 0.65, "curve": "kb"}


def direct(p, m_kg, v_kmh, r=None):
    """The formula exactly as the author wrote it, in kN (m·g in kN)."""
    w = m_kg * G / 1e3
    v, v0 = np.asarray(v_kmh, float), p["vo_kmh"]
    out = (p["C_kN"] + p["C0"] * w + p["C1_per_kmh"] * w * v + p["C2_kN_per_kmh2"] * (v + v0) ** 2
           + p["C3_per_kmh2"] * w * (v + v0) ** 2)
    return out + (p["Kb_m"] / r * w if r else 0.0)


def extended(p, **kw):
    p["vehicle"]["running_resistance"] = {"formula": "extended", "extended": {**EXT, **kw}}
    return p


def test_davis_is_the_default_and_unchanged(simple):
    p = simple()
    p["vehicle"]["davis"] = {"A_kN": 1.2, "B_kN_per_kmh": 0.01, "C_kN_per_kmh2": 0.00045}
    assert "running_resistance" not in p["vehicle"]          # existing projects: no choice stored, Davis
    cap = capability(p, "AW0")
    assert (cap.A, cap.B, cap.C) == pytest.approx((1200, 10, 0.45))
    assert cap.curve_kb is None
    assert cap.resistance(100 / 3.6) == pytest.approx(1200 + 1000 + 4500)


def test_extended_expansion_matches_the_formula():
    veh = {"running_resistance": {"formula": "extended", "extended": dict(EXT)}}
    m = 123_000.0
    A, B, C, kb = R.coefficients(veh, m)
    v = np.array([0, 20, 57.5, 100, 160])
    assert (A + B * v + C * v ** 2) / 1e3 == pytest.approx(direct(EXT, m, v), rel=1e-12)
    assert kb == 0.65


def test_extended_example_values_of_the_author():
    """C = 0, C0 = 0.0015, C1 = 2.5e-6, C2 = 0.0004, C3 = 0, v0 = 0, Kb = 0 are the generic defaults."""
    veh = {"running_resistance": {"formula": "extended"}}
    A, B, C, kb = R.coefficients(veh, 40_000)
    w = 40 * G
    assert (A, B, C) == pytest.approx((1.5 * w, 2.5e-3 * w, 0.4))
    assert kb == 0.0


def test_capability_uses_the_formula_with_the_static_mass(simple):
    p = extended(simple(rot_t=4))                               # rotating mass must not count in m·g
    cap = capability(p, "AW0")
    for v in (0, 30, 90):
        assert cap.resistance(v / 3.6) == pytest.approx(direct(EXT, 50e3, v) * 1e3)


def test_curve_term_replaces_rockl_never_both(simple):
    p = simple()
    rockl = float(capability(p, "AW0").curve_force(400))
    assert rockl == pytest.approx(50e3 * G * 650 / (400 - 55) / 1000)
    extended(p)
    cap = capability(p, "AW0")
    assert float(cap.curve_force(400)) == pytest.approx(50e3 * G * 0.65 / 400)       # only Kb/r
    assert float(cap.curve_force(0)) == 0.0                                          # straight track
    extended(p, Kb_m=0.0)
    assert float(capability(p, "AW0").curve_force(400)) == 0.0                       # Kb = 0: no curve force
    extended(p, curve="rockl")
    assert float(capability(p, "AW0").curve_force(400)) == pytest.approx(rockl)      # Röckl kept, Kb ignored


def test_towed_load_and_extended_formula(simple):
    p = extended(simple())
    p["vehicle"]["towed_davis"] = {"A_N_per_kN": 1.0, "B_N_per_kN_per_kmh": 0.0, "C_N_per_kN_per_kmh2": 0.0}
    cap = capability(p, "AW0", towed_static_t=20)
    own = direct(EXT, 50e3, 0) * 1e3                            # the formula on the vehicle's own weight
    assert cap.resistance(0) == pytest.approx(own + 20 * G)
    assert float(cap.curve_force(400)) == pytest.approx(70e3 * G * 0.65 / 400)       # whole static mass, as Röckl


def test_values_of_the_other_formula_are_kept(simple):
    p = extended(simple())
    p["vehicle"]["davis"] = {"A_kN": 2.0, "B_kN_per_kmh": 0.0, "C_kN_per_kmh2": 0.0}
    p["vehicle"]["running_resistance"]["formula"] = "davis"
    assert capability(p, "AW0").resistance(10) == pytest.approx(2000)
    assert p["vehicle"]["running_resistance"]["extended"]["C0"] == EXT["C0"]


def test_unknown_formula_and_bad_values_are_reported(simple):
    p = simple()
    p["vehicle"]["running_resistance"] = {"formula": "nope"}
    with pytest.raises(ValueError, match="Unknown running resistance formula"):
        capability(p, "AW0")
    extended(p, C0="abc")
    with pytest.raises(ValueError, match="C0 must be a number"):
        capability(p, "AW0")


def test_simulation_same_as_the_equivalent_davis(simple):
    from simtool.performance import simulate
    from simtool.performance.track import validate
    tr = validate({"name": "flat", "gradients": [], "curves": [], "speed_limits": [[0, 2000, 72]],
                   "stops": [[0, "A", "station", None, None], [2000, "B", "station", None, None]],
                   "settings": {"station_dwell_s": 20, "traffic_light_dwell_s": 5, "terminal_dwell_s": 100}})
    case = {"jerk_mps3": 1e4, "a_max_mps2": 10, "decel_mps2": 1.0, "aux_P_kW": 0, "dx_m": 0.5,
            "U_traction_V": 1000, "U_regen_V": 1000, "U_rheostatic_V": 1000}
    p = extended(simple(F_motor_kN=8), Kb_m=0.0)
    A, B, C, _ = R.coefficients(p["vehicle"], 50e3)
    q = copy.deepcopy(p)
    q["vehicle"].pop("running_resistance")
    q["vehicle"]["davis"] = {"A_kN": A / 1e3, "B_kN_per_kmh": B / 1e3, "C_kN_per_kmh2": C / 1e3}
    a = simulate(capability(p, "AW0"), tr, case)["summary"]
    b = simulate(capability(q, "AW0"), tr, case)["summary"]
    assert a["time_running_s"] == pytest.approx(b["time_running_s"], rel=1e-9)
    assert a["time_running_s"] > simulate(capability(simple(F_motor_kN=8), "AW0"), tr, case)["summary"]["time_running_s"]


def test_sweep_scales_the_active_formula(simple):
    from simtool.performance.sweep import apply
    p = extended(simple())
    q = apply(p, "davis_pct", 150)
    e = q["vehicle"]["running_resistance"]["extended"]
    assert e["C0"] == pytest.approx(1.5 * EXT["C0"]) and e["C2_kN_per_kmh2"] == pytest.approx(1.5 * EXT["C2_kN_per_kmh2"])
    assert e["vo_kmh"] == EXT["vo_kmh"] and e["Kb_m"] == EXT["Kb_m"]          # wind and curve term not scaled
    assert p["vehicle"]["running_resistance"]["extended"]["C0"] == EXT["C0"]  # the project is never changed


def test_case_key_follows_the_formula(simple):
    from simtool.performance.batch import case_key
    p = simple()
    k = case_key(p, {"id": "c1"})
    extended(p)
    assert case_key(p, {"id": "c1"}) != k


def test_catalogue_and_vehicle_info(simple):
    from simtool.app import api
    ids = [f["id"] for f in api.library()["resistance_formulas"]]
    assert ids[:2] == ["davis", "extended"]
    ext = next(f for f in api.library()["resistance_formulas"] if f["id"] == "extended")
    assert [x["key"] for x in ext["fields"]] == ["C_kN", "C0", "C1_per_kmh", "C2_kN_per_kmh2", "C3_per_kmh2",
                                                  "vo_kmh", "Kb_m"]
    assert "frac" in ext["html"] and ext["choices"]["curve"][0][0] == "kb"
    p = extended(simple())
    info = api.vehicle_info(p)
    x = info["resistance"]["loads"]["AW0"]
    assert x["R_ref_kN"] == pytest.approx(float(direct(EXT, 50e3, 100)), rel=1e-6)
    assert info["resistance"]["curve"] == "kb"


def test_report_describes_the_formula():
    veh = {"running_resistance": {"formula": "extended", "extended": dict(EXT)}}
    d = R.describe(veh)
    assert d.startswith("Extended") and "C0 = 0.0015" in d and "Kb = 0.65 m" in d and "curves: Kb/r" in d
    assert R.describe({"davis": {"A_kN": 1, "B_kN_per_kmh": 0.01, "C_kN_per_kmh2": 0.0004}}).startswith("Davis: R = A")
