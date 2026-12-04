"""Input circuit of the vehicle from the connections of the architecture (REQ-HARM-024): series, parallel and mixed
arrangements against their analytical solution."""
import math

import numpy as np
import pytest

from simtool.vehicle import cables as cab
from simtool.vehicle import input_circuit as ic


def arch(filters, links, dc_C=0.0, inverters=1, extra_nodes=()):
    """filters: {id: (L_mH, R_mohm, C_mF)}; links: (a, port_a, b, port_b[, cable])."""
    nodes = [{"id": "pt", "type": "pantograph", "name": "Pantograph", "params": {}}]
    for k, (L, R, C) in filters.items():
        nodes.append({"id": k, "type": "line_filter", "name": k, "params": {"L_mH": L, "R_mohm": R, "C_mF": C}})
    nodes.append({"id": "dc", "type": "dc_link", "name": "DC link", "params": {"C_mF": dc_C}})
    for i in range(inverters):
        nodes.append({"id": f"inv{i}", "type": "traction_inverter", "name": f"Inv{i}", "params": {}})
    nodes += list(extra_nodes)
    ls = []
    for k, l in enumerate(links):
        d = {"id": f"l{k}", "from": {"node": l[0], "port": l[1]}, "to": {"node": l[2], "port": l[3]}}
        if len(l) > 4:
            d["cable"] = l[4]
        ls.append(d)
    return {"architecture": {"nodes": nodes, "links": ls}}


F = np.array([5.0, 30.6, 100.0, 750.0, 3000.0])
W = 2 * np.pi * F


def z_rl(R, L):
    return R + 1j * W * L


def z_c(C):
    return 1 / (1j * W * C)


def test_single_filter_and_dc_link():
    p = arch({"f1": (4, 30, 0)}, [("pt", "out", "f1", "in"), ("f1", "out", "dc", "a"), ("dc", "b", "inv0", "dc")], dc_C=5)
    c = ic.build(p)
    assert c.Z_array(F) == pytest.approx(z_rl(0.03, 4e-3) + z_c(5e-3), rel=1e-9)
    r = c.reduce()
    assert r["reducible"] and r["L_mH"] == pytest.approx(4) and r["C_mF"] == pytest.approx(5)
    assert c.resonance_Hz() == pytest.approx(1 / (2 * math.pi * math.sqrt(4e-3 * 5e-3)), rel=1e-6)


def test_two_identical_filters_in_parallel_authors_case():
    """Two LC filters of 3 mH and 9 mF in parallel: 1.5 mH, 18 mF, resonance about 30.6 Hz (not 6 mH, 18 mF, 15.2 Hz)."""
    p = arch({"f1": (3, 30, 9), "f2": (3, 30, 9)},
             [("pt", "out", "f1", "in"), ("pt", "out", "f2", "in"), ("f1", "out", "dc", "a"), ("f2", "out", "dc", "c"),
              ("dc", "b", "inv0", "dc")])
    c = ic.build(p)
    r = c.reduce()
    assert r["reducible"] and r["L_mH"] == pytest.approx(1.5) and r["C_mF"] == pytest.approx(18) \
        and r["R_ohm"] == pytest.approx(0.015)
    assert c.resonance_Hz() == pytest.approx(30.6, abs=0.1)
    assert c.Z_array(F) == pytest.approx(z_rl(0.015, 1.5e-3) + z_c(18e-3), rel=1e-9)
    assert any("parallel" in s for s in r["steps"]) and not r["warnings"]


def test_filters_in_series_add_and_only_the_last_capacitance_is_across_the_bus():
    p = arch({"f1": (3, 30, 0), "f2": (2, 20, 0)},
             [("pt", "out", "f1", "in"), ("f1", "out", "f2", "in"), ("f2", "out", "dc", "a"), ("dc", "b", "inv0", "dc")],
             dc_C=6)
    c = ic.build(p)
    assert c.Z_array(F) == pytest.approx(z_rl(0.05, 5e-3) + z_c(6e-3), rel=1e-9)
    r = c.reduce()
    assert r["reducible"] and r["L_mH"] == pytest.approx(5) and r["R_ohm"] == pytest.approx(0.05)
    assert any("series" in s for s in r["steps"])


def test_mixed_filter_in_parallel_with_filter_and_cable_in_series():
    lib = cab.library()
    cable = {"name": "W1", "type": lib[0]["name"], "length_m": 20, "parallel": 1, "poles": 1, "return": True}
    e = cab.equivalent(cable, None, lib)
    p = arch({"f1": (3, 30, 0), "f2": (3, 30, 0)},
             [("pt", "out", "f1", "in"), ("pt", "out", "f2", "in", cable), ("f1", "out", "dc", "a"),
              ("f2", "out", "dc", "c"), ("dc", "b", "inv0", "dc")], dc_C=10)
    c = ic.build(p)
    z1 = z_rl(0.03, 3e-3)
    z2 = z_rl(0.03 + e["R_loop_ohm"], 3e-3 + e["L_loop_uH"] * 1e-6)
    assert c.Z_array(F) == pytest.approx(1 / (1 / z1 + 1 / z2) + z_c(10e-3), rel=1e-9)
    assert c.n_cables == 1
    # the transfer function: converters inject at the DC bus, the pantograph is short-circuited
    H = c.transfer(F)
    zb = 1 / (1 / z1 + 1 / z2)
    # the short-circuit termination is 1e-6 ohm (not exactly zero), hence the tolerance
    assert H == pytest.approx(z_c(10e-3) / (z_c(10e-3) + zb), rel=1e-4)
    # closed on a line impedance R + jωL
    Ht = c.transfer(F, 0.5, 2e-3)
    assert Ht == pytest.approx(z_c(10e-3) / (z_c(10e-3) + zb + z_rl(0.5, 2e-3)), rel=1e-4)
    assert c.transfer([0.0])[0] == 1.0


def test_multi_stage_circuit_is_solved_as_drawn_and_flagged():
    """A filter capacitance before a second filter: two capacitor nodes, no single-stage equivalent."""
    p = arch({"f1": (3, 30, 4), "f2": (2, 20, 0)},
             [("pt", "out", "f1", "in"), ("f1", "out", "f2", "in"), ("f2", "out", "dc", "a"), ("dc", "b", "inv0", "dc")],
             dc_C=6)
    c = ic.build(p)
    z_second = z_rl(0.02, 2e-3) + z_c(6e-3)
    z_after = 1 / (1 / z_c(4e-3) + 1 / z_second)
    assert c.Z_array(F) == pytest.approx(z_rl(0.03, 3e-3) + z_after, rel=1e-9)
    r = c.reduce()
    assert not r["reducible"] and r["warnings"] and r["C_mF"] == pytest.approx(10)


def test_elements_not_connected_to_the_pantograph_are_left_out_with_a_warning():
    p = arch({"f1": (3, 30, 0), "f2": (3, 30, 5)},
             [("pt", "out", "f1", "in"), ("f1", "out", "dc", "a"), ("dc", "b", "inv0", "dc")], dc_C=5)
    c = ic.build(p)
    assert c.reduce()["C_mF"] == pytest.approx(5) and any("f2" in w for w in c.warnings)
    assert c.Z_array(F) == pytest.approx(z_rl(0.03, 3e-3) + z_c(5e-3), rel=1e-9)


def test_errors():
    with pytest.raises(ValueError, match="pantograph"):
        ic.build({"architecture": {"nodes": [{"id": "dc", "type": "dc_link", "params": {}}], "links": []}})
    p = arch({"f1": (3, 30, 0)}, [("pt", "out", "f1", "in")], dc_C=0)
    with pytest.raises(ValueError, match="no capacitance"):
        ic.build(p)


def test_vehicle_input_page_and_network_use_the_same_circuit():
    from simtool.app import api
    from simtool.harmonics.project_net import vehicle_input
    p = arch({"f1": (3, 30, 9), "f2": (3, 30, 9)},
             [("pt", "out", "f1", "in"), ("pt", "out", "f2", "in"), ("f1", "out", "dc", "a"), ("f2", "out", "dc", "c"),
              ("dc", "b", "inv0", "dc")])
    vi = api.harm_vehicle_input(p)
    assert vi["L_mH"] == pytest.approx(1.5) and vi["C_mF"] == pytest.approx(18) and vi["reducible"]
    assert vi["resonance_Hz"] == pytest.approx(30.6, abs=0.1) and vi["steps"]
    z = vehicle_input(p)["impedance"]
    assert z.Z(100.0) == pytest.approx(complex(0.015, 2 * math.pi * 100 * 1.5e-3 - 1 / (2 * math.pi * 100 * 18e-3)), rel=1e-9)


def test_removed_switching_components_open_with_the_circuit_unchanged():
    """REQ-VEH-051: a project that still has a fuse, main contactor and a pre-charge branch (removed component types)
    opens without error, the components are replaced by direct connections and the input impedance is unchanged."""
    from simtool.core.project import normalize
    base = arch({"f": (4, 30, 0)}, [("pt", "out", "f", "in"), ("f", "out", "dc", "a"), ("dc", "b", "inv0", "dc")],
                dc_C=8)
    extra = [{"id": "fu", "type": "fuse", "name": "F1", "params": {}},
             {"id": "mc", "type": "main_contactor", "name": "K1", "params": {}},
             {"id": "pc", "type": "precharge_contactor", "name": "K2", "params": {}},
             {"id": "pr", "type": "precharge_resistor", "name": "R1", "params": {}}]
    full = arch({"f": (4, 30, 0)}, [("pt", "out", "fu", "in"), ("fu", "out", "f", "in"), ("f", "out", "mc", "in"),
                                    ("mc", "out", "dc", "a"), ("f", "out", "pc", "in"), ("pc", "out", "pr", "in"),
                                    ("pr", "out", "dc", "a"), ("dc", "b", "inv0", "dc")], dc_C=8, extra_nodes=extra)
    opened = normalize(full)
    types = {n["type"] for n in opened["architecture"]["nodes"]}
    assert not types & {"fuse", "main_contactor", "precharge_contactor", "precharge_resistor"}
    assert np.allclose(ic.build(base).Z_array(F), ic.build(opened).Z_array(F))


def test_cable_capacitance_half_at_each_end(monkeypatch):
    """REQ-HARM-023: the shield capacitance of a cable is split in two halves at its ends (π model)."""
    from simtool.vehicle import cables as cab
    monkeypatch.setattr(cab, "library", lambda: [{"name": "SH", "section_mm2": 95, "R20_ohm_per_km": 0.2,
                                                   "L_uH_per_m": 0.5, "C_nF_per_km": 400, "shielded": True}])
    cable = {"type": "SH", "length_m": 50, "parallel": 1, "poles": 1}
    p = arch({"f": (4, 30, 0)}, [("pt", "out", "f", "in"), ("f", "out", "dc", "a", cable), ("dc", "b", "inv0", "dc")],
             dc_C=8)
    c = ic.build(p)
    C_cable = 400e-9 * 0.05
    assert c.total_C() == pytest.approx(8e-3 + C_cable, rel=1e-9)
    assert any("half C" in n for s in c.shunts.values() for n in s["names"])
