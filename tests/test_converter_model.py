"""Converter model file, pulse patterns against the modulation index and sampling of the references
(REQ-HARM-040, 041, 042). Every model here is invented."""
import base64
import copy
import math

import numpy as np
import pytest
from scipy.special import jv

from simtool.core import filetypes
from simtool.harmonics import converter as cv
from simtool.harmonics import convfile, convlib
from simtool.harmonics import patterns as pp

MOT = cv.MotorCircuit(Rs=0.03, Rr=0.026, Lls=4e-4, Llr=4e-4, Lm=0.0125, p=2, U_rated=500.0, f_base=60.0)
#: optimal pattern of 5 pulses around its jump at M = 1.13 (two families)
OPP5 = {"origin": "calculated", "start": "high",
        "rows": [[1.10, 76.965, 80.937], [1.12, 77.563, 81.073], [1.14, 20.160, 27.575], [1.16, 17.176, 24.366],
                 [1.18, 14.525, 21.342], [1.20, 12.025, 18.324], [1.22, 9.555, 15.155]]}


def model(**kw):
    m = {"format": "simtool-converter-1", "name": "Invented converter", "supplier": "Invented supplier",
         "source": {"document": "Invented", "revision": "B", "assumed": ["r_ce_mohm"]},
         "power": {"topology": "2L", "dead_time_us": 4.0, "min_pulse_us": 10, "V_ce0_V": 1.1, "r_ce_mohm": 1.4},
         "modulation": [{"f0_to_Hz": 24, "modulation": "svpwm", "f_sw_Hz": 750, "hyst_Hz": 2},
                        {"f0_to_Hz": 75, "modulation": "svpwm", "f_sw_Hz": 1000},
                        {"f0_to_Hz": 100, "modulation": "sync", "pulses": 9}, {"modulation": "pattern", "pattern": "OPP 5"}],
         "patterns": {"OPP 5": copy.deepcopy(OPP5)}, "sampling": {"method": "asymmetrical", "delay": 1},
         "control": {"dc_compensation": True, "control_bw_Hz": 80, "damping_S": 0.5}}
    m.update(kw)
    return m


# ----------------------------------------------------------------------------- patterns (REQ-HARM-041)
@pytest.mark.parametrize("angles, start", [([12.0, 31.0, 40.0], "high"), ([25.0, 50.0], "low"), ([15.0, 40.0, 62.0], "zero")])
def test_harmonics_of_a_pattern_are_those_of_its_waveform(angles, start):
    e, up = pp.edges(angles, start)
    u = (np.arange(720000) + 0.5) * 2 * math.pi / 720000
    o = np.argsort(np.mod(e, 2 * math.pi))
    t, r = np.mod(e, 2 * math.pi)[o], up[o]
    on = r[np.searchsorted(t, u) - 1].astype(float)                              # state after the last edge
    v = on - np.roll(on, 360000) if start == "zero" else 2 * on - 1
    for n in (1, 3, 5, 7, 11):
        assert 2 * np.mean(v * np.sin(n * u)) == pytest.approx(pp.harmonics(np.radians(angles), n, start)[0], abs=2e-5)
        assert abs(2 * np.mean(v * np.cos(n * u))) < 2e-5                         # quarter-wave symmetry


def test_the_angles_give_the_index_asked_and_never_cross_a_jump():
    p = pp.Pattern(OPP5)
    assert p.jumps == [1] and p.pulses == 5
    for M in np.linspace(1.10, 1.22, 61):
        a = p.angles(M)
        assert pp.fundamental(a) == pytest.approx(M, abs=1e-9)
        assert a[0] > 76 if M <= 1.13 else a[0] < 23                              # one family or the other, nothing between
    assert p.angles(0.9) == pytest.approx(p.angles(1.10))                         # kept inside the table


def test_a_calculated_pattern_is_the_known_optimum():
    r = pp.calculate(5, 1.0, 1.22, 0.02, gap_deg=0.6)
    assert r["origin"] == "calculated" and not pp.check({k: v for k, v in r.items() if k != "messages"}, "p")
    rows = {row[0]: row[1:] for row in r["rows"]}
    # brute force of the two angles with the fundamental imposed: nothing is better (families are kept within 3 %)
    a1 = np.radians(np.arange(0.6, 89, 0.05))
    for M in (1.0, 1.1, 1.2):
        c2 = ((M * math.pi / 4) * (1 if r["start"] == "high" else -1) - 1) / 2 + np.cos(a1)
        ok = np.abs(c2) <= 1
        grid = [pp.distortion(np.degrees([x, y]), r["start"]) for x, y in zip(a1[ok], np.arccos(c2[ok]))
                if y > x + math.radians(0.6) and y < math.radians(89.7)]
        assert pp.distortion(rows[M], r["start"]) <= min(grid) * 1.031


def test_a_calculated_three_level_pattern_starts_at_zero_and_keeps_the_minimum_angle():
    r = pp.calculate(3, 0.8, 1.0, 0.1, topology="3L-NPC", gap_deg=2.0)
    assert r["start"] == "zero" and len(r["rows"][0]) == 4
    assert min(np.diff(row[1:]).min() for row in r["rows"]) >= 2.0 - 1e-3
    with pytest.raises(ValueError, match="odd number"):
        pp.calculate(6)


@pytest.mark.parametrize("base, scale", [("six-step", 4 / math.pi), ("Udc", 2.0), (None, 1.0)])
def test_a_pasted_table_is_converted_to_the_index_and_the_unit_of_simtool(base, scale):
    lines = ["M\talpha1\talpha2"] + [f"{str(round(r[0] / scale, 6)).replace('.', ',')}\t{math.radians(r[1]):.7f}\t"
                                     f"{math.radians(r[2]):.7f}".replace(".", ",") for r in OPP5["rows"]]
    r = pp.parse_table("\n".join(lines))
    assert np.array(r["rows"]) == pytest.approx(np.array(OPP5["rows"]), abs=1e-4)
    assert any("radians" in n for n in r["notes"]) and any("index" in n for n in r["notes"]) == (base is not None)


def test_a_pasted_table_that_makes_no_sense_is_refused():
    with pytest.raises(ValueError, match="do not give the modulation index"):
        pp.parse_table("1.0 10 20 30\n1.1 11 25 31")
    with pytest.raises(ValueError, match="increase"):
        pp.parse_table("1.0 20 10")
    with pytest.raises(ValueError, match="same number"):
        pp.parse_table("1.0 20 30\n1.1 20")


def test_synthesis_with_a_pattern_table_gives_the_torque_and_the_lines_of_the_pattern():
    sp = cv.ConverterSpec("c", "C", {"pulse_patterns": {"OPP 5": OPP5}, "dead_time_us": 0, "min_pulse_us": 0},
                          [{"modulation": "pattern", "pattern": "OPP 5"}], [MOT])
    mode = sp.mode(110)
    op = cv.operating_point(MOT, 250, 3300, 750, cv.index_range(mode)[1])
    r = cv.synthesise(sp, op, 750, 3000, mode=mode)
    P = 1.5 * (op["V"] * np.conj(op["I"])).real
    assert r["P_dc_W"] == pytest.approx(P, rel=0.02)                              # the pattern is the one of the index needed
    f1 = r["window"].f1
    k = np.abs(r["I"]) > 1e-3 * np.abs(r["I"][0])
    assert all(abs(f / f1 / 6 - round(f / f1 / 6)) < 1e-6 for f in r["f"][k])     # only multiples of 6·f1


def test_npc_leg_with_a_zero_start_pattern():
    r = pp.calculate(3, 0.9, 1.0, 0.05, topology="3L-NPC")
    d = {k: v for k, v in r.items() if k != "messages"}
    sp = cv.ConverterSpec("c", "C", {"topology": "3L-NPC", "pulse_patterns": {"P": d}}, [{"modulation": "pattern", "pattern": "P"}], [MOT])
    mode = sp.mode(100)
    w = cv.make_window(100, mode, 1e-6)
    for k, leg in enumerate(cv.switches(sp, mode, w, 0.95, 0.3, None, 750)):
        v = leg[0][1].mean(w.N) - leg[1][1].mean(w.N)
        assert set(np.round(np.unique(v), 3)) >= {-1.0, 0.0, 1.0}
        x = np.fft.rfft(v) / w.N * 2 / np.sinc(np.arange(w.N // 2 + 1) / w.N)
        assert abs(x[1]) == pytest.approx(0.95, abs=1e-6)
        assert np.angle(x[1] * np.exp(-1j * math.pi / w.N)) == pytest.approx(cv.math.remainder(0.3 - 2 * math.pi * k / 3, 2 * math.pi), abs=1e-6)
        assert abs(x[5]) == pytest.approx(abs(pp.harmonics(np.radians(pp.Pattern(d).angles(0.95)), 5, "zero")[0]), abs=1e-6)


# ----------------------------------------------------------------------------- sampling (REQ-HARM-042)
@pytest.mark.parametrize("delay", [0, 1])
def test_asymmetrical_regular_sampling_equals_the_closed_form(delay):
    """Leg voltage of a sampled sinusoidal reference: (4/π)/q·J_n(q·π/2·M)·sin((m + n)·π/2), q = m + n·f1/f_c."""
    f1, ratio, M = 50.0, 15, 0.8
    sp = cv.ConverterSpec("c", "C", {"sampling": "asymmetrical", "sampling_delay": delay, "min_pulse_us": 0},
                          [{"modulation": "spwm", "f_sw_Hz": ratio * f1}], [MOT])
    mode = sp.mode(f1)
    w = cv.make_window(f1, mode, 2e-6)
    v = 2 * cv.switches(sp, mode, w, M, 0.0, None, 750)[0][0][1].mean(w.N) - 1
    x = 2 * np.fft.rfft(v) / w.N / np.sinc(np.arange(w.N // 2 + 1) / w.N)
    lines: dict = {}
    for m in range(0, 80):
        for k in [*range(-40, 0), *range(1, 41)]:
            n = k - m * ratio
            if m == 0 and k < 0:
                continue
            q = m + n / ratio
            c = (-1) ** m * 4 / math.pi / q * jv(n, q * math.pi / 2 * M) * math.sin((m + n) * math.pi / 2)   # carrier peak at 0
            lines[abs(k)] = lines.get(abs(k), 0) + c                              # the lag is compensated: all in phase
    for k, c in lines.items():
        assert abs(x[round(k * w.N0)]) == pytest.approx(abs(c), abs=3e-5), k


def test_natural_and_regular_sampling_agree_at_a_high_pulse_ratio():
    f1, M, out = 20.0, 0.9, []
    for how in ("natural", "symmetrical", "asymmetrical"):
        sp = cv.ConverterSpec("c", "C", {"sampling": how, "min_pulse_us": 0}, [{"modulation": "svpwm", "f_sw_Hz": 4000}], [MOT])
        mode = sp.mode(f1)
        w = cv.make_window(f1, mode, 1e-6)
        x = np.fft.rfft(2 * cv.switches(sp, mode, w, M, 0.4, None, 750)[0][0][1].mean(w.N) - 1) / w.N * 2
        out.append(x[w.N0])
    assert abs(out[0]) == pytest.approx(M, abs=1e-3)
    assert out[1] == pytest.approx(out[0], abs=2e-3) and out[2] == pytest.approx(out[0], abs=2e-3)      # lag compensated


# ----------------------------------------------------------------------------- model file (REQ-HARM-040)
def test_model_file_round_trip():
    text = convfile.to_yaml(model())
    assert text.startswith("#") or text.startswith("format")
    m = convfile.parse(text.encode("utf-8"), "a.simconv")
    assert m == convfile.parse(convfile.to_yaml(m).encode("utf-8"), "b.simconv")
    assert m["modulation"][-1]["pattern"] == "OPP 5" and m["patterns"]["OPP 5"]["rows"] == OPP5["rows"]
    assert filetypes.ext("converter") == ".simconv"
    assert m["name"] == "Invented converter" and m["source"]["assumed"] == ["r_ce_mohm"]


@pytest.mark.parametrize("change, words", [
    (lambda m: m["modulation"][3].update(pattern="other"), "it is not in patterns"),
    (lambda m: m["modulation"][1].update(f0_to_Hz=10), "above that of the previous"),
    (lambda m: m["modulation"][0].pop("f_sw_Hz"), "missing for the modulation"),
    (lambda m: m["patterns"]["OPP 5"]["rows"][1].__setitem__(1, 70.0), "give a fundamental of M"),
    (lambda m: m["sampling"].update(method="often"), "sampling.method"),
    (lambda m: m["power"].update(dead_time=3), "dead_time"),
    (lambda m: m["source"].update(assumed=["colour"]), "unknown key"),
    (lambda m: m.pop("name"), "name")])
def test_every_mistake_of_a_model_file_is_named(change, words):
    m = model()
    assert not convfile.check(m)
    change(m)
    assert any(words in x for x in convfile.check(m)), convfile.check(m)


def test_model_replaces_the_typed_data_but_not_those_of_the_unit():
    e = convfile.effective({"dead_time_us": 9, "carrier_group": "A", "speed_factor": 1.01, "converter_model": model()})
    assert e["dead_time_us"] == 4.0 and e["sampling"] == "asymmetrical" and e["carrier_group"] == "A" and e["speed_factor"] == 1.01
    p = {**convfile.to_params(model())}
    m = convfile.from_params(p, "Copy", "Invented supplier", {"document": "Invented"})
    assert not convfile.check(m)
    assert m["modulation"] == convfile.parse(convfile.to_yaml(model()).encode())["modulation"]
    assert m["power"]["V_ce0_V"] == 1.1 and m["control"]["control_bw_Hz"] == 80


def test_library_and_routes(tmp_path, monkeypatch):
    from simtool.app import api
    monkeypatch.setenv("SIMTOOL_USER_DIR", str(tmp_path))
    data = base64.b64encode(convfile.to_yaml(model()).encode()).decode()
    r = api.converter_model_import("a.simconv", data)
    assert r["model"]["name"] == "Invented converter" and [x["name"] for x in r["library"]] == ["Invented converter"]
    assert r["library"][0]["figures"]["patterns"] == 1 and r["library"][0]["supplier"] == "Invented supplier"
    assert api.converter_model_import("a.simconv", data)["exists"]
    assert api.converter_model_import("a.simconv", data, True)["model"]
    assert api.converter_model_get("Invented converter")["model"] == r["model"]
    c = api.converter_model_check({"converter_model": r["model"]})
    assert not c["problems"] and [x["to_Hz"] for x in c["ranges"]] == [24, 75, 100, None] and c["patterns"]["OPP 5"]["pulses"] == 5
    assert api.converter_model_check({"modulation_table": [{"modulation": "pattern", "pattern": "none"}]})["problems"]
    with pytest.raises(api.UserError):
        api.converter_model_import("b.simconv", base64.b64encode(b"format: simtool-converter-1\nname: x\n").decode())
    convlib.delete("Invented converter")
    assert not convlib.models()


# ----------------------------------------------------------------------------- every operating point (REQ-HARM-043)
@pytest.fixture(scope="module")
def project():
    from simtool.app import api
    p = copy.deepcopy(api.load_example("example_project.yaml")["project"])
    for n in p["architecture"]["nodes"]:
        if n["type"] == "traction_inverter":
            n["params"]["converter_model"] = model(modulation=[
                {"f0_to_Hz": 60, "modulation": "svpwm", "f_sw_Hz": 1000}, {"modulation": "sync", "pulses": 9}])
    p["emc"]["line_report"] = {"sweep_speeds": 5, "sweep_efforts": "100, -100", "C_tol_pct": -10}
    return p


@pytest.fixture(scope="module")
def swept(project):
    from simtool.harmonics import linereport as lr
    return lr.compute(project, project["emc"]["requirements"])


def test_sweep_keeps_the_worst_point_of_every_band(project, swept):
    from simtool.harmonics import hifi
    from simtool.harmonics import linereport as lr
    from simtool.harmonics.emc import evaluate_spectrum
    sw = swept["sweep"]
    assert sw["n_ok"] == len(sw["points"]) > 10 and {p["range"] for p in sw["points"]} == {0, 1}
    assert sw["corners"] == ["nominal", "C -10 %"]
    req = next(r for r in project["emc"]["requirements"] if r["quantity"] == "line_current")
    b = min(sw["bands"], key=lambda x: x["margin_dB"])
    p = sw["points"][b["point"]]
    # the same point calculated on its own, with its input circuit, gives the value of the table
    s = {**lr.settings(project), "speed_kmh": p["speed_kmh"], "effort_pct": p["effort_pct"], "op_input": "vehicle"}
    st = sw["setups"][b["corner"]]
    r = hifi.compute_point(project, s, st)
    v = next(e["value"] for e in evaluate_spectrum(r["f"][1:], r["line"][1:], req) if e["f_c_Hz"] == b["f_c_Hz"])
    assert v == pytest.approx(b["value"], rel=0.01)
    assert swept["settings"]["speed_kmh"] == pytest.approx(p["speed_kmh"])


def test_tolerance_changes_the_filter_as_expected(project):
    from simtool.harmonics import hifi
    from simtool.harmonics import linereport as lr
    st = hifi.setup(project, lr.settings(project))
    t = hifi.with_tolerance(st, -10, 5)
    C = sum(x["C"] for x in st.circuit.shunts.values())
    assert sum(x["C"] for x in t.circuit.shunts.values()) == pytest.approx(0.9 * C)
    L = [b["L"] for b in st.circuit.branches if b["kind"] == "line_filter"]
    assert [b["L"] for b in t.circuit.branches if b["kind"] == "line_filter"] == pytest.approx([1.05 * x for x in L])
    with pytest.raises(ValueError):
        hifi.with_tolerance(st, -100)


def test_reports_of_the_sweep(project, swept):
    import io

    import openpyxl
    from simtool.app import api
    from simtool.harmonics import linereport as lr
    out = api.line_report(project)
    assert out["sweep"]["n_ok"] == swept["sweep"]["n_ok"] and len(out["sweep"]["rows"]) == 3
    assert lr.pdf_hifi(project, swept).startswith(b"%PDF")
    wb = openpyxl.load_workbook(io.BytesIO(api.line_excel(project)))
    assert {"Worst case", "Operating points", "Data origin"} <= set(wb.sheetnames)


@pytest.mark.parametrize("bad", ["100, x", "", "150"])
def test_wrong_efforts_are_refused(bad):
    from simtool.harmonics import hifi
    with pytest.raises(ValueError):
        hifi.efforts({"sweep_efforts": bad})


def test_braking_at_high_speed_never_passes_the_pull_out_point():
    """Beyond the pull-out torque the equations have a second solution with a huge slip and a stator frequency near zero:
    it is refused, and the envelope is limited to what the motor can give."""
    for T in (-1200.0, 1200.0):
        n, best = 5400.0, 0.0
        for k in np.linspace(0.02, 1, 50):
            try:
                op = cv.operating_point(MOT, k * T, n, 750.0, 2 / math.sqrt(3))
            except ValueError:
                break
            best = k * T
            assert abs(op["slip_Hz"]) < 0.25 * op["f1_Hz"] and op["model_check"] < 1e-6
        # analytical pull-out torque of the equivalent circuit at the stator frequency of the last point (Rs neglected)
        w1, V = 2 * math.pi * op["f1_Hz"], op["V_peak"]
        sig = 1 - MOT.Lm ** 2 / (MOT.Ls * MOT.Lr)
        T_max = 1.5 * MOT.p * (V / w1) ** 2 * (1 - sig) / (2 * sig * MOT.Ls)
        assert 0 < abs(best) < abs(T) and abs(best) == pytest.approx(T_max, rel=0.12)
