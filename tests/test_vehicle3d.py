"""Vehicle type, shared bogies, 3D views and pictures in reports (REQ-VEH-087…091, REQ-GEN-078…080, REQ-PERF-084)."""
from __future__ import annotations

import base64
import io
import json
import struct
import urllib.request
import zlib
import zipfile
from pathlib import Path

import pytest
import yaml

from simtool.app import api
from simtool.app.server import start
from simtool.core.pdfreport import PdfReport, render_bytes, render_png
from simtool.core.project import FORMAT_VERSION, empty_project, migrate
from simtool.core.pptx import Deck
from simtool.performance import batch
from simtool.vehicle import types as vtypes
from simtool.vehicle.layout import axles_of

DATA = Path(__file__).parent / "data"
STATIC = Path(__file__).resolve().parents[1] / "src" / "simtool" / "app" / "static"


def _png(w: int = 40, h: int = 20) -> bytes:
    """A small valid RGB PNG."""
    raw = b"".join(b"\x00" + bytes([200, 30, 40]) * w for _ in range(h))
    chunk = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d) & 0xFFFFFFFF)  # noqa: E731
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


# ---------------------------------------------------------------- vehicle types (REQ-VEH-087/088)
def test_eight_types_in_three_families_with_generic_names():
    lst = vtypes.listing()
    assert [t["key"] for t in lst][:3] == ["loco-single", "loco-double", "loco-central"]
    assert len(lst) == 8 and {t["family"] for t in lst} == {"Locomotive", "EMU", "LRV"}
    assert [t["variant"] for t in lst] == ["Single cab", "Double cab", "Central cab", "Metro", "Single-deck regional",
                                           "Double-deck regional", "Tram-train", "Low-floor tram"]   # generic names only
    assert vtypes.name("emu-metro") == "EMU · Metro" and vtypes.name(None) == "not set"


@pytest.mark.parametrize("key", list(vtypes.TYPES))
def test_new_project_of_each_type_has_its_layout_and_valid_axles(key):
    p = api.new_project(key)["project"]
    assert p["vehicle"]["type"] == key and p["vehicle"]["livery"] == {}
    assert p["vehicle"]["layout"] == vtypes.layout(key)
    info = api.vehicle_info(p)
    assert not info["errors"] and info["type"] == key
    assert set(p["vehicle"]["axles"]) == {a.id for a in axles_of(p["vehicle"]["layout"])}


def test_typical_layouts_have_shared_bogies_and_suspended_modules():
    single = vtypes.layout("emu-single")["cars"]
    assert [c.get("shared_next", False) for c in single] == [True, True, False]
    tram = vtypes.layout("lrv-tram")["cars"]
    assert [len(c["bogies"]) for c in tram] == [1, 0, 1, 0, 1]
    assert len(vtypes.layout("emu-double")["cars"]) == 4 and vtypes.layout("loco-double")["cars"][0]["bogies"] == [3, 3]


def test_new_project_rejects_an_unknown_type_and_keeps_the_default_without_one():
    with pytest.raises(api.UserError, match="Unknown vehicle type"):
        api.new_project("monorail")
    p = api.new_project()["project"]
    assert p["vehicle"]["type"] is None and len(p["vehicle"]["layout"]["cars"]) == 3


def test_guess_of_the_type_from_an_older_layout():
    g = vtypes.guess
    assert g({"cars": [{"bogies": [2, 2]}]}) == "loco-single"
    assert g({"cars": [{"bogies": [3, 3]}]}) == "loco-double"
    assert g({"cars": [{"bogies": [2, 2]}] * 4}) == "emu-metro"
    assert g({"cars": [{"bogies": [2]}, {"bogies": [2]}, {"bogies": [2]}]}) == "lrv-tramtrain"
    assert g({"cars": [{"bogies": [2]}, {"bogies": []}, {"bogies": [2]}]}) == "lrv-tram"
    assert g({"cars": [{"bogies": [2, 2], "shared_next": True}, {"bogies": [2]}]}) == "emu-single"
    r = api.vehicle_types(empty_project())
    assert r["guess"] == "lrv-tramtrain" and len(r["types"]) == 8


# ---------------------------------------------------------------- file format 13 (migration and test file)
def test_format_12_project_opens_without_type_and_with_company_colours():
    old = yaml.safe_load((DATA / "project_format12.yaml").read_text(encoding="utf-8"))
    assert old["format_version"] == 12 and "type" not in old["vehicle"]
    new, _notes = migrate(old)
    assert new["format_version"] == FORMAT_VERSION == 13
    assert new["vehicle"]["type"] is None and new["vehicle"]["livery"] == {}
    assert new["vehicle"]["layout"] == old["vehicle"]["layout"]
    opened = api.open_project((DATA / "project_format12.yaml").read_text(encoding="utf-8"))["project"]
    assert opened["vehicle"]["type"] is None


def test_type_and_livery_are_kept_in_the_file():
    p = api.new_project("lrv-tram")["project"]
    p["vehicle"]["livery"] = {"body": "#C8102E", "stripe": "#F2F2F2"}
    back = api.open_project(api.dump_yaml(p))["project"]
    assert back["vehicle"]["type"] == "lrv-tram" and back["vehicle"]["livery"]["body"] == "#C8102E"


def test_livery_and_type_do_not_change_the_results_key():
    p = api.load_example("example_project.yaml")["project"]
    case = p["performance"]["cases"][0]
    k = batch.case_key(p, case)
    p["vehicle"]["livery"] = {"body": "#000000"}
    p["vehicle"]["type"] = "lrv-tramtrain"
    assert batch.case_key(p, case) == k
    p["vehicle"]["davis"]["A_kN"] += 1
    assert batch.case_key(p, case) != k


# ---------------------------------------------------------------- vehicle information for the 3D views (REQ-VEH-089/091)
def test_vehicle_info_gives_shared_bogies_and_isolated_motors_per_mode():
    p = api.load_example("example_project.yaml")["project"]
    info = api.vehicle_info(p)
    assert all("shared_next" in c for c in info["cars"])
    ids = {m["id"] for m in info["modes"]}
    assert set(info["modes_off"]) <= ids
    motored = {d["axle"] for d in info["motors"]}
    assert all(set(v) <= motored for v in info["modes_off"].values())
    assert any(info["modes_off"].values())                    # the example has a mode with a motor converter out
    normal = [m["id"] for m in p["vehicle"]["modes"] if not m.get("failed")]
    assert all(info["modes_off"][n] == [] for n in normal if n in info["modes_off"])


def test_thumbnail_of_a_recent_project_carries_type_and_colours():
    p = api.new_project("emu-single")["project"]
    p["vehicle"]["livery"] = {"body": "#14315C"}
    th = api._thumb(api.dump_yaml(p))
    assert th["type"] == "emu-single" and th["livery"]["body"] == "#14315C"
    assert th["shared"] == [True, True, False] and [len(c) for c in th["axles"]] == [2, 1, 1]


# ---------------------------------------------------------------- picture of the vehicle in reports (REQ-GEN-079)
def test_render_is_read_from_a_data_url_or_base64_and_only_if_png():
    png = _png()
    b64 = base64.b64encode(png).decode()
    assert render_bytes({"_render_png": b64}) == png
    assert render_bytes({"_render_png": "data:image/png;base64," + b64}) == png
    assert render_bytes({"_render_png": base64.b64encode(b"GIF89a....").decode()}) is None
    assert render_bytes({"_render_png": "not base64 !!"}) is None
    assert render_bytes({}) is None and render_bytes(None) is None
    img = render_png({"_render_png": b64})
    assert img.shape[:2] == (20, 40)


def test_pdf_cover_carries_the_picture_and_is_as_before_without_it():
    p = empty_project()
    rep = PdfReport("Test report", {**p, "_render_png": base64.b64encode(_png(300, 110)).decode()}, {})
    assert rep.render is not None
    rep.section("Section")
    with_pic = rep.build()
    rep2 = PdfReport("Test report", p, {})
    assert rep2.render is None
    rep2.section("Section")
    without = rep2.build()
    assert with_pic[:4] == without[:4] == b"%PDF"
    assert with_pic.count(b"/Subtype /Image") > without.count(b"/Subtype /Image")


def test_title_slide_with_the_picture_of_the_vehicle():
    d = Deck()
    d.title_slide("Project", "Performance summary", ["a line"], picture_png=_png(400, 150))
    z = zipfile.ZipFile(io.BytesIO(d.save()))
    media = [n for n in z.namelist() if n.startswith("ppt/media/")]
    assert len(media) == 1
    rels = z.read("ppt/slides/_rels/slide1.xml.rels").decode()
    assert "media/" in rels and 'name="Vehicle ' in z.read("ppt/slides/slide1.xml").decode()


def test_revision_snapshot_ignores_the_colours():
    from simtool.performance.revisions import snapshot
    p = api.load_example("example_project.yaml")["project"]
    p["vehicle"]["livery"] = {"body": "#000000"}
    assert "livery" not in snapshot(p, [])["vehicle"]


# ---------------------------------------------------------------- bundled 3D library (REQ-GEN-080)
def test_three_is_bundled_with_its_licence_and_served_as_javascript():
    lib = STATIC / "vendor" / "three3d.js"
    head = lib.read_text(encoding="utf-8")[:400]
    assert "three.js" in head and "MIT" in head and lib.stat().st_size > 300_000
    assert "three.js authors" in (STATIC / "vendor" / "LICENSE-three.txt").read_text(encoding="utf-8")
    assert "three.js" in (Path(__file__).resolve().parents[1] / "NOTICE").read_text(encoding="utf-8")
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert "js/train3d.js" in html and "js/vehicle3d.js" in html and "three3d.js" not in html   # loaded on demand
    srv, url = start(0)
    try:
        r = urllib.request.urlopen(url + "vendor/three3d.js", timeout=10)
        assert r.headers["Content-Type"].startswith("text/javascript")
        r = urllib.request.urlopen(url + "js/train3d.js", timeout=10)
        assert r.headers["Content-Type"].startswith("text/javascript")
        req = urllib.request.Request(url + "api/new", json.dumps({"type": "loco-central"}).encode(),
                                     {"Content-Type": "application/json"})
        assert json.loads(urllib.request.urlopen(req, timeout=30).read())["project"]["vehicle"]["type"] == "loco-central"
        req = urllib.request.Request(url + "api/vehicle/types", b"{}", {"Content-Type": "application/json"})
        assert len(json.loads(urllib.request.urlopen(req, timeout=30).read())["types"]) == 8
    finally:
        srv.shutdown()


def test_every_type_has_a_3d_shape_and_a_name_in_the_client():
    js = (STATIC / "js" / "train3d.js").read_text(encoding="utf-8")
    for key in vtypes.TYPES:
        assert f'"{key}"' in js, key


def test_playback_has_the_gradients_and_the_stops_of_the_route():
    """REQ-PERF-085: the case detail carries the gradient along the run and each stop with its time, name and type."""
    p = api.load_example("example_project.yaml")["project"]
    d = api.perf_case(p, p["performance"]["cases"][0]["id"])["detail"]
    s = d["series"]
    assert len(s["grad"]) == len(s["x"]) and d["labels"]["grad"]["unit"] == "‰"
    assert any(g > 0 for g in s["grad"]) and any(g < 0 for g in s["grad"])
    assert all(len(st) >= 3 and isinstance(st[1], str) for st in d["stops"])
    js = (STATIC / "js" / "vehicle3d.js").read_text(encoding="utf-8")
    assert "profile: { x: run.x, z: run.z }" in js and 'id="pbVs"' in js


def test_comparison_only_on_the_common_part_of_the_same_route():
    """REQ-PERF-086: a case on part of a route runs on the same positions along the route as the whole route, so the
    3D comparison can cut both to the part where they coincide; the client filters by route and overlap."""
    import copy
    p = api.load_example("example_project.yaml")["project"]
    c = copy.deepcopy(p["performance"]["cases"][0])
    c.update(id="PART", from_station="Market", to_station="Hospital")
    p["performance"]["cases"].append(c)
    whole = api.perf_case(p, p["performance"]["cases"][0]["id"])["detail"]
    part = api.perf_case(p, "PART")["detail"]
    assert part["case"]["track"] == whole["case"]["track"] and part["case"]["range"]
    stops = {s[1]: s[0] for s in next(t for t in p["performance"]["tracks"] if t["id"] == part["case"]["track"])["stops"]}
    assert part["series"]["x"][0] * 1000 == pytest.approx(stops["Market"], abs=1)
    assert part["series"]["x"][-1] * 1000 == pytest.approx(stops["Hospital"], abs=1)
    js = (STATIC / "js" / "vehicle3d.js").read_text(encoding="utf-8")
    assert "function pbCommon" in js and "s1.track !== s2.track" in js and "pbCrop(" in js
