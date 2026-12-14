"""Stopping distances (REQ-PERF-076/077, EN 14531-1)."""
import math

import pytest

from simtool.app import api
from simtool.performance import batch, static as st
from simtool.vehicle.model import KMH, capability


def _p():
    return api.load_example("example_project.yaml")["project"]


class _Const:
    """A vehicle with a constant friction brake and no resistance: analytical stopping distance."""
    m_eq = 40000.0

    def grade_force(self, g):
        return 0.0

    def resistance(self, v):
        import numpy as np
        return np.zeros_like(np.asarray(v, float)) if hasattr(v, "__len__") else 0.0

    def friction_capacity(self, E):
        import numpy as np
        return np.full_like(np.asarray(E, float), 40000.0)

    def electric_brake(self, v):
        import numpy as np
        return np.zeros_like(np.asarray(v, float))


def test_analytical_constant_deceleration():
    v0 = 80 / KMH
    r = st.stopping(_Const(), v0, 0, "emergency", 0.5, 1.0)
    # 1 m/s²: s = v0·t_e + v0²/(2·b)
    assert r["distance_m"] == pytest.approx(v0 * 1.0 + v0 ** 2 / 2, rel=1e-3)
    assert r["time_s"] == pytest.approx(1.0 + v0, rel=1e-3)
    s = st.stopping(_Const(), v0, 0, "service", 0, 0, 0.5)              # service brake capped at 0.5 m/s²
    assert s["distance_m"] == pytest.approx(v0 ** 2 / 1.0, rel=1e-3)


def test_requirement_type_and_downhill_is_longer():
    p = _p()
    q = {"id": "S1", "type": "stopping_distance", "name": "x", "limit": 400, "load": "AW3", "mode": "normal",
         "v_kmh": 80, "brake": "emergency", "t_a_s": 0.5, "t_b_s": 1.5, "gradient_permil": 0}
    a = st.evaluate(p, q)
    b = st.evaluate(p, {**q, "gradient_permil": -40})
    assert a["pass"] and a["unit"] == "m" and b["value"] > a["value"] and a["detail"]["t_e_s"] == 1.25
    assert "needs its service deceleration" in st.evaluate(p, {**q, "brake": "service"})["error"]


def test_failed_friction_brake_in_a_mode_is_longer():
    p = _p()
    fr = [n["id"] for n in p["architecture"]["nodes"] if n["type"] == "friction_brake"]
    p["vehicle"]["modes"].append({"id": "fb_out", "name": "One friction brake out", "failed": fr[:1]})
    tb = st.stopping_table(p, "AW3", 0, "emergency", 0.5, 1.5, None, [40, 80], [None, 120])
    rows = {r["mode"]: r for r in tb["rows"]}
    assert rows["fb_out"]["cells"][1]["distance_m"] > rows["normal"]["cells"][1]["distance_m"]
    assert any(c.get("over") for r in tb["rows"] for c in r["cells"])


def test_api_and_report():
    p = _p()
    p["performance"]["stopping"] = {"speeds": "40, 80", "limits": "-, 200", "brake": "emergency", "t_a_s": 0.5, "t_b_s": 1.5}
    out = api.perf_stopping(p)
    assert len(out["rows"][0]["cells"]) == 2 and out["limits"] == [None, 200]
    p["performance"]["cases"] = p["performance"]["cases"][:1]
    assert batch.pdf_report(p, batch.run_cases(p))[:4] == b"%PDF"


def test_stopping_distance_shorter_on_dynamic_mass():
    """REQ-VEH-096: with adhesion on the dynamic mass the friction brake can use more adhesion, never less."""
    p = _p()
    load = p["vehicle"]["load_cases"][0]
    p["vehicle"]["adhesion"]["brake"] = 0.05                 # adhesion-limited brake
    for a in p["vehicle"]["axles"].values():
        a["rotating_mass_t"] = 1.0
    p["vehicle"]["adhesion"]["mass"] = "static"
    d_static = st.stopping(capability(p, load), 60 / KMH, 0, "emergency")["distance_m"]
    p["vehicle"]["adhesion"]["mass"] = "dynamic"
    d_dyn = st.stopping(capability(p, load), 60 / KMH, 0, "emergency")["distance_m"]
    assert d_dyn < d_static
