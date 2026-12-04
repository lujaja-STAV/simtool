"""Braking AC voltage stored with the motor (REQ-THERM-031), repetition up to steady state (REQ-THERM-032),
speed-dependent loss factors (REQ-THERM-033) and the optional rotor node RX (REQ-THERM-034).
Generic parameters only (``defaults.EXAMPLE_LOSS_DATA``); no company data.
"""
import copy

import numpy as np
import pytest
import yaml

from simtool.thermal import defaults, library, losses, run

DATA = copy.deepcopy(defaults.EXAMPLE_LOSS_DATA)
PATTERN = next(iter(DATA["harmonic"]))


def _motor(**over):
    d = copy.deepcopy(DATA)
    d["motor"].update(over)
    return losses.Motor(d)


def _node():
    d = copy.deepcopy(DATA)
    d["network"] = copy.deepcopy(defaults.NETWORK)
    d["source"] = "test"
    return {"id": "M1", "name": "Test motor", "type": "traction_motor", "params": {"loss_data": d}}


def _profile():
    """One cycle of 600 s: accelerate, cruise, brake (torque + traction, - braking), 2 s grid."""
    t = np.arange(0, 600, 2.0)
    n = np.interp(t, [0, 120, 400, 520, 598], [0, 3000, 3000, 1500, 0])
    T = np.interp(t, [0, 120, 121, 400, 401, 598], [900, 900, 150, 150, -600, -300])
    return {"t": t, "n": n, "T": T, "T_amb": None, "motors": None, "name": "test cycle"}


def _settings(**over):
    return {**run.DEFAULT_SETTINGS, "ambient_C": 25.0, "initial": "ambient", "pulse_pattern": PATTERN, **over}


# ---------------------------------------------------------------- REQ-THERM-031
def test_u_brake_of_the_motor_is_used_in_braking_only():
    M = np.array([-600.0, -300.0, 400.0, 400.0])
    n = np.array([3000.0, 1500.0, 3000.0, 1500.0])
    ref = _motor(U_TRAC=500.0).points(M, n, u_brake=645.0, pattern=PATTERN)
    own = losses.Motor({**copy.deepcopy(DATA), "motor": {**DATA["motor"], "U_TRAC": 500.0, "U_BRAKE": 645.0}})
    got = own.points(M, n, pattern=PATTERN)
    for k in ("Is2", "Ir2", "P_fe", "P_h", "f1"):
        assert np.allclose(got[k], ref[k]), k
    assert not np.allclose(got["P_fe"][:2], _motor(U_TRAC=500.0).points(M, n, pattern=PATTERN)["P_fe"][:2])
    # traction points do not depend on it
    base = _motor(U_TRAC=500.0).points(M, n, pattern=PATTERN)
    assert np.allclose(got["Is2"][2:], base["Is2"][2:])


def test_u_brake_precedence_simulation_over_motor_over_u_trac():
    M, n = np.array([-600.0]), np.array([3000.0])
    d = copy.deepcopy(DATA)
    d["motor"].update(U_TRAC=500.0, U_BRAKE=645.0)
    m = losses.Motor(d)
    a = m.points(M, n, u_brake=700.0, pattern=PATTERN)["f1"]
    assert np.allclose(a, _motor(U_TRAC=500.0).points(M, n, u_brake=700.0, pattern=PATTERN)["f1"])
    assert np.allclose(m.points(M, n, pattern=PATTERN)["P_fe"],
                       _motor(U_TRAC=500.0).points(M, n, u_brake=645.0, pattern=PATTERN)["P_fe"])
    assert np.allclose(_motor(U_TRAC=500.0).points(M, n, pattern=PATTERN)["P_fe"],
                       _motor(U_TRAC=500.0).points(M, n, u_brake=500.0, pattern=PATTERN)["P_fe"])


def test_u_brake_must_be_positive_and_loads_from_yaml():
    d = copy.deepcopy(DATA)
    d["motor"]["U_BRAKE"] = -5
    assert any("U_BRAKE" in p for p in losses.check(d))
    text = yaml.safe_dump({"name": "X", "network": defaults.NETWORK,
                           "motor": {**DATA["motor"], "U_BRAKE": 645.0, "harmonic": DATA["harmonic"]}})
    model = library.parse(text, "x.yaml")
    assert model["motor"]["U_BRAKE"] == 645.0
    back = library.parse(library.to_yaml(model), "x2.yaml")
    assert back["motor"]["U_BRAKE"] == 645.0
    assert "U_BRAKE" not in library.parse(yaml.safe_dump({"name": "Y", "network": defaults.NETWORK,
                                                          "motor": {**DATA["motor"], "harmonic": DATA["harmonic"]}}),
                                          "y.yaml")["motor"]


# ---------------------------------------------------------------- REQ-THERM-032
def test_steady_state_stops_when_the_cycle_repeats():
    node, prof = _node(), _profile()
    r = run.simulate(node, prof, _settings(repeat="steady"))
    s = r["steady"]
    assert s["converged"] and s["cycles"] == r["cycles"] >= 2
    assert s["max_diff_K"] < s["tol_K"]
    assert r["repeat_label"].startswith("steady state")
    # one cycle fewer was not converged (the first converged cycle is the one reported)
    if s["cycles"] > 2:
        prev = run.simulate(node, prof, _settings(), {"repeat": "cycles", "cycles": s["cycles"] - 1})
        d = np.max(np.abs(run._cycle_end_nodes(prev, prof, s["cycles"] - 1) -
                          run._cycle_end_nodes(prev, prof, s["cycles"] - 2))) if s["cycles"] > 3 else np.inf
        assert d >= s["tol_K"]
    # the maxima equal those of a much longer run within the tolerance
    long = run.simulate(node, prof, _settings(), {"repeat": "cycles", "cycles": 40})
    for k in ("winding", "rotor_avg"):
        assert abs(r["max"][k]["max_C"] - long["max"][k]["max_C"]) < 0.5


def test_steady_state_reports_when_it_does_not_converge():
    r = run.simulate(_node(), _profile(), _settings(repeat="steady", steady_tol_K=1e-9, steady_max_cycles=3))
    assert r["steady"]["converged"] is False and r["cycles"] == 3
    assert "NOT converged" in r["repeat_label"]


def test_steady_state_per_case_option():
    st = _settings()
    r = run.simulate(_node(), _profile(), st, {"repeat": "steady"})
    assert r["steady"]["converged"]
    assert run.case_repeat({"thermal_repeat": "steady"}) == {"repeat": "steady"}


# ---------------------------------------------------------------- REQ-THERM-033 / 034
def _node_with(**net):
    nd = _node()
    nd["params"]["loss_data"]["network"].update(net)
    return nd


def test_speed_factors_default_to_the_base_model_and_scale_the_losses():
    prof = {"t": np.arange(0, 600, 2.0), "n": np.full(300, 2250.0), "T": np.full(300, 300.0), "T_amb": None,
            "motors": None, "name": "constant"}
    base = run.simulate(_node(), prof, _settings())
    same = run.simulate(_node_with(X_FE_1=0.0, X_FE_2=0.0), prof, _settings())
    assert np.allclose(base["results"]["winding"], same["results"]["winding"])
    x = 2250.0 / defaults.NETWORK["n_max"]
    r = run.simulate(_node_with(X_FE_1=0.4, X_FE_2=0.2, X_FR_1=1.0, X_H_2=0.5), prof, _settings())
    assert np.allclose(r["losses"]["P_fe"], base["losses"]["P_fe"] * (1 + 0.4 * x + 0.2 * x * x))
    assert np.allclose(r["losses"]["P_fw"], base["losses"]["P_fw"] * (1 + x))
    assert np.allclose(r["losses"]["P_h"], base["losses"]["P_h"] * (1 + 0.5 * x * x))
    hot = run.simulate(_node_with(X_CU1_1=1.0), prof, _settings())
    assert hot["max"]["winding"]["max_C"] > base["max"]["winding"]["max_C"]
    with pytest.raises(ValueError, match="negative"):
        run.simulate(_node_with(X_CU2_1=-3.0), prof, _settings())


def test_rotor_node_rx_is_optional_and_conserves_energy():
    prof = _profile()
    base = run.simulate(_node(), prof, _settings(repeat="cycles", cycles=2))
    off = run.simulate(_node_with(C_RX=0.0, G_RBX=100.0), prof, _settings(repeat="cycles", cycles=2))
    assert np.allclose(base["results"]["rotor_avg"], off["results"]["rotor_avg"])
    assert base["nodes"].shape[1] == 10
    on = run.simulate(_node_with(C_RX=4000.0, G_RBX=200.0, G_RXC=100.0, K_RX=0.0), prof, _settings(repeat="cycles", cycles=2))
    assert on["nodes"].shape[1] == 11
    # with K_RX = 0 the node only carries heat from RB to RC: its temperature stays between theirs at steady state
    from simtool.thermal.network import IDX, Network
    p = {**defaults.NETWORK, "C_RX": 4000.0, "G_RBX": 200.0, "G_RXC": 100.0, "K_RX": 0.0}
    net = Network(p)
    G, W = net.matrix(0.5)
    assert G.shape == (11, 11) and np.allclose(G.sum(axis=1), 0.0)       # every link conserves heat
    with pytest.raises(ValueError, match="RX"):
        Network({**defaults.NETWORK, "C_RX": 1000.0})
    with pytest.raises(ValueError, match="K_RX"):
        Network({**defaults.NETWORK, "C_RX": 1000.0, "G_RBX": 10.0, "K_RX": 1.5})
