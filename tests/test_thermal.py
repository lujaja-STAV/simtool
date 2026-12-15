"""Thermal validation of the traction motor (REQ-THERM-003…023, REQ-VEH-011, REQ-VEH-035).

The model is that of Appendix A of ``docs/requirements/thermal.md``. The tests check it against analytical solutions
and against values computed by hand (scalar re-implementation of the equations of A.3 and A.4), with generic
parameters.
"""
import copy
import io
import math
from pathlib import Path

import numpy as np
import pytest
import yaml

from simtool.thermal import defaults, losses, motor_data, network, run
from simtool.thermal.network import IDX

DATA = copy.deepcopy(defaults.EXAMPLE_LOSS_DATA)


def _motor(**over):
    d = copy.deepcopy(DATA)
    d["motor"].update(over)
    return losses.Motor(d)


def _hand(m, M, n, u_brake=None, pattern="Asynchronous PWM", ksat=0.0, r=None):
    """Scalar transcription of A.3 for one point: (Is2, Ir2, P_fe, P_h, P_add, P_fric, psi)."""
    LR = m["LH"] + m["LSIG_R"]
    KT = 3 * m["ZP"] * m["LH"] / LR
    n = abs(n)
    exc = 1.0 if (n > 1 or abs(M) > 1) else 0.0
    fmec = m["ZP"] * n / 60
    psi0 = m["PSIH_WP"] * min(1.0, m["F_REF"] / max(fmec, 1e-6))
    iq0 = M / (KT * psi0)
    fsl = m["RR_150"] * m["LH"] * abs(iq0) / (LR * psi0) / (2 * math.pi)
    f1 = max(fmec + fsl * (1 if M > 0 else -1 if M < 0 else 0) * (1 if n > 0 else 0), 0.0)
    ub = m["U_TRAC"] if u_brake is None else u_brake
    fbase = m["F_REF"] * ub / m["U_TRAC"] if M < 0 else m["F_REF"]
    psimax = m["PSIH_WP"] * min(1.0, fbase / max(f1, 1e-6))
    fr = f1 / m["F_REF"]

    def pfe(g):
        return (m["P_FEC"] + m["P_FEE"] * g ** m["MEXP_FE"]) * (m["ALPHA_FE"] + (1 - m["ALPHA_FE"]) * fr) * fr * g * g * exc
    best = None
    for rr in np.linspace(m["PSI_MIN_PU"], 1.0, 71):
        psi = psimax * rr
        g = psi / m["PSIH_REF"]
        iq = M / (KT * psi)
        idd = m["IM_LIN"] * g + m["IM_SAT"] * g ** m["MEXP_IM"]
        c = 3 * m["RS_150"] * (idd ** 2 + iq ** 2) + 3 * m["RR_150"] * (m["LH"] / LR * iq) ** 2 + pfe(g)
        if best is None or c < best[0]:
            best = (c, psi)
    psi = best[1]
    g = psi / m["PSIH_REF"]
    iq = M / (KT * psi)
    idd = (m["IM_LIN"] * g + m["IM_SAT"] * g ** m["MEXP_IM"]) * exc
    Is2 = idd ** 2 + iq ** 2
    h = DATA["harmonic"][pattern]["traction" if M >= 0 else "braking"]
    fs = [a for a, _ in h]
    ph = float(np.interp(min(max(f1, fs[0]), fs[-1]), fs, [b for _, b in h])) * exc
    ph *= 1 + ksat * max(0.0, Is2 / m["I_WP"] ** 2 - 1)
    return (Is2, (m["LH"] / LR * iq) ** 2, pfe(g), ph, m["P_ADD"] * abs(M * n * 2 * math.pi / 60),
            m["P_FRIC0"] * (n / m["N_REF"]) ** m["MEXP_FR"], psi)


@pytest.mark.parametrize("M,n,ub", [(1000, 1500, None), (500, 4000, None), (-800, 3000, None), (-800, 3000, 600.0),
                                    (200, 0.5, None), (0, 2000, None), (1200, 800, None)])
def test_losses_match_the_hand_calculation_of_appendix_a3(M, n, ub):
    mo = _motor()
    pt = mo.points(np.array([M], float), np.array([n], float), ub, "Asynchronous PWM", 0.3)
    want = _hand(mo.m, M, n, ub, ksat=0.3)
    got = [float(pt[k][0]) for k in ("Is2", "Ir2", "P_fe", "P_h", "P_add", "P_fric", "psi")]
    assert got == pytest.approx(list(want), rel=1e-9, abs=1e-9)


def test_fixed_flux_point_is_computed_by_hand_without_the_search():
    """PSI_MIN_PU = 1: the flux is the maximum one and every number follows from A.3 directly."""
    mo = _motor(PSI_MIN_PU=1.0)
    p = mo.m
    M, n = 1000.0, 1500.0                                        # fmec = 50 Hz < F_REF: ψ = PSIH_WP
    pt = mo.points(np.array([M]), np.array([n]))
    LR = p["LH"] + p["LSIG_R"]
    KT = 3 * p["ZP"] * p["LH"] / LR
    iq = M / (KT * p["PSIH_WP"])
    g = p["PSIH_WP"] / p["PSIH_REF"]
    idd = p["IM_LIN"] * g + p["IM_SAT"] * g ** p["MEXP_IM"]
    assert pt["Is2"][0] == pytest.approx(idd ** 2 + iq ** 2)
    assert pt["Ir2"][0] == pytest.approx((p["LH"] / LR * iq) ** 2)
    fsl = p["RR_150"] * p["LH"] * iq / (LR * p["PSIH_WP"]) / (2 * math.pi)
    assert pt["f1"][0] == pytest.approx(50 + fsl)                # slip frequency added in traction
    assert pt["P_fric"][0] == pytest.approx(p["P_FRIC0"] * (1500 / p["N_REF"]) ** p["MEXP_FR"])
    assert pt["P_add"][0] == pytest.approx(p["P_ADD"] * M * n * 2 * math.pi / 60)
    brk = mo.points(np.array([-M]), np.array([n]))
    assert brk["f1"][0] == pytest.approx(50 - fsl)               # and subtracted in braking


def test_minimum_loss_flux_is_the_best_of_the_71_candidates():
    mo = _motor()
    p = mo.m
    full = _motor(PSI_MIN_PU=1.0)
    M, n = np.array([300.0]), np.array([1500.0])
    lo = mo.points(M, n)
    hi = full.points(M, n)
    assert lo["psi"][0] < hi["psi"][0] == pytest.approx(p["PSIH_WP"])      # less flux at low torque
    cost = lambda pt, q: 3 * q["RS_150"] * pt["Is2"][0] + 3 * q["RR_150"] * pt["Ir2"][0] + pt["P_fe"][0]
    assert cost(lo, p) < cost(hi, p)


def test_field_weakening_and_braking_voltage():
    mo = _motor()
    p = mo.m
    n = np.array([4000.0])                                       # 133 Hz > F_REF
    t = mo.points(np.array([400.0]), n)
    assert t["psi"][0] <= p["PSIH_WP"] * p["F_REF"] / t["f1"][0] * (1 + 1e-9)
    b_hi = mo.points(np.array([-400.0]), n, p["U_TRAC"])
    b_lo = mo.points(np.array([-400.0]), n, 0.8 * p["U_TRAC"])
    assert b_lo["psi"][0] < b_hi["psi"][0]                       # lower braking voltage: lower base frequency, less flux


def test_converter_off_without_torque_and_friction_always():
    mo = _motor()
    z = mo.points(np.array([0.0]), np.array([0.5]))
    assert z["P_fe"][0] == 0 and z["P_h"][0] == 0 and z["Is2"][0] == pytest.approx(0, abs=1e-9)
    s = mo.points(np.array([0.0]), np.array([2000.0]))
    assert s["P_fe"][0] > 0 and s["P_fric"][0] > 0


def test_harmonic_curves_per_pattern_clamped_and_overload_factor():
    mo = _motor(PSI_MIN_PU=1.0)
    M, n = np.array([300.0]), np.array([600.0])                  # f1 ≈ 10 Hz: inside the grid
    a = mo.points(M, n, None, "Asynchronous PWM")["P_h"][0]
    b = mo.points(M, n, None, "Six-step")["P_h"][0]
    assert b > a
    f1 = mo.points(M, n)["f1"][0]
    c = DATA["harmonic"]["Six-step"]["traction"]
    assert b == pytest.approx(np.interp(f1, [x for x, _ in c], [y for _, y in c]))
    hi = mo.points(np.array([300.0]), np.array([9000.0]), None, "Six-step")           # above the grid: end value
    assert hi["P_h"][0] == pytest.approx(c[-1][1])
    br = mo.points(np.array([-300.0]), np.array([9000.0]), None, "Six-step")["P_h"][0]
    assert br == pytest.approx(DATA["harmonic"]["Six-step"]["braking"][-1][1])
    base = mo.points(np.array([1500.0]), np.array([1500.0]), None, None, 0.0)
    over = mo.points(np.array([1500.0]), np.array([1500.0]), None, None, 0.4)
    assert over["P_h"][0] / base["P_h"][0] == pytest.approx(1 + 0.4 * max(0.0, base["Is2"][0] / mo.m["I_WP"] ** 2 - 1))
    with pytest.raises(ValueError, match="Pulse pattern"):
        mo.points(M, n, None, "nope")


def test_copper_losses_follow_the_node_temperature():
    mo = _motor()
    c20 = mo.copper(1000.0, 400.0, 20.0, 20.0)
    c120 = mo.copper(1000.0, 400.0, 120.0, 120.0)
    assert c120[0] / c20[0] == pytest.approx(1 + 0.00393 * 100) and c120[1] / c20[1] == pytest.approx(1 + 0.00393 * 100)
    c150 = mo.copper(1000.0, 400.0, 150.0, 150.0)
    assert c150[0] == pytest.approx(3 * mo.m["RS_150"] * 1000.0)       # RS_150 is the resistance at 150 °C
    assert c150[1] == pytest.approx(3 * mo.m["RR_150"] * 400.0)


# ------------------------------------------------------------------------------------------------ network
def _lumped(C_each=1000.0, g_out=20.0):
    """Every conductance huge: one body of capacity 8·C (the air nodes have no mass) tied to the ambient by 2·W0."""
    p = dict(defaults.NETWORK)
    for k in p:
        if k == "C_RX":                     # optional rotor node (REQ-THERM-034) stays off: the base network
            continue
        if k.startswith("C_"):
            p[k] = C_each
        elif k.startswith("G_") and k[-1] in "01":
            p[k] = 1e6 if k[-1] == "0" else 0.0
        elif k.startswith("G_"):
            p[k] = 1e6
    p["W0"], p["W1"] = g_out / 2, 0.0
    return p


def test_network_first_order_step_response():
    net = network.Network(_lumped())
    C, g, P, Ta = 8000.0, 20.0, 400.0, 25.0
    dt, N = 0.5, 4000
    src = np.zeros(10)
    src[IDX["WS"]] = P
    T = net.integrate(dt, np.zeros(N), np.full(N, Ta), lambda i, T: src, net.initial(Ta))
    t = np.arange(N + 1) * dt
    exact = Ta + P / g * (1 - np.exp(-t * g / C))
    assert np.max(np.abs(T[:, IDX["TY"]] - exact)) < 0.15
    assert T[-1, IDX["TY"]] == pytest.approx(exact[-1], rel=2e-3)


def test_steady_state_energy_balance_and_massless_air():
    p = dict(defaults.NETWORK)
    net = network.Network(p)
    assert net.C[IDX["AI"]] == 0 and net.C[IDX["AE"]] == 0           # the air nodes have no mass
    x = 0.6
    G, W = net.matrix(x)
    src = np.array([900.0, 150.0, 400.0, 500.0, 0.0, 300.0, 100.0, 250.0, 120.0, 280.0])
    A = G.copy()
    A[IDX["AE"], IDX["AE"]] += 2 * W
    Ta = 30.0
    b = src.copy()
    b[IDX["AE"]] += 2 * W * Ta
    T = np.linalg.solve(A, b)
    assert 2 * W * (T[IDX["AE"]] - Ta) == pytest.approx(src.sum(), rel=1e-9)     # the only way out is the ventilation
    assert W == pytest.approx(p["W0"] + p["W1"] * x)
    res = net.results(T[None, :], Ta)
    assert res["outlet_air"][0] == pytest.approx(2 * T[IDX["AE"]] - Ta)           # no clipping
    assert res["winding"][0] == pytest.approx(p["PHI"] * T[0] + (1 - p["PHI"]) * T[1])
    assert res["rotor_avg"][0] == pytest.approx(p["KB"] * T[5] + (1 - p["KB"]) * T[6])
    assert res["yoke_avg"][0] == pytest.approx(T[3])


def test_no_frame_to_ambient_path_and_links_of_appendix_a1():
    net = network.Network(dict(defaults.NETWORK))
    G, W = net.matrix(0.5)
    assert np.allclose(G.sum(axis=1), 0)                              # a closed network: no path to the ambient in G
    for a, b in [("TY", "AE"), ("TF", "AE"), ("TF", "AI"), ("WE", "AI"), ("RR", "AI"), ("RC", "AI"), ("RC", "TT"),
                 ("AI", "AE"), ("WS", "WE"), ("WS", "TT"), ("TT", "TY"), ("TY", "TF"), ("RB", "RR"), ("RB", "RC"),
                 ("RC", "TF")]:
        assert G[IDX[a], IDX[b]] < 0, (a, b)
    assert G[IDX["WS"], IDX["TF"]] == 0 and G[IDX["TF"], IDX["AE"]] < 0
    G0, _ = net.matrix(0.0)
    p = net.p
    assert -G0[IDX["TF"], IDX["AE"]] == pytest.approx(p["G_FE0"])
    assert -G[IDX["TF"], IDX["AE"]] == pytest.approx(p["G_FE0"] + p["G_FE1"] * 0.5 ** p["U_EXP"])


def test_node_loss_allocation_of_appendix_a3():
    mo = _motor()
    net = network.Network(dict(defaults.NETWORK))
    p = net.p
    T = np.full(10, 150.0)
    P, by = net.split(1000.0, 400.0, mo, 700.0, (1 - p["K_HR"]) * 600.0, p["K_HR"] * 600.0, 90.0, 40.0, T)
    cs, cr = mo.copper(1000.0, 400.0, 150.0, 150.0)
    assert P[IDX["WS"]] == pytest.approx(p["PHI"] * cs + (1 - p["K_HR"]) * 600.0)
    assert P[IDX["WE"]] == pytest.approx((1 - p["PHI"]) * cs)
    assert P[IDX["RB"]] == pytest.approx(p["KB"] * cr + p["K_HR"] * 600.0)
    assert P[IDX["RR"]] == pytest.approx((1 - p["KB"]) * cr)
    assert P[IDX["TT"]] == pytest.approx(p["K_FT"] * 700.0) and P[IDX["TY"]] == pytest.approx((1 - p["K_FT"]) * 700.0)
    assert P[IDX["RC"]] == pytest.approx(90.0) and P[IDX["TF"]] == 0
    assert P[IDX["AI"]] == pytest.approx(p["K_FI"] * 40.0) and P[IDX["AE"]] == pytest.approx((1 - p["K_FI"]) * 40.0)
    assert P.sum() == pytest.approx(cs + cr + 700 + 600 + 90 + 40)
    assert by["P_cu1"] == pytest.approx(cs) and by["P_cu2"] == pytest.approx(cr)


def test_initial_temperatures_of_appendix_a4():
    net = network.Network(dict(defaults.NETWORK))
    p = net.p
    assert np.all(net.initial(25.0) == 25.0)                              # cold start
    Ta, Ts, Ty, Tr = 25.0, 120.0, 80.0, 140.0
    T = net.initial(Ta, {"winding": Ts, "yoke": Ty, "rotor": Tr})
    Tc = Ty + p["L_C"] * (Tr - Ty)
    assert T[IDX["WS"]] == Ts and T[IDX["TY"]] == Ty and T[IDX["RB"]] == Tr
    assert T[IDX["WE"]] == pytest.approx(Ty + p["L_E"] * (Ts - Ty))
    assert T[IDX["TT"]] == pytest.approx(Ty + p["L_T"] * (Ts - Ty))
    assert T[IDX["TF"]] == pytest.approx(Ty - p["L_F"] * (Ty - Ta))
    assert T[IDX["RC"]] == pytest.approx(Tc) and T[IDX["RR"]] == pytest.approx(Tc + p["L_R"] * (Tr - Tc))
    given = {k: 30.0 + i for i, k in enumerate(network.MASS_NODES)}
    T8 = net.initial(Ta, None, given)
    assert [T8[IDX[k]] for k in network.MASS_NODES] == [given[k] for k in network.MASS_NODES]


# ------------------------------------------------------------------------------------------------ time integration
def _node():
    return {"id": "m", "name": "Motor", "type": "traction_motor", "params": {}}


def _constant(n=1500.0, M=800.0, T=200.0):
    return {"t": np.array([0.0, T]), "n": np.array([n, n]), "T": np.array([M, M]), "T_amb": None, "name": "const"}


def test_time_axis_and_blocks_follow_appendix_a2():
    st = {**run.DEFAULT_SETTINGS, "step_s": 2.0}
    r = run.simulate(_node(), _constant(T=200.0), st)
    assert r["dt"] == 2.0 and r["time"][0] == 0 and r["time"][1] == pytest.approx(2.0)
    assert len(r["time"]) == 101 and r["time"][-1] == pytest.approx(200.0)      # 801 fine points → 100 blocks of 8
    r2 = run.simulate(_node(), _constant(T=10.0), {**st, "step_s": 1.0})
    assert len(r2["time"]) == 11                                            # 41 fine points, k = 4 → 10 blocks
    with pytest.raises(ValueError, match="integration step"):
        run.simulate(_node(), _constant(), {**st, "step_s": 0.1})


def test_constant_load_reaches_the_steady_state_energy_balance():
    st = {**run.DEFAULT_SETTINGS, "step_s": 10.0, "repeat": "duration", "duration_h": 40.0}
    r = run.simulate(_node(), _constant(T=100.0), st)
    motor, net, par = run.model_of(_node())
    Tn = r["nodes"][-1]
    Pn = r["P_total"][-1]
    x = 1500.0 / par["n_max"]
    _, W = net.matrix(x)
    assert 2 * W * (Tn[IDX["AE"]] - 25.0) == pytest.approx(Pn, rel=2e-3)     # everything leaves by the ventilation
    assert abs(r["nodes"][-1] - r["nodes"][-2]).max() < 1e-3                  # steady
    assert r["max"]["winding"]["max_C"] == pytest.approx(r["results"]["winding"][-1], abs=0.05)


def test_cycle_repetition_and_cut_at_a_duration():
    prof = {"t": np.array([0.0, 10.0, 20.0]), "n": np.array([0.0, 1000.0, 0.0]), "T": np.array([0.0, 500.0, 0.0]),
            "T_amb": None, "name": "x"}
    ext, cycles, period = run.repeat_profile(prof, {"repeat": "cycles", "cycles": 3})
    assert period == pytest.approx(30.0) and cycles == 3                       # 20 + (20 − 10)
    assert ext["t"].tolist() == [0, 10, 20, 30, 40, 50, 60, 70, 80]
    ext, cycles, _ = run.repeat_profile(prof, {"repeat": "duration", "duration_h": 100 / 3600})
    assert ext["t"][-1] == pytest.approx(100.0) and cycles == 4                  # 90, 100 kept; 110 dropped
    ext, _, _ = run.repeat_profile(prof, {"repeat": "duration", "duration_h": 95 / 3600})
    assert ext["t"][-1] == pytest.approx(90.0)                                  # cut, no interpolated point


def test_repeat_cycles_heat_up_and_given_start():
    prof = {"t": np.array([0, 100.0, 200.0]), "n": np.array([1500.0, 1500, 1500]), "T": np.array([800.0, 800, 0]),
            "T_amb": None, "name": "test"}
    st = {**run.DEFAULT_SETTINGS, "repeat": "cycles", "cycles": 3}
    r3 = run.simulate(_node(), prof, st)
    assert r3["cycles"] == 3
    e = [c["winding"] for c in r3["cycle_ends"]]
    assert e[0] < e[1] < e[2]                                                  # heating up cycle after cycle
    st = {**st, "cycles": 1, "initial": "given", "initial_C": {"winding": 100, "yoke": 70, "rotor": 120}}
    rg = run.simulate(_node(), prof, st)
    net = run.model_of(_node())[1]
    want = net.results(net.initial(25.0, st["initial_C"])[None, :], 25.0)
    assert rg["results"]["winding"][0] == pytest.approx(want["winding"][0])
    assert rg["results"]["rotor_avg"][0] == pytest.approx(want["rotor_avg"][0])
    with pytest.raises(ValueError, match="Pulse pattern"):          # REQ-VEH-076: a datum of the motor
        run.simulate({**_node(), "params": {"pulse_pattern": "nope"}}, prof, st)


def test_ambient_shifts_the_temperatures_almost_one_for_one():
    a = run.simulate(_node(), _constant(M=0.0, T=300.0), {**run.DEFAULT_SETTINGS}, {"ambient_C": 10.0})
    b = run.simulate(_node(), _constant(M=0.0, T=300.0), {**run.DEFAULT_SETTINGS}, {"ambient_C": 40.0})
    assert (b["results"]["yoke_avg"][-1] - a["results"]["yoke_avg"][-1]) == pytest.approx(30.0, abs=0.05)
    assert b["ambient_C"] == 40.0                                              # (the copper losses depend slightly on T)


# ------------------------------------------------------------------------------------------------ data files
def test_template_round_trip_and_clear_errors():
    raw = motor_data.template(None, None, DATA)
    back = motor_data.read(raw, "motor.xlsx")
    assert back["motor"] == {k: float(v) for k, v in DATA["motor"].items()}
    assert set(back["harmonic"]) == set(DATA["harmonic"])
    assert back["harmonic"]["Six-step"]["braking"] == [[float(a), float(b)] for a, b in DATA["harmonic"]["Six-step"]["braking"]]
    with pytest.raises(ValueError, match="not an Excel"):
        motor_data.read(b"nope", "x.xlsx")
    bad = copy.deepcopy(DATA)
    del bad["motor"]["LH"]
    with pytest.raises(ValueError, match="LH"):
        motor_data.read(motor_data.template(None, None, bad), "bad.xlsx")
    bad = copy.deepcopy(DATA)
    bad["harmonic"]["Six-step"]["braking"] = [[0, 1.0]]
    with pytest.raises(ValueError, match="braking"):
        motor_data.read(motor_data.template(None, None, bad), "bad2.xlsx")


def test_parameter_names_are_those_of_appendix_a():
    import re
    text = (Path(__file__).parents[1] / "docs" / "requirements" / "thermal.md").read_text(encoding="utf-8")
    a5 = text[text.index("### A.5"):text.index("### A.6")].split("\n", 1)[1]
    a6 = text[text.index("### A.6"):text.index("### A.7")].split("\n", 1)[1]
    tokens = lambda sec: set(re.findall(r"[A-Za-z_][A-Za-z_0-9]*", " ".join(re.findall(r"`([^`]+)`", sec))))
    assert tokens(a5) == set(defaults.NETWORK)
    assert tokens(a6) - {"harmonic"} == set(defaults.MOTOR) | set(defaults.OPTIONAL_MOTOR)   # U_BRAKE: REQ-THERM-031


def _project():
    from simtool.app import api
    return api.load_example("example_project.yaml")["project"]


def test_performance_run_drives_the_motor_network():
    """REQ-THERM-010: the profile is the output of the Performance run, shared out over the motors."""
    from simtool.performance.batch import run_cases
    p = _project()
    res = [r for r in run_cases(p) if "error" not in r][:1]
    prof = run.profile_from_run(res[0])
    d = res[0]["drive"]
    i = int(np.argmax(res[0]["F_trac"]))
    assert prof["T"].max() == pytest.approx(res[0]["F_trac"][i] * d["D"] / 2 / (d["ratio"] * d["eta_gear"] * d["n_traction"]))
    out = run.simulate(run.motor_node(p), prof, run.settings(p), {"ambient_C": 35})
    assert out["ambient_C"] == 35 and out["max"]["winding"]["max_C"] > 36
    assert np.all(out["nodes"][0] == 35)                                     # cold start at the ambient


def test_external_profile_from_excel():
    p = _project()
    raw = run.profile_template(p)
    prof = run.read_profile(raw, "profile.xlsx")
    assert prof["t"][0] == 0 and prof["T"][1] == 1000
    out = run.simulate(run.motor_node(p), prof, {**run.settings(p), "step_s": 1.0})
    assert out["max"]["winding"]["max_C"] > out["ambient_C"]
    from openpyxl import Workbook
    wb = Workbook()
    wb.active.append(["a", "b"])
    buf = io.BytesIO()
    wb.save(buf)
    with pytest.raises(ValueError, match="time_s"):
        run.read_profile(buf.getvalue(), "x.xlsx")


def test_local_defaults_file_has_network_and_motor_sections(tmp_path, monkeypatch):
    f = tmp_path / "defaults.yaml"
    f.write_text("network:\n  C_WS: 12345\n  KSAT: 0.5\nmotor:\n  ZP: 3\n  harmonic:\n    Only:\n"
                 "      traction: [[0, 100], [100, 200]]\n      braking: [[0, 110], [100, 210]]\n")
    monkeypatch.setenv("SIMTOOL_THERMAL_DEFAULTS", str(f))
    net, motor, origin = defaults.load()
    assert net["C_WS"] == 12345 and net["KSAT"] == 0.5 and net["C_WE"] == defaults.NETWORK["C_WE"]
    assert motor["motor"]["ZP"] == 3 and motor["motor"]["RS_150"] == defaults.MOTOR["RS_150"]
    assert list(motor["harmonic"]) == ["Only"] and origin == str(f)
    assert defaults.network({"C_WS": 1.0})["C_WS"] == 1.0                   # override of the advanced menu
    p = _project()                                                          # the example takes its motor from the file
    assert run.motors(p)[0]["patterns"] == ["Only"] and run.motors(p)[0]["source"] == "defaults"
    f.write_text("network:\n  C_WS: abc\n")
    with pytest.raises(ValueError, match="not a number"):
        defaults.load()


def test_project_of_format_4_opens_in_the_current_format():
    from simtool.app import api
    from simtool.core.project import FORMAT_VERSION
    raw = (Path(__file__).parent / "data" / "project_format4.yaml").read_text()
    d = yaml.safe_load(raw)
    assert d["format_version"] == 4
    o = api.open_project(raw)
    p = o["project"]
    assert p["format_version"] == FORMAT_VERSION >= 9
    assert all("contacts" not in s for s in p["schematics"]["scenarios"]) and "ampacity_A" not in p["schematics"]
    assert p["schematics"]["corrections"] == [] and p["thermal"]["ambient_C"] == 25.0
    assert p["thermal"]["step_s"] == 2.0 and set(p["thermal"]["initial_C"]) == {"winding", "yoke", "rotor"}
    mot = [n for n in p["architecture"]["nodes"] if n["type"] == "traction_motor"]
    assert mot and all(n["params"]["loss_data"] == {} and n["params"]["thermal_network"] == {} for n in mot)
    assert any("contact" in x for x in o["notes"])


def test_project_of_format_5_loses_the_old_motor_data_with_a_notice():
    from simtool.app import api
    d = _project()
    d["format_version"] = 5
    for n in d["architecture"]["nodes"]:
        if n["type"] == "traction_motor":
            n["params"]["loss_data"] = {"model": "circuit", "circuit": {"R1_ohm": 0.02}}
            n["params"]["thermal_network"] = {"C_slot": 1.0}
    d["thermal"]["step_s"] = 1.0
    o = api.open_project(yaml.safe_dump(d))
    p = o["project"]
    assert all(n["params"]["loss_data"] == {} for n in p["architecture"]["nodes"] if n["type"] == "traction_motor")
    assert p["thermal"]["step_s"] == 2.0 and any("thermal model" in x for x in o["notes"])


def test_efficiency_map_and_info_endpoints():
    from simtool.app import api
    p = _project()
    info = api.thermal_info(p)
    assert info["motor"]["source"] == "defaults" and not info["motor"]["problems"] and "C_WS" in info["defaults"]
    chk = api.thermal_motor_check(p, None, None)
    etas = [r["eta"] for r in chk["envelope"] if r["eta"] is not None]
    assert etas and all(0.5 < e < 1 for e in etas)
    r = api.thermal_run(p, [p["performance"]["cases"][0]["id"]])
    assert r["cases"][0].get("winding_max_C") and r["detail"]["max"]


def test_performance_pdf_has_the_thermal_section():
    from simtool.app import api
    from simtool.core.pdfoutline import read_outline
    p = _project()
    ids = [p["performance"]["cases"][0]["id"]]
    pdf = api.perf_pdf(p, ids)
    titles = [t for _, t, _ in read_outline(pdf)]
    assert any("Thermal validation of the traction motor" in t for t in titles)
    pdf2 = api.perf_pdf(p, ids, {"thermal": False})
    assert len(pdf2) < len(pdf)


def test_motor_thermal_model_library(tmp_path, monkeypatch):
    """REQ-THERM-024: import a model file, keep it in the user folder, give it to a motor, export it back."""
    import base64
    from simtool.app import api
    from simtool.thermal import library
    monkeypatch.setenv("SIMTOOL_USER_DIR", str(tmp_path))
    net = {**defaults.NETWORK, "C_WS": 7777.0, "W1": 300.0}
    text = yaml.safe_dump({"name": "Motor Z", "network": net,
                           "motor": {**defaults.MOTOR, "ZP": 3.0, "harmonic": copy.deepcopy(defaults.HARMONIC)}})
    r = api.thermal_library_import("motor_z.yaml", base64.b64encode(text.encode()).decode())
    assert r["name"] == "Motor Z" and [m["name"] for m in r["library"]] == ["Motor Z"]
    assert (tmp_path / "thermal_models" / "Motor_Z.simmot").is_file()
    p = _project()
    node = run.motor_node(p)
    node["params"]["loss_data"] = r["loss_data"]
    motor, netw, par = run.model_of(node)
    assert motor.m["ZP"] == 3.0 and par["C_WS"] == 7777.0
    node["params"]["thermal_network"] = {"C_WS": 1.0}                         # advanced override on top of the model
    assert run.network_params(node)["C_WS"] == 1.0 and run.base_network(node)[0]["C_WS"] == 7777.0
    back = library.parse(api.thermal_model_export(p, node["id"]).decode(), "x.yaml")
    assert back["name"] == "Motor Z" and back["motor"]["ZP"] == 3.0 and back["network"]["C_WS"] == 1.0
    info = api.thermal_info(p, node["id"])
    assert info["motor"]["model"] == "Motor Z" and "Motor Z" in info["defaults_origin"]
    with pytest.raises(ValueError, match="unknown parameter"):
        library.parse("network: {C_XX: 1}\nmotor: {ZP: 2}\n", "bad.yaml")
    with pytest.raises(ValueError, match="RS_150"):
        library.parse(yaml.safe_dump({"motor": {"ZP": 2, "harmonic": defaults.HARMONIC}}), "incomplete.yaml")
    with pytest.raises(ValueError, match="network"):
        library.parse("just text", "x.yaml")
    api.thermal_library_delete("Motor Z")
    assert library.models() == []


def test_repetition_and_initial_state_per_case():
    """REQ-THERM-025 / REQ-THERM-027: each case can override the repetition and the initial state."""
    st = {**run.DEFAULT_SETTINGS, "repeat": "cycles", "cycles": 3, "step_s": 2.0}
    assert run.case_settings(st, None)["cycles"] == 3
    once = run.case_settings(st, {"repeat": "once"})
    assert once["repeat"] == "cycles" and once["cycles"] == 1 and run.repeat_label(once) == "one time"
    dur = run.case_settings(st, {"repeat": "duration", "duration_h": 8})
    assert dur["repeat"] == "duration" and run.repeat_label(dur) == "up to 8 h"
    giv = run.case_settings(st, {"initial": "given", "initial_C": {"winding": 120}})
    assert giv["initial_C"]["winding"] == 120 and giv["initial_C"]["yoke"] == st["initial_C"]["yoke"]
    assert st["initial"] == "ambient" and st["initial_C"]["winding"] == 80      # project settings untouched
    r1 = run.simulate(_node(), _constant(T=100.0), st, {"repeat": "once"})
    r3 = run.simulate(_node(), _constant(T=100.0), st, {})
    assert r1["cycles"] == 1 and r3["cycles"] == 3 and r1["repeat_label"] == "one time"
    hot = run.simulate(_node(), _constant(T=100.0), st, {"repeat": "once", "initial": "given",
                                                          "initial_C": {"winding": 150, "yoke": 120, "rotor": 150}})
    assert hot["results"]["winding"][0] > r1["results"]["winding"][0] + 50 and hot["initial_label"].startswith("given")


def test_temperature_limits_of_the_motor():
    """REQ-THERM-026: limits stored with the motor, checked against every maximum, red cells in the report table."""
    from simtool.thermal import report as trep
    node = {**_node(), "params": {"temp_limits": {"winding": 30, "rotor_avg": "", "outlet_air": "x"}}}
    assert run.limits(node) == {"winding": 30.0} and run.limits(_node()) == {}
    st = {**run.DEFAULT_SETTINGS, "step_s": 2.0}
    r = run.simulate(node, _constant(T=100.0), st)
    chk = run.check_limits([r], run.limits(node))
    assert chk["over"]["const"] == ["winding"] and chk["text"].startswith("0 of 1 simulations within the limits")
    rows = trep.max_rows([r], run.limits(node))
    assert rows[0][0] == "Limit" and rows[0][5] == 30.0 and (1, 5) in trep.red_cells([r], run.limits(node))
    assert run.check_limits([r], {})["text"] == ""


def test_repetition_defined_in_the_simulation_cases():
    """REQ-PERF-057: the repetition is set in each simulation case; older per-case values are kept."""
    p = {"performance": {"cases": [{"id": "C1", "thermal_repeat": "duration", "thermal_duration_h": 8},
                                   {"id": "C2", "thermal_repeat": "cycles", "thermal_cycles": 3},
                                   {"id": "C3"}, {"id": "C4", "thermal_repeat": "once", "thermal_cycles": 9}]},
         "thermal": {"cases": {"C1": {"repeat": "once", "ambient_C": 35}, "C3": {"repeat": "cycles", "cycles": 2}}}}
    o = run.case_options(p)
    assert o["C1"] == {"ambient_C": 35, "repeat": "duration", "duration_h": 8}
    assert o["C2"] == {"repeat": "cycles", "cycles": 3} and o["C3"] == {"repeat": "cycles", "cycles": 2}
    assert o["C4"] == {"repeat": "once"}
    assert run.settings(p)["cases"]["C1"]["duration_h"] == 8
    eff = run.case_settings({**run.DEFAULT_SETTINGS}, o["C1"])
    assert eff["repeat"] == "duration" and float(eff["duration_h"]) == 8


def test_pdf_table_of_maximum_temperatures_has_five_columns():
    """REQ-THERM-030: Simulation, Repetition, Ambient, Winding max, Rotor max; limits in red on the two last."""
    from simtool.thermal import report as trep
    node = {**_node(), "params": {"temp_limits": {"winding": 30}}}
    st = {**run.DEFAULT_SETTINGS, "step_s": 2.0}
    r = run.simulate(node, _constant(T=100.0), st)
    rows, red = trep.pdf_max_rows([r], run.limits(node))
    assert trep.PDF_MAX_HEAD == ["Simulation", "Repetition", "Ambient (°C)", "Winding (average) max (°C)", "Rotor max (°C)"]
    assert rows[0] == ["Limit", "", "", 30.0, "—"] and len(rows[1]) == 5 and red == {(1, 3)}


# ---------------------------------------------------------------- REQ-THERM-047, REQ-VEH-076
def test_pulse_pattern_and_braking_voltage_are_data_of_the_motor():
    node = {**_node(), "params": {"u_brake_V": 640}}
    motor = run.model_of(node)[0]
    pat, ub = run.operation(node, motor)
    assert pat == motor.patterns[0] and ub == 640.0
    assert run.operation(_node(), motor)[1] is None                       # empty: U_TRAC of the model
    assert "pulse_pattern" not in run.DEFAULT_SETTINGS and "u_brake_V" not in run.DEFAULT_SETTINGS


def test_format_10_project_moves_them_into_the_motors():
    import yaml
    from pathlib import Path
    from simtool.core.project import FORMAT_VERSION, migrate
    old = yaml.safe_load((Path(__file__).parent / "data" / "project_format10.yaml").read_text(encoding="utf-8"))
    p, notes = migrate(old)
    assert p["format_version"] == FORMAT_VERSION >= 11
    t = p["thermal"]
    assert "pulse_pattern" not in t and "u_brake_V" not in t and t["cases"] == {"C-01": {"ambient_C": 35.0}}
    mots = [n for n in p["architecture"]["nodes"] if n.get("type") == "traction_motor"]
    assert mots and all(n["params"]["pulse_pattern"] == "PAT-B" and n["params"]["u_brake_V"] == 640.0 for n in mots)
    assert any("form of the motor" in x for x in notes) and any("C-01" in x for x in notes)


# ---------------------------------------------------------------- REQ-THERM-049
def test_repetition_is_set_per_case_only():
    st = run.settings({"thermal": {"repeat": "duration", "duration_h": 8, "cycles": 4, "ambient_C": 30}})
    assert st["repeat"] == "cycles" and st["cycles"] == 1 and st["ambient_C"] == 30     # default: one time


def test_format_11_project_moves_the_repetition_into_the_cases():
    import yaml
    from pathlib import Path
    from simtool.core.project import FORMAT_VERSION, migrate
    old = yaml.safe_load((Path(__file__).parent / "data" / "project_format11.yaml").read_text(encoding="utf-8"))
    p, notes = migrate(old)
    assert p["format_version"] == FORMAT_VERSION >= 12
    assert not {"repeat", "cycles", "duration_h"} & set(p["thermal"])
    c1, c2 = p["performance"]["cases"]
    assert c1["thermal_repeat"] == "duration" and c1["thermal_duration_h"] == 8.0
    assert c2["thermal_repeat"] == "once"                                # its own choice is kept
    assert any("C-01" in x and "per simulation case" in x for x in notes)
