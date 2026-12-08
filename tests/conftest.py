"""Shared fixtures: a minimal vehicle whose behaviour has analytical solutions."""
import copy

import pytest

from simtool.core.library import defaults
from simtool.core.project import empty_project, normalize


def simple_project(F_motor_kN=25.0, P_motor_kW=1e6, v_max_kmh=80.0, rot_t=0.0, mu=1.0, n_motors=2, chopper=True,
                   axle_t=25.0, two_inverters=True):
    """One car, one bogie, two axles of `axle_t` each; one motor per axle; no losses, no running resistance.

    Wheel diameter 1 m and gear ratio 1, so the effort of a motor is F = 2·T."""
    p = empty_project("test")
    v = p["vehicle"]
    v["layout"] = {"cars": [{"name": "Car 1", "bogies": [2]}]}
    v["load_cases"] = ["AW0"]
    v["axles"] = {"1.1.1": {"mass_t": {"AW0": axle_t}, "rotating_mass_t": rot_t / 2},
                  "1.1.2": {"mass_t": {"AW0": axle_t}, "rotating_mass_t": rot_t / 2}}
    v["davis"] = {"A_kN": 0, "B_kN_per_kmh": 0, "C_kN_per_kmh2": 0}
    v["adhesion"] = {"traction": mu, "brake": mu}
    v["modes"] = [{"id": "normal", "name": "Normal", "failed": []},
                  {"id": "inv1_out", "name": "Converter 1 out", "failed": ["inv1"]},
                  {"id": "no_line", "name": "Pantograph out", "failed": ["pt"]}]
    n_max = v_max_kmh / 3.6 / 0.5 * 60 / (2 * 3.141592653589793)
    T = F_motor_kN * 1e3 / 2
    nodes, links = [], []

    def node(i, t, **params):
        nodes.append({"id": i, "type": t, "name": i, "x": 0, "y": 0, "params": {**defaults(t), **params}})

    def link(a, pa, b, pb):
        links.append({"id": f"l{len(links)}", "from": {"node": a, "port": pa}, "to": {"node": b, "port": pb}})

    node("pt", "pantograph", I_max_A=1e6, U_line_V=1000)
    node("dc", "dc_link")
    link("pt", "out", "dc", "a")
    node("inv1", "traction_inverter", P_kW=0, efficiency=1.0)
    link("dc", "b", "inv1", "dc")
    if two_inverters:
        node("inv2", "traction_inverter", P_kW=0, efficiency=1.0)
        link("dc", "b", "inv2", "dc")
    for k in range(1, n_motors + 1):
        inv = f"inv{k}" if two_inverters else "inv1"
        node(f"m{k}", "traction_motor", T_max_Nm=T, P_max_kW=P_motor_kW, n_bd_rpm=1e9, n_max_rpm=n_max,
             T_brake_max_Nm=T, P_brake_max_kW=P_motor_kW, n_bd_brake_rpm=1e9, efficiency=1.0)
        node(f"g{k}", "gearbox", ratio=1.0, efficiency=1.0)
        node(f"w{k}", "wheelset", axle=f"1.1.{k}", D_wheel_mm=1000)
        link(inv, "ac", f"m{k}", "ac")
        link(f"m{k}", "shaft", f"g{k}", "in")
        link(f"g{k}", "out", f"w{k}", "in")
    if chopper:
        node("bch", "brake_chopper", P_kW=1e6)
        node("br", "brake_resistor")
        link("dc", "c", "bch", "dc")
        link("bch", "out", "br", "in")
    node("fb", "friction_brake", bogie="1.1", F_max_kN=100)
    p["architecture"] = {"nodes": nodes, "links": links}
    return normalize(copy.deepcopy(p))


@pytest.fixture
def simple():
    return simple_project


@pytest.fixture(autouse=True)
def _user_dir(tmp_path, monkeypatch):
    """Tests never touch the real user folder (theme, logo, recent projects) or the Claude configuration."""
    monkeypatch.setenv("SIMTOOL_USER_DIR", str(tmp_path / "user"))
    monkeypatch.delenv("SIMTOOL_BRANDING", raising=False)
    # tests do not depend on the company logo shipped with the application
    monkeypatch.setenv("SIMTOOL_COMPANY_BRANDING", str(tmp_path / "company"))
    # nor the configuration of the Claude applications (REQ-AST-011)
    monkeypatch.setenv("SIMTOOL_CLAUDE_DESKTOP_CONFIG", str(tmp_path / "claude_desktop" / "claude_desktop_config.json"))
    monkeypatch.setenv("SIMTOOL_CLAUDE_CODE_CONFIG", str(tmp_path / "claude_code" / ".claude.json"))
    from simtool.performance import batch                 # results of cases kept between runs (REQ-PERF-072)
    batch.forget()
