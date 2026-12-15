"""Thermal network defined in the motor model file (REQ-THERM-051, Appendix A.7) and the share of the harmonic losses
in the rotor versus the stator frequency (REQ-THERM-052). Generic parameters only (``defaults.EXAMPLE_LOSS_DATA``,
``defaults.NETWORK``) and invented networks; no company data.
"""
import copy
import math

import numpy as np
import pytest
import yaml

from simtool.thermal import defaults, library, losses, modelfile, network, run, topology

DATA = copy.deepcopy(defaults.EXAMPLE_LOSS_DATA)
PATTERN = next(iter(DATA["harmonic"]))

# The base network of A.1 written as a topology of A.7: it must give the same results as the base network.
BASE = {
    "nodes": {"WS": "Stator copper in slots", "WE": "End windings", "TT": "Stator teeth", "TY": "Stator yoke",
              "TF": "Frame and end shields", "RB": "Rotor bars", "RR": "Short-circuit rings", "RC": "Rotor core and shaft"},
    "air": {"AI": "Inner air", "AE": "Outer air"},
    "conduction": [[a, b, k] for a, b, k in network.CONDUCTION],
    "convection": [[a, b, k] for a, b, k in network.CONVECTION],
    "losses": {"stator_copper": {"WS": "PHI", "WE": "1 - PHI"}, "rotor_copper": {"RB": "KB", "RR": "1 - KB"},
               "iron": {"TT": "K_FT", "TY": "1 - K_FT"}, "harmonic_stator": {"WS": 1}, "harmonic_rotor": {"RB": 1},
               "additional": {"RC": 1}, "friction": {"AI": "K_FI", "AE": "1 - K_FI"}},
    "results": {"winding": {"WS": "PHI", "WE": "1 - PHI"}, "rotor": {"RB": "KB", "RR": "1 - KB"}, "yoke": {"TY": 1}},
    "initial": {"WS": "Ts", "WE": "Ty + L_E*(Ts - Ty)", "TT": "Ty + L_T*(Ts - Ty)", "TY": "Ty",
                "TF": "Ty - L_F*(Ty - Ta)", "RB": "Tr", "RC": "Ty + L_C*(Tr - Ty)",
                "RR": "Ty + L_C*(Tr - Ty) + L_R*(Tr - (Ty + L_C*(Tr - Ty)))"},
}

# An invented two-node motor: one body (B) linked to the outer air; with a second air node for the checks.
TINY = {"nodes": {"B": "Body"}, "air": {"AE": "Outer air"}, "conduction": [["B", "AE", "G_BA"]], "convection": [],
        "losses": {t: {"B": 1} for t in topology.LOSS_TYPES},
        "results": {"winding": {"B": 1}, "rotor": {"B": 1}, "yoke": {"B": 1}}, "initial": {"B": "Ts"}}


def _node(topo=None, net_over=None, harmonic=None):
    d = copy.deepcopy(DATA)
    d["network"] = {**copy.deepcopy(defaults.NETWORK), **(net_over or {})}
    if topo is not None:
        d["topology"] = copy.deepcopy(topo)
    if harmonic:
        for pat, extra in harmonic.items():
            d["harmonic"][pat].update(extra)
    d["source"] = "test"
    return {"id": "M1", "name": "Test motor", "type": "traction_motor", "params": {"loss_data": d}}


def _profile():
    t = np.arange(0, 600, 2.0)
    n = np.interp(t, [0, 120, 400, 520, 598], [0, 3000, 3000, 1500, 0])
    T = np.interp(t, [0, 120, 121, 400, 401, 598], [900, 900, 150, 150, -600, -300])
    return {"t": t, "n": n, "T": T, "T_amb": None, "motors": None, "name": "test cycle"}


def _settings(**over):
    return {**run.DEFAULT_SETTINGS, "ambient_C": 25.0, "initial": "ambient", **over}


def _problems(topo):
    return topology.check(topo)[0]


# ---------------------------------------------------------------- REQ-THERM-051: same results as the base network
@pytest.mark.parametrize("initial", ["ambient", "given"])
def test_base_network_written_as_topology_gives_the_same_results(initial):
    st = _settings(repeat="cycles", cycles=2, initial=initial)
    ref = run.simulate(_node(), _profile(), st)
    got = run.simulate(_node(BASE), _profile(), st)
    for k in run.RESULTS:
        assert np.allclose(got["results"][k], ref["results"][k], atol=1e-9), k
    assert got["node_names"] == network.NODES
    assert np.allclose(got["nodes"], ref["nodes"], atol=1e-9)
    for k in ("P_cu1", "P_cu2", "P_h"):
        assert np.allclose(got["losses"][k], ref["losses"][k]), k


def test_initial_expressions_give_the_initial_state_of_a4():
    p = dict(defaults.NETWORK)
    base, own = network.Network(p), network.build(p, BASE)
    g = {"winding": 120.0, "yoke": 80.0, "rotor": 140.0}
    assert np.allclose(own.initial(25.0, g), base.initial(25.0, g))
    nodes = {k: 30.0 + i for i, k in enumerate(network.MASS_NODES)}
    assert np.allclose(own.initial(25.0, None, nodes), base.initial(25.0, None, nodes))


# ---------------------------------------------------------------- analytical solutions with an invented network
def test_one_body_steady_state_and_time_constant():
    """Body B (C) – conductance G – outer air AE – ventilation 2W – ambient, constant power P (only additional losses):
    T_AE = Ta + P/(2W), T_B = T_AE + P/G at steady state; time constant C·(1/G + 1/(2W)); implicit Euler: after N
    steps the rise is (1 − (1 + dt/τ)^−N) of the final one."""
    C, G, W, P, Ta = 2.0e5, 50.0, 40.0, 3000.0, 20.0
    p = {**defaults.NETWORK, "C_B": C, "G_BA": G, "W0": W, "W1": 0.0}
    net = network.build(p, TINY)
    assert net.names == ["B", "AE"] and net.n_mass == 1
    tau = C * (1 / G + 1 / (2 * W))
    dt, N = 10.0, 20000
    x = np.zeros(N)
    out = net.integrate(dt, x, np.full(N, Ta), lambda i, T: np.array([P, 0.0]), np.array([Ta, Ta]))
    rise = P * (1 / G + 1 / (2 * W))
    k = np.arange(N + 1)
    assert np.allclose(out[:, 0], Ta + rise * (1 - (1 + dt / tau) ** -k), rtol=1e-9)
    assert out[-1, 1] == pytest.approx(Ta + P / (2 * W), rel=1e-6)
    r = net.results(out[-1:], Ta)
    assert r["winding"][0] == pytest.approx(out[-1, 0]) and r["outlet_air"][0] == pytest.approx(Ta + P / W, rel=1e-6)


def test_convection_follows_the_speed_and_shares_split_the_losses():
    topo = copy.deepcopy(TINY)
    topo["nodes"] = {"B": "Body", "S": "Shaft"}
    topo["convection"] = [["S", "AE", "G_SA"]]
    topo["losses"]["iron"] = {"B": "K_X", "S": "1 - K_X"}
    topo["initial"] = {"B": "Ts", "S": "0.5*Ts + 0.5*Ta"}
    p = {**defaults.NETWORK, "C_B": 1e4, "C_S": 2e4, "G_BA": 30.0, "G_SA0": 5.0, "G_SA1": 45.0, "K_X": 0.25,
         "U_EXP": 0.8}
    net = network.build(p, topo)
    G, _ = net.matrix(0.5)
    s, ae = net.idx["S"], net.idx["AE"]
    assert -G[s, ae] == pytest.approx(5.0 + 45.0 * 0.5 ** 0.8)
    P, _ = net.split(0.0, 0.0, losses.Motor(DATA), 1000.0, 0.0, 0.0, 0.0, 0.0, np.full(3, 50.0))
    assert P[net.idx["B"]] == pytest.approx(250.0) and P[s] == pytest.approx(750.0)
    assert net.initial(20.0, {"winding": 100.0})[s] == pytest.approx(60.0)


def test_copper_of_each_node_at_its_own_temperature():
    mo = losses.Motor(DATA)
    p = dict(defaults.NETWORK)
    net = network.build(p, BASE)
    T = np.linspace(40, 160, 10)
    P, by = net.split(1000.0, 400.0, mo, 0.0, 0.0, 0.0, 0.0, 0.0, T)
    cs_ws = mo.copper(1000.0, 0.0, T[net.idx["WS"]], 20.0)[0]
    cs_we = mo.copper(1000.0, 0.0, T[net.idx["WE"]], 20.0)[0]
    assert P[net.idx["WS"]] == pytest.approx(p["PHI"] * cs_ws)
    assert by["P_cu1"] == pytest.approx(p["PHI"] * cs_ws + (1 - p["PHI"]) * cs_we)


# ---------------------------------------------------------------- checks of the model file (A.7)
@pytest.mark.parametrize("change, text", [
    (lambda t: t.update({"air": {"AI": "Inner air"}}), "outer air"),
    (lambda t: t["conduction"].append(["B", "XX", "G_X"]), "XX"),
    (lambda t: t["losses"].pop("iron"), "losses.iron: missing"),
    (lambda t: t["losses"]["iron"].update({"B": "K_X ** 2"}), "only numbers"),
    (lambda t: t["nodes"].update({"Z": "Lonely"}) or t["initial"].update({"Z": "Ta"}), "not connected"),
    (lambda t: t["initial"].pop("B"), "initial.B: missing"),
    (lambda t: t["results"].pop("yoke"), "results.yoke: missing"),
    (lambda t: t["nodes"].update({"Ts": "x"}), "reserved"),
    (lambda t: t.update({"extra": 1}), "unknown key"),
])
def test_topology_checks(change, text):
    topo = copy.deepcopy(TINY)
    change(topo)
    probs = _problems(topo)
    assert any(text in p for p in probs), probs


def test_shares_must_add_up_to_one_and_stay_within_0_1():
    _, t = topology.check({**copy.deepcopy(TINY), "losses": {**TINY["losses"], "iron": {"B": "K_X", "AE": "0.5"}}})
    probs = topology.validate(t, {**defaults.NETWORK, "C_B": 1.0, "G_BA": 1.0, "K_X": 0.7})
    assert any("add up to 1.2" in p for p in probs)
    probs = topology.validate(t, {**defaults.NETWORK, "C_B": 1.0, "G_BA": 1.0, "K_X": 1.5})
    assert any("between 0 and 1" in p for p in probs)
    assert "not given" in topology.validate(t, dict(defaults.NETWORK))[0]


def _file(topo, network_=None):
    return {"format": modelfile.FORMAT, "name": "Invented", "network": network_ or {"C_B": 1e5, "G_BA": 40.0},
            "topology": topo, "motor": {**DATA["motor"], "harmonic": DATA["harmonic"]}}


def test_model_file_with_topology_is_read_saved_and_simulated():
    m = modelfile.parse(yaml.safe_dump(_file(TINY)), "invented.simmot")
    assert m["topology"]["nodes"] == {"B": "Body"} and m["network"]["C_B"] == 1e5
    again = modelfile.parse(library.to_yaml(m), "again.simmot")          # written back: the same model
    assert again["topology"] == m["topology"] and again["network"] == m["network"]
    node = {"id": "M1", "name": "Invented", "type": "traction_motor", "params": {"loss_data": library.loss_data(m)}}
    r = run.simulate(node, _profile(), _settings(pulse_pattern=PATTERN))
    assert r["node_names"] == ["B", "AE"] and r["nodes"].shape[1] == 2
    assert set(r["max"]) >= {"winding", "B", "AE"}
    assert run.decimate(r)["nodes"].keys() == {"B", "AE"}
    groups = dict(run.param_groups(node["params"]["loss_data"]))
    assert ["C_B", "Body"] in groups["Thermal capacities (J/K)"]


def test_model_file_refuses_parameters_the_topology_does_not_name_and_missing_ones():
    with pytest.raises(ValueError) as e:
        modelfile.parse(yaml.safe_dump(_file(TINY, {"C_B": 1e5, "G_BA": 40.0, "G_ZZ": 1.0})), "x.simmot")
    assert "G_ZZ" in str(e.value)
    with pytest.raises(ValueError) as e:
        modelfile.parse(yaml.safe_dump(_file(TINY, {"C_B": 1e5})), "x.simmot")
    assert "network.G_BA: missing" in str(e.value)
    bad = copy.deepcopy(TINY)
    bad["losses"]["iron"] = {"B": 0.5}
    with pytest.raises(ValueError, match="add up to 0.5"):
        modelfile.parse(yaml.safe_dump(_file(bad)), "x.simmot")


def test_model_without_topology_is_unchanged():
    f = _file(TINY)
    f.pop("topology")
    f["network"] = {"C_WS": 1.0e4}
    m = modelfile.parse(yaml.safe_dump(f), "x.simmot")
    assert "topology" not in m and "topology" not in library.loss_data(m)


# ---------------------------------------------------------------- REQ-THERM-052: rotor share of the harmonic losses
def test_rotor_share_curve_is_interpolated_in_f1_and_held_outside():
    d = copy.deepcopy(DATA)
    d["harmonic"][PATTERN]["rotor_share"] = [[20.0, 0.8], [100.0, 0.4]]
    mo = losses.Motor(d)
    M, n = np.array([500.0, 500.0, 500.0]), np.array([0.0, 1500.0, 6000.0])
    pts = mo.points(M, n, pattern=PATTERN)
    f1 = pts["f1"]
    want = np.interp(f1, [20.0, 100.0], [0.8, 0.4])
    assert np.allclose(pts["rotor_share"], want)
    assert pts["rotor_share"][0] == pytest.approx(0.8) and f1[2] > 100 and pts["rotor_share"][2] == pytest.approx(0.4)
    assert "rotor_share" not in losses.Motor(DATA).points(M, n, pattern=PATTERN)


def test_constant_rotor_share_equals_k_hr_and_moves_heat_to_the_rotor():
    st = _settings(pulse_pattern=PATTERN)
    k = defaults.NETWORK["K_HR"]
    ref = run.simulate(_node(), _profile(), st)
    same = run.simulate(_node(harmonic={PATTERN: {"rotor_share": [[0.0, k], [500.0, k]]}}), _profile(), st)
    assert np.allclose(same["results"]["rotor_avg"], ref["results"]["rotor_avg"])
    more = run.simulate(_node(harmonic={PATTERN: {"rotor_share": [[0.0, 0.95], [500.0, 0.95]]}}), _profile(), st)
    assert more["max"]["rotor_avg"]["max_C"] > ref["max"]["rotor_avg"]["max_C"]
    assert more["max"]["winding"]["max_C"] < ref["max"]["winding"]["max_C"]
    assert np.allclose(more["losses"]["P_h"], ref["losses"]["P_h"])          # same total, other split


def test_rotor_share_in_model_file_is_checked():
    f = _file(TINY)
    f["motor"] = copy.deepcopy(f["motor"])
    f["motor"]["harmonic"] = copy.deepcopy(DATA["harmonic"])
    f["motor"]["harmonic"][PATTERN]["rotor_share"] = [[0.0, 0.7], [100.0, 1.3]]
    with pytest.raises(ValueError, match="between 0 and 1"):
        modelfile.parse(yaml.safe_dump(f), "x.simmot")
    f["motor"]["harmonic"][PATTERN]["rotor_share"] = [[0.0, 0.7], [100.0, 0.5]]
    m = modelfile.parse(yaml.safe_dump(f), "x.simmot")
    assert m["harmonic"][PATTERN]["rotor_share"] == [[0.0, 0.7], [100.0, 0.5]]
    assert not math.isnan(losses.Motor({"motor": m["motor"], "harmonic": m["harmonic"]}).points(
        np.array([300.0]), np.array([1000.0]), pattern=PATTERN)["rotor_share"][0])
