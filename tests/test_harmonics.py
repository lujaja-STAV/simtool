"""Network model tests: cases with an analytical solution and physical consistency."""
import math
from pathlib import Path

import numpy as np
import pytest

from simtool.harmonics import ConductorSet, DCLoadFlow, HarmonicSolver, RailNetwork, load_case, run_case
from simtool.harmonics.components import (Branch, ImpedanceBond, InsulatedJoint, LineSection, Substation,
                                TrackCircuitReceiver, TrackCircuitTransmitter, Vehicle)
from simtool.core.impedance import Capacitor, Parallel, Resistor, Series, Inductor, parse_impedance, q
from simtool.harmonics.rectifier import Bridge, GridSupply, Rectifier

EXAMPLE = Path(__file__).parent / "data" / "network_v0_1.yaml"


def cs3(skin=0.02, rail2_R=0.029):
    return ConductorSet.from_dict({
        "names": ["ocl", "rail1", "rail2"],
        "R_dc_ohm_per_km": {"ocl": 0.025, "rail1": 0.029, "rail2": rail2_R},
        "skin_ohm_per_km_sqrtHz": {"rail1": skin, "rail2": skin},
        "L_mH_per_km": [[1.6, 0.8, 0.8], [0.8, 1.6, 1.1], [0.8, 1.1, 1.6]],
        "to_earth_resistance_ohm_km": {"rail1": 20, "rail2": 20},
        "between_resistance_ohm_km": [["rail1", "rail2", 5]],
        "C_to_earth_nF_per_km": {"ocl": 10},
    })


# ------------------------------------------------------------------ impedances
def test_quantities():
    assert q("4 mH") == pytest.approx(4e-3)
    assert q("70.4 uF") == pytest.approx(70.4e-6)
    assert q("600 kW") == pytest.approx(6e5)
    assert q("2 mOhm") == pytest.approx(2e-3)
    assert q("8 km") == pytest.approx(8000)
    assert q("500 m") == pytest.approx(500)


def test_impedance_tree():
    z = parse_impedance({"R": 1, "L": "1 mH", "C": "10 uF"})
    f0 = 1 / (2 * math.pi * math.sqrt(1e-3 * 10e-6))
    assert z.Z(f0) == pytest.approx(1 + 0j, abs=1e-9)
    assert Capacitor(1e-6).Y(0.0) == 0j                       # DC: open
    p = Parallel([Resistor(2), Resistor(2)])
    assert p.Z(50) == pytest.approx(1)
    assert len(Series([Resistor(1), Parallel([Inductor(1e-3), Capacitor(1e-6)])]).primitives()) == 3


# ------------------------------------------------------------------ lines
@pytest.mark.parametrize("f", [0.0, 50.0, 600.0, 5000.0])
def test_exact_line_matches_pi_cascade(f):
    cs = cs3()
    nodes_l, nodes_r = ["a", "b", "c"], ["d", "e", "g"]
    ex = LineSection(cs, 0, 2000, nodes_l, nodes_r, "exact")
    pi = LineSection(cs, 0, 2000, nodes_l, nodes_r, "pi", pi_cells_per_km=400)
    Y11e, Y12e = ex.blocks(f)
    Y11p, Y12p = pi.blocks(f)
    assert np.allclose(Y11e, Y11p, rtol=2e-3, atol=1e-6 * np.abs(Y11e).max())
    assert np.allclose(Y12e, Y12p, rtol=2e-3, atol=1e-6 * np.abs(Y12e).max())


def test_single_conductor_line_analytic():
    """A single-conductor line satisfies Y11 = coth(γl)/Z0, Y12 = −csch(γl)/Z0."""
    cs = ConductorSet(["w"], [0.03e-3], [0], [0], [[1e-6]], [[1e-4 / 1000]], [[0]])
    f, l = 1000.0, 3000.0
    Z = cs.Zp(f)[0, 0]
    Y = cs.Yp(f)[0, 0]
    g = np.sqrt(Z * Y)
    Z0 = np.sqrt(Z / Y)
    Y11, Y12 = LineSection(cs, 0, l, ["a"], ["b"]).blocks(f)
    assert Y11[0, 0] == pytest.approx(1 / (Z0 * np.tanh(g * l)), rel=1e-9)
    assert Y12[0, 0] == pytest.approx(-1 / (Z0 * np.sinh(g * l)), rel=1e-9)


# ------------------------------------------------------------------ rectifier
def test_six_pulse_ideal_ripple():
    b = Bridge(U_ll=607)
    f, E = Rectifier([b]).harmonics(0.0, 1300)
    peak = np.abs(E) * math.sqrt(2) / b.Vd0
    for n in (6, 12):
        assert peak[f == 50 * n][0] == pytest.approx(2 / (n * n - 1), rel=1e-4)


def test_overlap_mean_voltage_and_sixth_harmonic():
    xc, Id = 0.015, 1000.0
    b = Bridge(U_ll=607, X_c=(xc,) * 3)
    r = Rectifier([b])
    _, _, vo = r.waveform(Id)
    assert vo.mean() == pytest.approx(b.Vd0 - 3 * xc * Id / math.pi, rel=2e-4)
    mu, n = math.radians(b.overlap_deg(Id)), 6
    a, c = math.cos((n + 1) * mu / 2), math.cos((n - 1) * mu / 2)
    theory = math.sqrt((n - 1) ** 2 * a * a + (n + 1) ** 2 * c * c
                       - 2 * (n - 1) * (n + 1) * a * c * math.cos(mu)) / (n * n - 1)
    f, E = r.harmonics(Id, 400)
    assert abs(E[f == 300][0]) * math.sqrt(2) / b.Vd0 == pytest.approx(theory, rel=5e-3)


def test_twelve_pulse_cancels_sixth_unless_unbalanced():
    ok = Rectifier([Bridge(607, 0, (0.015,) * 3), Bridge(607, 30, (0.015,) * 3)])
    f, E = ok.harmonics(800, 700)
    assert 300 not in f or abs(E[f == 300][0]) < 1e-3
    bad = Rectifier([Bridge(607, 0, (0.015,) * 3), Bridge(607, 29.0, (0.018,) * 3)])
    f, E = bad.harmonics(800, 700)
    assert abs(E[f == 300][0]) > 0.5                          # residual sixth


def test_negative_sequence_gives_second_harmonic():
    b = Bridge(U_ll=607)
    f, E = Rectifier([b], grid=GridSupply(u_neg=0.02)).harmonics(0.0, 150)
    assert abs(E[f == 100][0]) * math.sqrt(2) / b.Vd0 == pytest.approx(0.02, rel=0.05)


# ------------------------------------------------------------------ simple network
def simple_line(elements, cs=None, length=4000.0, **kw):
    return RailNetwork(cs or cs3(), 0, length, elements, **kw)


def ideal_ss(name, x, U0=800.0, Ri=0.01):
    return Substation.from_dict({"name": name, "x_m": x, "U0_V": U0, "R_i_ohm": Ri}, GridSupply())


def test_dc_two_substations_analytic():
    """Vehicle between two equal substations: the sharing follows the resistance of each side."""
    cs = ConductorSet.from_dict({"names": ["ocl", "rail1", "rail2"],
                                 "R_dc_ohm_per_km": {"ocl": 0.03, "rail1": 0.04, "rail2": 0.04},
                                 "L_mH_per_km": [[1.6, 0.8, 0.8], [0.8, 1.6, 1.1], [0.8, 1.1, 1.6]]})
    v = Vehicle(name="V", x=1000.0, P=0.0, P_aux=0.0)
    net = simple_line([ideal_ss("A", 0.0), ideal_ss("B", 4000.0), v], cs)
    v.P = 800 * 500.0                         # ~500 A
    dc = DCLoadFlow(net).solve()
    assert dc.converged
    ia, ib = dc.element("A")["I_rectifier"], dc.element("B")["I_rectifier"]
    r_loop = 0.03e-3 + 0.04e-3 / 2            # Ω/m, catenary + two rails in parallel
    Ra, Rb = 0.01 + r_loop * 1000, 0.01 + r_loop * 3000
    assert ia / ib == pytest.approx(Rb / Ra, rel=1e-3)
    assert ia + ib == pytest.approx(dc.element("V")["I_pantograph"], rel=1e-6)


def test_regeneration_blocks_diode():
    v = Vehicle(name="V", x=2000.0, P=-600e3)
    net = simple_line([ideal_ss("A", 0.0, Ri=0.02), v])
    dc = DCLoadFlow(net).solve()
    assert dc.element("A")["conducting"] == 0.0
    assert dc.element("V")["U_pantograph"] > 800


# ------------------------------------------------------------------ track circuit
def track_circuit_net(asym=0.0, train_inside=False, rail2_R=0.029):
    els = [
        Substation.from_dict({"name": "SS", "x_m": 0, "rectifier": {"bridges": [
            {"U_ll_V": 607, "X_c_ohm": 0.015}]}, "operating_current_A": 600}, GridSupply()),
        Vehicle(name="V", x=1500.0, admittance=parse_impedance({"R": 0.03, "L": "4 mH", "C": "5 mF"})),
        InsulatedJoint(name="J1", x=2000.0), InsulatedJoint(name="J2", x=2600.0),
        ImpedanceBond(name="B1L", x=2000.0, a="rail1:L", b="rail2:L"),
        ImpedanceBond(name="B1R", x=2000.0, a="rail1:R", b="rail2:R"),
        ImpedanceBond(name="B2L", x=2600.0, a="rail1:L", b="rail2:L", asymmetry=asym),
        ImpedanceBond(name="B2R", x=2600.0, a="rail1:R", b="rail2:R"),
        Branch(name="U1", a="B1L.c", b="B1R.c", impedance=Resistor(1e-4)),
        Branch(name="U2", a="B2L.c", b="B2R.c", impedance=Resistor(1e-4)),
        TrackCircuitTransmitter(name="TX", x=2000.0, a="rail1:R", b="rail2:R",
                                impedance=Resistor(0.5), source={1000.0: 2.0 + 0j}, result_name="I_emisor"),
        TrackCircuitReceiver(name="RX", x=2600.0, a="rail1:L", b="rail2:L",
                             impedance=Resistor(1.0), result_name="I_receiver"),
    ]
    if train_inside:
        els.append(Vehicle(name="T", x=2300.0))
    return simple_line(els, cs=cs3(rail2_R=rail2_R))


def test_symmetric_track_has_no_interference():
    net = track_circuit_net()
    sol = HarmonicSolver(net).solve(freqs=[300.0, 600.0])
    assert np.abs(sol.element("RX")["I_receiver"]).max() < 1e-8


def test_asymmetry_creates_interference():
    net = track_circuit_net(asym=0.05)
    sol = HarmonicSolver(net).solve(freqs=[300.0])
    assert np.abs(sol.element("RX")["I_receiver"]).max() > 1e-5


def test_train_shunts_track_circuit():
    free = HarmonicSolver(track_circuit_net()).solve(freqs=[1000.0]).element("RX")["I_receiver"]
    occ = HarmonicSolver(track_circuit_net(train_inside=True)).solve(freqs=[1000.0]).element("RX")["I_receiver"]
    assert abs(occ[0]) < 0.05 * abs(free[0])


def test_reciprocity():
    net = track_circuit_net(asym=0.05)
    hs = HarmonicSolver(net)
    a, b = "ocl@1500", "rail1@4000"
    z_ab = hs.impedance_scan([800.0], (a, "earth"))
    # transfer: inject at a and measure at b, and the other way round
    from simtool.harmonics.solver import _solve, _voltage_fn
    st = hs.stamps(800.0, sources=False)
    ka, kb = net.resolve(a, None), net.resolve(b, None)
    vab = _voltage_fn(net, _solve(net, st, {ka: 1.0}))(kb)
    vba = _voltage_fn(net, _solve(net, st, {kb: 1.0}))(ka)
    assert vab == pytest.approx(vba, rel=1e-6)
    assert abs(z_ab[0]) > 0


# ------------------------------------------------------------------ references
def test_joint_requires_side():
    with pytest.raises(ValueError, match="give"):
        simple_line([InsulatedJoint(name="J", x=1000.0),
                     TrackCircuitReceiver(name="RX", x=1000.0, a="rail1", b="rail2",
                                          impedance=Resistor(1))])


def test_unknown_internal_node():
    with pytest.raises(KeyError):
        simple_line([ImpedanceBond(name="B", x=1000.0),
                     Branch(name="X", a="B.z", b="earth", impedance=Resistor(1))])


# ------------------------------------------------------------------ complete example
def test_example_runs_and_conserves_current(tmp_path):
    net, cfg = load_case(EXAMPLE)
    res = run_case(net, cfg, tmp_path, plots=False)
    ss = sum(res.dc.element(s.name)["I_rectifier"] for s in net.of_type(Substation))
    veh = sum(res.dc.element(v.name)["I_pantograph"] for v in net.of_type(Vehicle))
    assert res.dc.converged
    assert ss == pytest.approx(veh, abs=0.01)
    assert (tmp_path / "results.mat").exists()
    assert len(res.harmonic.freqs) > 10


def test_catenary_capacitance_is_distributed_to_earth():
    """REQ-HARM-014: C' of the catenary goes to the shunt admittance of the line (shared by the catenary
    conductors), never as a lumped element; it changes the impedance only at high frequency."""
    from simtool.app import api
    from simtool.harmonics.project_net import network_case, _apply_line
    case = {"conductors": {"names": ["ocl1", "ocl2", "rail1"], "L_mH_per_km": [[1.6, 0.8, 0.8], [0.8, 1.6, 0.8],
                                                                                [0.8, 0.8, 1.6]]},
            "line": {"catenary": {"C_nF_per_km": 12}}}
    _apply_line(case)
    assert case["conductors"]["C_to_earth_nF_per_km"] == {"ocl1": 6.0, "ocl2": 6.0}
    project = api.load_example("example_project.yaml")["project"]
    c = network_case(project)
    ocl = [n for n in c["conductors"]["names"] if n.startswith("ocl")]
    assert sum(c["conductors"]["C_to_earth_nF_per_km"][n] for n in ocl) == pytest.approx(12)
    cs = ConductorSet.from_dict(c["conductors"])
    i = cs.names.index(ocl[0])
    assert cs.Yp(1000.0)[i, i].imag == pytest.approx(2 * math.pi * 1000 * 12e-9 / len(ocl) / 1000)
