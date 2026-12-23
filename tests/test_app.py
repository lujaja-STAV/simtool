"""Application layer: API without server, local HTTP server and project file compatibility."""
import base64
import io
import json
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import pytest
import yaml

from simtool import __version__
from simtool.app import api
from simtool.app.server import start
from simtool.core.library import ARCHITECTURE
from simtool.core.project import FORMAT_VERSION, normalize

DATA = Path(__file__).parent / "data"


@pytest.fixture(scope="module")
def project():
    return api.load_example("example_project.yaml")["project"]


def test_info_and_library():
    i = api.info()
    assert i["version"] == __version__ and i["format_version"] == FORMAT_VERSION
    assert {m["id"] for m in i["modules"]} >= {"vehicle", "performance", "harmonics", "auxiliaries", "battery"}
    lib = api.library()
    for c in lib["architecture"]:
        ids = [p["id"] for p in c["ports"]]
        assert len(ids) == len(set(ids)), c["type"]
    assert set(lib["case_choices"]) <= set(lib["case_fields"])


def test_project_from_0_2_opens_and_runs():
    r = api.open_project((DATA / "project_v0_2.yaml").read_text(encoding="utf-8"))
    p = r["project"]
    assert p["format_version"] == FORMAT_VERSION and r["notes"]
    assert len(p["vehicle"]["axles"]) == 6
    assert p["performance"]["tracks"] and p["performance"]["cases"]
    assert {v["name"] for v in p["harmonics"]["vehicles"]} == {"V1", "V2", "V3"}
    assert not any(n["type"] in ("aux_bus", "lv_bus") for n in p["architecture"]["nodes"])
    assert api.harm_run(p)["dc"]["converged"]
    assert api.perf_static(p)["n_total"] == 7


def test_network_file_from_0_1_opens_as_project():
    p = api.open_project((DATA / "network_v0_1.yaml").read_text(encoding="utf-8"))["project"]
    assert p["harmonics"]["conductors"]["names"] == ["ocl", "rail1", "rail2"]


def test_newer_format_is_refused(project):
    newer = {**project, "format_version": FORMAT_VERSION + 1}
    with pytest.raises(api.UserError, match="newer"):
        api.open_project(api.dump_yaml(newer))


def test_example_architecture_links_are_valid(project):
    lib = {c["type"]: {p["id"] for p in c["ports"]} for c in ARCHITECTURE}
    nodes = {n["id"]: n for n in project["architecture"]["nodes"]}
    for link in project["architecture"]["links"]:
        for end in ("from", "to"):
            n = nodes[link[end]["node"]]
            assert link[end]["port"] in lib[n["type"]]


def test_vehicle_endpoints(project):
    i = api.vehicle_info(project)
    assert not i["errors"] and len(i["cars"]) == 3 and len(i["motors"]) == 4
    assert sum(1 for c in i["cars"] for b in c["bogies"] for a in b["axles"] if a["motor"]) == 4
    c = api.perf_curves(project, "AW2", "mc1_out")
    assert c["summary"]["n_traction"] == 2 and len(c["figures"]) >= 2


def test_performance_endpoints(project):
    s = api.perf_static(project)
    assert s["n_total"] == len(project["performance"]["requirements"])
    r = api.perf_run(project)
    assert len(r["cases"]) == len(project["performance"]["cases"]) and not any("error" in c for c in r["cases"])
    assert r["focus"] == project["performance"]["cases"][0]["id"]
    d = r["detail"]                                             # REQ-PERF-022: series and timetables of the case
    assert len(d["series"]["t"]) == len(d["series"]["v"]) > 100 and d["series"]["v"][0] == 0
    assert len(d["arrivals"]) == len(d["sections"]) + 1 and d["arrivals"][0][4] == "00:00:00"
    assert api.perf_case(project, "C-02")["detail"]["case"]["id"] == "C-02"
    assert api.perf_export(project)[:2] == b"PK"
    pdf = api.perf_pdf(project, ["C-01", "C-02"], ["summary", "speed_distance", "comparison"])
    assert pdf[:4] == b"%PDF"
    f = api.track_figure(project, project["performance"]["tracks"][0]["id"])
    assert f["figure"]["svg"].startswith("<svg")


def test_track_upload():
    b64 = base64.b64encode(api.track_template()).decode()
    tracks = api.track_parse(b64)["tracks"]
    assert [t["name"] for t in tracks] == ["Line 1 outbound", "Line 1 inbound", "Line A outbound", "Line A inbound"]
    assert [t["name"] for t in api.new_project()["project"]["performance"]["tracks"]] == ["Line A outbound", "Line A inbound"]


def test_harmonics_run_with_emc(project):
    r = api.harm_run(project)
    assert r["dc"]["converged"] and len(r["dc"]["vehicles"]) == 3
    assert {e["id"] for e in r["emc"]} == {q["id"] for q in project["emc"]["requirements"]}
    assert {"EMC requirements", "Vehicle spectra"} <= {f["group"] for f in r["figures"]}
    assert all(f["svg"].startswith("<svg") for f in r["figures"])


def test_vehicle_impedance_from_architecture(project):
    vi = api.harm_vehicle_input(project)
    assert vi["L_mH"] == pytest.approx(4 + 0.036) and vi["C_mF"] == 5     # line filter + loop of the 18 m line cable
    assert vi["cables"] == 1
    r = api.harm_vehicle(project, "V1")
    assert 30 < r["resonance_Hz"] < 40              # 1 / (2π√(LC)) ≈ 35.6 Hz


def test_simple_catenary_fields_change_the_result(project):
    p = json.loads(json.dumps(project))
    u0 = api.harm_run(p)["dc"]["vehicles"][0]["U"]
    p["harmonics"]["line"]["catenary"]["R_ohm_per_km"] = 0.1
    assert api.harm_run(p)["dc"]["vehicles"][0]["U"] < u0 - 10


def test_measurement_and_emc_sets(project):
    m = api.meas_example()["measurement"]
    a = api.meas_analyse(project, dict(m))
    assert a["n_windows"] > 1 and a["evaluation"]
    data = api.emc_export(project, dict(m))
    r = api.emc_import("my_set.xlsx", base64.b64encode(data).decode())
    assert len(r["requirements"]) == len(project["emc"]["requirements"])
    y = api.emc_set_file(project, "Example requirement set").decode()
    r2 = api.emc_import("lib.yaml", y)
    assert r2["set"] == "Example requirement set" and all(q["set"] == r2["set"] for q in r2["requirements"])


def test_bad_network_is_user_error(project):
    bad = json.loads(json.dumps(project))
    bad["harmonics"]["elements"].append({"type": "earth_connection", "name": "SS1", "x_m": 100, "a": "rail1"})
    with pytest.raises(api.UserError, match="Repeated"):
        api.harm_run(bad)


def test_yaml_roundtrip(project):
    assert api.open_project(api.dump_yaml(project))["project"] == project


def test_harmonics_zip(project):
    z = zipfile.ZipFile(io.BytesIO(api.harm_export_zip(project)))
    assert {"summary.txt", "harmonics.csv", "results.mat", "project.simtool"} <= set(z.namelist())


def test_http_server(project):
    srv, url = start(0)
    try:
        assert "simtool" in urllib.request.urlopen(url, timeout=10).read().decode()
        lib = json.loads(urllib.request.urlopen(url + "api/library", timeout=10).read())
        assert lib["architecture"]
        assert urllib.request.urlopen(url + "api/perf/track_template", timeout=10).read()[:2] == b"PK"
        req = urllib.request.Request(url + "api/perf/static", json.dumps({"project": project}).encode(),
                                     {"Content-Type": "application/json"})
        assert json.loads(urllib.request.urlopen(req, timeout=60).read())["n_total"] > 0
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(url + "../../etc/passwd", timeout=10)
        assert exc.value.code == 404
    finally:
        srv.shutdown()


PNG_1PX = ("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")


def test_project_from_0_3_is_rearranged():
    r = api.open_project((DATA / "project_v0_3.yaml").read_text(encoding="utf-8"))
    p = r["project"]
    assert p["architecture"]["orientation"] == "vertical" and len(p["architecture"]["cars"]) == 3
    assert len(p["auxiliaries"]["buses"]) >= 2 and r["notes"]


def test_theme_settings_logo_and_reports(project):
    s = api.settings()
    assert not s["has_logo"] and s["theme"]["colors"]["primary"] == s["defaults"]["primary"]
    s = api.settings_save("Example Rail Co.", {"primary": "#0B4EA2", "accent": "#FFB020", "background": "#F4F4F2"})
    assert s["theme"]["company"] == "Example Rail Co." and s["theme"]["colors"]["primary"] == "#0B4EA2"
    with pytest.raises(api.UserError, match="colour"):
        api.settings_save(None, {"primary": "blue"})
    s = api.settings_logo("data:image/png;base64," + PNG_1PX, '<svg xmlns="http://www.w3.org/2000/svg"/>')
    assert s["has_logo"] and s["theme"]["logo_png"]
    fig = api.perf_curves(project, "AW2", "normal")["figures"][0]["svg"]
    assert "<image" in fig                                   # logo in the corner of the plot
    from simtool.performance import plots
    s = api.settings_save(None, None, ["#112233", "#445566", "#778899"], "small")
    assert s["theme"]["series"][0] == "#112233" and s["theme"]["logo_size"] == "small"
    api.perf_curves(project, "AW2", "normal")
    assert plots.C[:4] == ["#112233", "#445566", "#778899", "#112233"]       # series palette, in order (GEN-019)
    with pytest.raises(api.UserError, match="series"):
        api.settings_save(None, None, ["#112233"])
    pdf = api.perf_pdf(project, ["C-01"], ["summary"])
    assert pdf[:4] == b"%PDF" and b"Contents" in pdf or pdf[:4] == b"%PDF"
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(api.aux_export(project)))
    assert wb.sheetnames[0] == "Cover"                                         # common Excel template (GEN-023)
    cover = {r[1]: r[2] for r in wb["Cover"].iter_rows(values_only=True) if len(r) > 2 and r[1]}
    assert cover["Company"] == "Example Rail Co." and cover["Software"].startswith("simtool ")
    links = [c.hyperlink.location if c.hyperlink and c.hyperlink.location else (c.hyperlink.target if c.hyperlink else None)
             for c in wb["Cover"]["B"]]
    assert any(l and "Summary" in l for l in links)
    s = api.settings_reset()
    assert not s["has_logo"] and s["theme"]["colors"]["primary"] == s["defaults"]["primary"]


def test_recent_projects(project):
    api.recent_remember("my project.yaml", api.dump_yaml(project), "3 cars")
    r = api.recent_list()["recent"]
    assert r[0]["name"] == "my project.yaml"
    assert api.recent_open(r[0]["file"])["project"]["project"]["name"] == project["project"]["name"]


def test_recent_projects_have_a_vehicle_thumbnail(project):
    """REQ-GEN-070: per car, per bogie, 1 for a motored axle; an unreadable copy has none, and the list still works."""
    api.recent_remember("broken.simtool", "not: [valid", "")
    api.recent_remember("thumb.simtool", api.dump_yaml(project), "")
    r = {x["name"]: x for x in api.recent_list()["recent"]}
    th = r["thumb.simtool"]["thumb"]
    info = api.vehicle_info(project)
    ax = th["axles"]                                               # REQ-GEN-078: with type and colours for 3D
    assert len(ax) == len(info["cars"])
    assert sum(sum(sum(b) for b in c) for c in ax) == len(info["motors"])
    assert r["broken.simtool"]["thumb"] is None
    assert api.recent_list()["recent"][0]["thumb"] == th          # kept in the index, not worked out again


def test_recent_projects_can_be_removed_and_brought_back(project, tmp_path):
    """REQ-GEN-076: removed from the list only (the file stays), with undo; the folder is in each entry."""
    f = tmp_path / "tram.simtool"
    f.write_text(api.dump_yaml(project), encoding="utf-8")
    api.recent_remember("tram.simtool", api.dump_yaml(project), "", path=str(f))
    api.recent_remember("other.simtool", api.dump_yaml(project), "")
    r = {x["name"]: x for x in api.recent_list()["recent"]}
    assert r["tram.simtool"]["path"] == str(f)
    out = api.recent_forget(r["tram.simtool"]["file"])
    assert out["removed"] == "tram.simtool" and [x["name"] for x in out["recent"]] == ["other.simtool"]
    assert f.is_file()                                               # the project file is never deleted
    assert [x["name"] for x in api.recent_undo()["recent"]] == ["other.simtool", "tram.simtool"]   # back in its place
    with pytest.raises(api.UserError):
        api.recent_undo()                                            # nothing left to undo
    with pytest.raises(api.UserError):
        api.recent_forget("not-there.simtool")


def test_arrange_endpoint(project):
    a = api.arch_arrange(project)["architecture"]
    ys = {n["type"]: n["y"] for n in a["nodes"]}
    assert ys["pantograph"] < ys["dc_link"] < ys["traction_motor"] < ys["wheelset"]


def test_arrange_puts_components_without_car_in_a_marked_column(project):
    """REQ-VEH-037: one column per car of the layout; a component with no car and no connection goes to «No car»."""
    import copy
    p = copy.deepcopy(project)
    p["architecture"]["nodes"].append({"id": "loose", "type": "lv_distribution", "name": "Loose distribution", "x": 0, "y": 0, "params": {}})
    a = api.arch_arrange(p)["architecture"]
    ncars = len(p["vehicle"]["layout"]["cars"])
    assert [c["car"] for c in a["cars"]] == list(range(ncars, 0, -1)) + [0]      # first car on the right (REQ-VEH-099)
    nocar = a["cars"][-1]
    loose = next(n for n in a["nodes"] if n["id"] == "loose")
    assert nocar["name"] == "No car" and nocar["x0"] <= loose["x"] <= nocar["x1"]
    for n in a["nodes"]:                    # every other component inside a car column
        if n["id"] != "loose":
            assert any(c["car"] and c["x0"] <= n["x"] <= c["x1"] for c in a["cars"]), n["name"]


def test_static_files_referenced_by_the_page_exist():
    """Every script, stylesheet and font referenced by the UI is shipped with the package."""
    import re
    from pathlib import Path
    static = Path(__file__).resolve().parents[1] / "src" / "simtool" / "app" / "static"
    html = (static / "index.html").read_text(encoding="utf-8")
    refs = re.findall(r'(?:src|href)="([^"]+)"', html)
    css = (static / "app.css").read_text(encoding="utf-8")
    refs += re.findall(r'url\("([^"]+)"\)', css)
    assert refs
    for r in refs:
        assert (static / r).is_file(), r
    core = (static / "js" / "core.js").read_text(encoding="utf-8")
    block = core[core.index("const MODULES = ["):]
    block = block[:block.index("\n];")]                       # page routes are listed in MODULES only
    pages = set(re.findall(r'\["([a-z.]+)", "', block))
    defined = set()
    for f in (static / "js").glob("*.js"):
        defined |= set(re.findall(r'page\("([a-z.]+)"', f.read_text(encoding="utf-8")))
    assert pages <= defined, pages - defined


def test_harmonics_run_survives_dangling_references(project):
    """A deleted track-circuit receiver still named by a scan, a profile and an EMC requirement: the run does not
    abort; the dangling items are skipped with a warning and everything else is computed (REQ-HARM-010)."""
    import copy
    p = copy.deepcopy(project)
    p["harmonics"]["elements"] = [e for e in p["harmonics"]["elements"] if e["name"] != "RX1"]
    p["harmonics"]["analysis"]["profiles"].append({"conductor": "no_such_conductor", "f_Hz": 600})
    p["emc"]["requirements"].append({**copy.deepcopy(p["emc"]["requirements"][1]), "id": "EMC-09", "target": "V1, GHOST"})
    r = api.harm_run(p)
    text = " ".join(r["warnings"])
    assert "Track circuit seen by RX1" in text and "no_such_conductor" in text and "GHOST" in text
    e9 = next(e for e in r["emc"] if e["id"] == "EMC-09")
    assert [t["target"] for t in e9["targets"]] == ["V1"] and "error" not in e9
    assert any(f["title"] == "Network seen by V1" for f in r["figures"])


def test_vehicle_impedance_or_admittance(project):
    """Vehicle plots as impedance or admittance Y = 1/Z, log-log or dB (REQ-HARM-011)."""
    from simtool.harmonics import plotting
    import numpy as np
    f = np.logspace(1, 3, 5)
    Z = np.full(5, 4.0 + 3.0j)                                   # |Z| = 5 Ω → |Y| = 0.2 S = −13.98 dBS
    fig = plotting.plot_impedance(f, Z, "t", quantity="admittance", scale="dB")
    y = fig.axes[0].lines[0].get_ydata()
    assert np.allclose(y, 20 * np.log10(0.2)) and "dBS" in fig.axes[0].get_ylabel()
    fig = plotting.plot_impedance(f, Z, "t")
    assert np.allclose(fig.axes[0].lines[0].get_ydata(), 5.0) and "Ω" in fig.axes[0].get_ylabel()
    name = project["harmonics"]["vehicles"][0]["name"]
    r = api.harm_vehicle(project, name, "admittance", "dB")
    assert r["figures"][0]["title"].startswith("Input admittance")


def test_line_harmonics_report(project):
    """REQ-HARM-014…021 with the manual operating point: report page data, measurement overlay, PDF and Excel."""
    project["emc"]["line_report"] = {"method": "manual"}
    r = api.line_report(project)
    assert [f["id"] for f in r["figures"]] == ["source", "transfer", "line"]
    assert r["op"]["I_dc_A"] > 0 and r["evaluation"]
    m = {**api.meas_example()["measurement"], "channel": None}
    project["emc"]["line_report"] = {"method": "manual", "overlay": "mean", "sum": "coherent"}
    r2 = api.line_report(project, m)
    assert r2["measured"] and r2["eval_rows"][0][10] is not None
    assert r2["settings"]["sum"] == "coherent"
    assert api.line_pdf(project, m)[:4] == b"%PDF"
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(api.line_excel(project, m)))
    assert wb.sheetnames[0] == "Cover" and {"Evaluation", "Spectrum", "Measurement"} <= set(wb.sheetnames)
    project["emc"]["line_report"] = {"method": "manual", "U_motor_V": 2000}
    with pytest.raises(api.UserError, match="linear range"):
        api.line_report(project)


def test_line_harmonics_report_high_fidelity(project):
    """REQ-HARM-025…036: every converter on its own, with its contribution, stability, validation and the exports."""
    project["emc"]["line_report"] = {"scope": "point", "speed_kmh": 30, "effort_pct": 100}
    r = api.line_report(project)
    assert r["method"] == "hifi" and [f["id"] for f in r["figures"]] == ["source", "transfer", "contrib", "line"]
    assert len(r["converters"]) == 2 and r["stability"]["stable"] and r["evaluation"]
    oos = project["architecture"]["nodes"]
    first = next(n for n in oos if n["type"] == "traction_inverter")
    project["emc"]["line_report"]["out_of_service"] = [first["id"]]
    r1 = api.line_report(project)
    assert sum(1 for c in r1["converters"] if c[2] is not None) == 1
    m = {**api.meas_example()["measurement"], "channel": None}
    project["emc"]["line_report"] = {"scope": "point", "speed_kmh": 30, "effort_pct": -60, "representation": "voltage"}
    r2 = api.line_report(project, m)
    assert r2["measured"] and r2["validation"]
    assert api.line_pdf(project, m)[:4] == b"%PDF"
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(api.line_excel(project, m)))
    assert {"Converters", "Line spectrum", "Validation"} <= set(wb.sheetnames)


def test_simultaneous_calculations_all_succeed():
    """REQ-GEN-028: several requests at once (e.g. a background and a user recalculation) never break the figures."""
    from concurrent.futures import ThreadPoolExecutor
    p = api.load_example("example_project.yaml")["project"]
    p["emc"]["line_report"] = {"scope": "point"}
    srv, url = start(0)
    try:
        def call(_):
            req = urllib.request.Request(url + "api/line/report", json.dumps({"project": p}).encode(),
                                         {"Content-Type": "application/json"})
            return json.loads(urllib.request.urlopen(req, timeout=120).read())
        with ThreadPoolExecutor(6) as ex:
            out = list(ex.map(call, range(12)))
        assert all(len(r["figures"]) == 4 for r in out)                 # source, H per converter, contributions, line
    finally:
        srv.shutdown()


def test_company_brand_layer(tmp_path, monkeypatch):
    """REQ-GEN-035: the company brand shipped with the application is the base; the user settings go on top and a
    user layer without a logo keeps the company logo."""
    from simtool.app import branding
    from PIL import Image
    company = tmp_path / "company"
    company.mkdir()
    (company / "theme.json").write_text('{"company": "Example Rail"}', encoding="utf-8")
    Image.new("RGBA", (300, 100), (11, 63, 117, 255)).save(company / "logo.png")
    monkeypatch.setenv("SIMTOOL_COMPANY_BRANDING", str(company))
    theme, logo = branding.load_theme()
    assert theme["company"] == "Example Rail" and logo == company / "logo.png"
    assert theme["colors"]["accent"] == "#A8AD00" and theme["logo_png"] == str(company / "logo.png")
    branding.save_theme(colors={"accent": "#7C2855"})            # user layer without logo
    theme, logo = branding.load_theme()
    assert theme["colors"]["accent"] == "#7C2855" and logo == company / "logo.png"
    assert theme["company"] == "Example Rail"


def test_executable_icon(tmp_path):
    """REQ-GEN-035: a generic train icon with the sizes Windows uses."""
    import importlib.util
    from pathlib import Path
    from PIL import Image
    spec = importlib.util.spec_from_file_location("make_icon", Path(__file__).resolve().parents[1] / "packaging" / "make_icon.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    ico = Image.open(mod.make_icon(tmp_path / "simtool.ico"))
    assert ico.format == "ICO" and (256, 256) in ico.info["sizes"] and (16, 16) in ico.info["sizes"]


def test_auxiliary_pdf_report(project):
    """REQ-AUX-031: the eight sections in order, the diagram on its own page when the application sends it."""
    import io
    import matplotlib.pyplot as plt
    from simtool.core.pdfoutline import read_outline
    fig = plt.figure(figsize=(10, 5))
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    png = "data:image/png;base64," + __import__("base64").b64encode(buf.getvalue()).decode()
    pdf = api.aux_pdf(project, png)
    tops = [t for lv, t, _ in read_outline(pdf) if lv == 1]
    assert tops == ["1  Overview", "2  Auxiliary converters", "3  Auxiliary network", "4  Load list",
                    "5  Modes and cases", "6  Results", "7  Warnings and notes", "8  Conclusion"]
    subs = [t for lv, t, _ in read_outline(pdf) if lv == 2]
    aux = project["auxiliaries"]
    assert len(subs) == len(aux["modes"]) * len(aux["cases"])
    assert api.aux_pdf(project)[:4] == b"%PDF"                 # without the diagram (command line): a note


def test_performance_pdf_with_diagram(project):
    """REQ-PERF-030: the diagram on a landscape page right after the overview text; leaving it out is possible."""
    import base64
    import io
    import re
    import matplotlib.pyplot as plt
    fig = plt.figure(figsize=(10, 5))
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    png = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    ids = [project["performance"]["cases"][0]["id"]]
    with_d = api.perf_pdf(project, ids, {"diagram": True}, png)
    without = api.perf_pdf(project, ids, {"diagram": False}, png)
    land = lambda pdf: re.findall(rb"/MediaBox \[ 0 0 841.68 595.44 \]", pdf)  # noqa: E731
    assert len(land(with_d)) == len(land(without)) + 1


def test_every_data_file_is_shipped_in_the_executable_and_the_package():
    """The YAML data files read at run time are in packaging/simtool.spec and in the package data."""
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    spec = (root / "packaging" / "simtool.spec").read_text(encoding="utf-8")
    pyproject = (root / "pyproject.toml").read_text(encoding="utf-8")
    src = root / "src" / "simtool"
    for f in src.rglob("*.yaml"):
        rel = f.relative_to(src)
        folder = rel.parts[0]
        in_spec = f'"{rel.parts[-1]}"' in spec or f'"{folder}"), os.path.join("simtool", "{folder}")' in spec
        assert in_spec, f"{rel} is not in packaging/simtool.spec"
        assert f'"{folder}/*.yaml"' in pyproject, f"{rel} is not in the package data of pyproject.toml"


def test_format_6_opens_with_empty_device_tags():
    """REQ-VEH-025: a project of format 6 opens in the current format; every component has an empty tag list, and tags
    survive a save and open."""
    from pathlib import Path

    import yaml

    from simtool.core.project import migrate
    old = yaml.safe_load((Path(__file__).parent / "data" / "project_format6.yaml").read_text(encoding="utf-8"))
    assert old["format_version"] == 6 and old["architecture"]["nodes"] and not any("tags" in n for n in old["architecture"]["nodes"])
    p = normalize(old)
    assert p["format_version"] == FORMAT_VERSION >= 9
    assert all(n["tags"] == [] for n in p["architecture"]["nodes"])
    p["architecture"]["nodes"][0]["tags"] = ["-QB1", "-A01"]
    again, _ = migrate(yaml.safe_load(yaml.safe_dump(p)))
    assert again["architecture"]["nodes"][0]["tags"] == ["-QB1", "-A01"]


def test_welcome_images_in_the_user_folder(tmp_path, monkeypatch):
    """REQ-GEN-041: images added, ordered and removed in the user folder; never anything in the repository."""
    import base64
    import io
    from PIL import Image
    from simtool.app import branding
    monkeypatch.setenv("SIMTOOL_USER_DIR", str(tmp_path))
    monkeypatch.setenv("SIMTOOL_COMPANY_BRANDING", str(tmp_path / "none"))
    buf = io.BytesIO()
    Image.new("RGBA", (40, 20), (11, 63, 117, 255)).save(buf, "PNG")
    data = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    assert api.settings()["welcome"] == []
    api.settings_welcome("add", data, "vehicle A.png")
    s = api.settings_welcome("add", data, "vehicle A.png")
    assert s["welcome"] == ["vehicleA.png", "vehicleA_2.png"]
    assert (tmp_path / "branding" / "welcome" / "vehicleA.png").is_file()
    assert api.settings_welcome("order", order=["vehicleA_2.png", "vehicleA.png"])["welcome"][0] == "vehicleA_2.png"
    assert api.settings_welcome("remove", name="vehicleA_2.png")["welcome"] == ["vehicleA.png"]
    with pytest.raises(api.UserError, match="PNG, JPEG or WebP"):
        api.settings_welcome("add", "data:text/plain;base64," + base64.b64encode(b"hello").decode(), "x.txt")
    assert branding.welcome_image("../../etc/passwd") is None
