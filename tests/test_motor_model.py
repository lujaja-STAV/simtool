"""Traction motor model loaded like the traction battery (REQ-VEH-046) and the built-in library (REQ-VEH-047, REQ-GEN-043).

Only invented, illustrative models (the generic values of ``thermal.defaults``): no company data."""
import base64
import copy
import importlib.util
from pathlib import Path

import pytest
import yaml

from simtool.app import api
from simtool.thermal import defaults, library, modelfile
from simtool.thermal import run as trun

ROOT = Path(__file__).resolve().parents[1]


def good(name="Motor Z", **motor):
    return {"name": name, "network": {**defaults.NETWORK, "C_WS": 7777.0},
            "motor": {**defaults.MOTOR, **motor, "harmonic": copy.deepcopy(defaults.HARMONIC)}}


def dump(d) -> str:
    return yaml.safe_dump(d, sort_keys=False)


def b64(text: str | bytes) -> str:
    return base64.b64encode(text.encode() if isinstance(text, str) else text).decode()


@pytest.fixture
def user(tmp_path, monkeypatch):
    monkeypatch.setenv("SIMTOOL_USER_DIR", str(tmp_path / "user"))
    monkeypatch.delenv("SIMTOOL_BUILTIN_LIBRARY", raising=False)
    return tmp_path / "user"


# ------------------------------------------------------------------------------------------ the checks of the file
def _mut(f):
    d = good()
    f(d)
    return dump(d)


def _dup():
    return "name: A\nname: B\nnetwork: {}\nmotor: {}\n"


BAD = [
    ("not UTF-8", b"\xff\xfe\x00bad", "not a UTF-8"),
    ("invalid YAML", "name: [unclosed\n", "not a valid YAML"),
    ("duplicated key", _dup(), "duplicated key"),
    ("not a section", "just text", "network"),
    ("unknown top key", _mut(lambda d: d.update(extra=1)), "unknown key «extra»"),
    ("unknown network key", _mut(lambda d: d["network"].update(C_XX=1.0)), "unknown parameter «C_XX»"),
    ("unknown motor key", _mut(lambda d: d["motor"].update(ZZ=1.0)), "unknown parameter «ZZ»"),
    ("missing motor key", _mut(lambda d: d["motor"].pop("RS_150")), "motor.RS_150: missing"),
    ("no motor section", _mut(lambda d: d.pop("motor")), "motor: the section is missing"),
    ("decimal comma", _mut(lambda d: d["motor"].update(ZP="2,5")), "use a decimal point"),
    ("yes/no", _mut(lambda d: d["motor"].update(ZP=True)), "yes/no"),
    ("text", _mut(lambda d: d["network"].update(C_WS="big")), "plain number"),
    ("not finite", _mut(lambda d: d["motor"].update(LH=float("nan"))), "finite number"),
    ("negative capacity", _mut(lambda d: d["network"].update(C_WS=-1.0)), "greater than 0"),
    ("negative conductance", _mut(lambda d: d["network"].update(G_WSE=-1.0)), "0 or more"),
    ("share above 1", _mut(lambda d: d["network"].update(PHI=1.5)), "between 0 and 1"),
    ("zero pole pairs", _mut(lambda d: d["motor"].update(ZP=0.0)), "greater than 0"),
    ("flux out of range", _mut(lambda d: d["motor"].update(PSI_MIN_PU=2.0)), "in (0, 1]"),
    ("no harmonic", _mut(lambda d: d["motor"].pop("harmonic")), "at least one pulse pattern"),
    ("old layout", _mut(lambda d: d["motor"].update(harmonic={"f1_Hz": [1, 2], "patterns": {}})), "old layout"),
    ("pattern not a section", _mut(lambda d: d["motor"]["harmonic"].update(X=5)), "section with «traction» and «braking»"),
    ("unknown pattern key", _mut(lambda d: d["motor"]["harmonic"]["Six-step"].update(zz=[])), "unknown key «zz»"),
    ("missing braking", _mut(lambda d: d["motor"]["harmonic"]["Six-step"].pop("braking")), "braking: missing"),
    ("one point", _mut(lambda d: d["motor"]["harmonic"]["Six-step"].update(traction=[[0, 1]])), "two or more"),
    ("frequencies not increasing", _mut(lambda d: d["motor"]["harmonic"]["Six-step"].update(
        traction=[[0, 1], [50, 2], [40, 3]])), "frequencies must increase"),
    ("negative losses", _mut(lambda d: d["motor"]["harmonic"]["Six-step"].update(traction=[[0, 1], [50, -2]])), "0 or more"),
    ("curve with text", _mut(lambda d: d["motor"]["harmonic"]["Six-step"].update(traction=[[0, 1], [50, "x"]])), "plain number"),
]


@pytest.mark.parametrize("label,data,expected", BAD, ids=[b[0] for b in BAD])
def test_one_wrong_file_per_check(user, label, data, expected):
    with pytest.raises(ValueError) as e:
        modelfile.parse(data if isinstance(data, bytes) else data.encode(), "bad.yaml")
    assert expected in str(e.value) and "bad.yaml" in str(e.value)
    with pytest.raises(api.UserError, match="bad.yaml"):          # through the API: a clear message, nothing stored
        api.thermal_library_import("bad.yaml", b64(data))
    assert library.models() == [] and not (user / "thermal_models").exists()


def test_every_problem_is_listed_together():
    d = good()
    d["network"].update(C_XX=1.0, C_WS=-5.0)
    d["motor"].pop("ZP")
    d["motor"].update(LH="0,5")
    with pytest.raises(ValueError) as e:
        modelfile.parse(dump(d), "many.yaml")
    msg = str(e.value)
    for part in ("«C_XX»", "network.C_WS", "motor.ZP: missing", "use a decimal point"):
        assert part in msg


def test_a_good_file_with_or_without_bom_and_the_network_keys_that_are_missing():
    text = dump({"motor": {**defaults.MOTOR, "harmonic": defaults.HARMONIC}, "network": {"C_WS": 9000.0}})
    m = modelfile.parse(("﻿" + text).encode("utf-8"), "plain_name.yaml")
    assert m["name"] == "plain_name" and m["network"]["C_WS"] == 9000.0 and m["network"]["C_RC"] == defaults.NETWORK["C_RC"]
    assert m["network_given"] == ["C_WS"] and set(m["motor"]) == set(defaults.MOTOR)
    assert modelfile.parse(text, "x.yaml")["name"] == "x"


# ------------------------------------------------------------------------------- loading into a component, round trip
def test_load_into_the_component_export_and_load_again(user):
    r = api.thermal_library_import("z.yaml", b64(dump(good())))
    assert r["name"] == "Motor Z" and r["patterns"] == list(defaults.HARMONIC) and r["network_defaulted"] == []
    assert [m["name"] for m in r["library"]] == ["Motor Z"] and not r["library"][0]["builtin"]
    # the component gets a full copy (the project opens without the file or the library)
    p = api.load_example("example_project.yaml")["project"]
    node = trun.motor_node(p)
    node["params"]["loss_data"] = r["loss_data"]
    assert api.motor_model_check(node["params"]["loss_data"])["problems"] == []
    info = api.motor_model_check(node["params"]["loss_data"])["info"]
    assert info["model"] == "Motor Z" and info["patterns"] == list(defaults.HARMONIC) and info["pole_pairs"] == 2.0
    for f in (user / "thermal_models").glob("*.simmot"):                         # REQ-GEN-044: written as .simmot
        f.unlink()
    exported = api.thermal_model_export(p, node["id"])
    again = api.thermal_library_import("back.yaml", b64(exported))
    assert again["loss_data"] == r["loss_data"]                                   # same model after the round trip
    m1, _, n1 = trun.model_of(node)
    node["params"]["loss_data"] = again["loss_data"]
    m2, _, n2 = trun.model_of(node)
    assert m1.m == m2.m and n1 == n2


def test_a_wrong_file_changes_nothing(user):
    api.thermal_library_import("z.yaml", b64(dump(good())))
    before = {f.name: f.read_bytes() for f in (user / "thermal_models").glob("*")}
    bad = good()
    bad["motor"].pop("ZP")
    with pytest.raises(api.UserError, match="motor.ZP: missing"):
        api.thermal_library_import("z.yaml", b64(dump(bad)), True)                 # even asking to replace
    assert {f.name: f.read_bytes() for f in (user / "thermal_models").glob("*")} == before
    assert not list((user / "thermal_models").glob("*.tmp"))


def test_the_same_name_asks_before_replacing(user):
    api.thermal_library_import("z.yaml", b64(dump(good(ZP=2.0))))
    again = api.thermal_library_import("z.yaml", b64(dump(good(ZP=3.0))))
    assert again == {"exists": True, "name": "Motor Z", "library": again["library"]}
    assert api.thermal_library_get("Motor Z")["loss_data"]["motor"]["ZP"] == 2.0     # not replaced
    r = api.thermal_library_import("z.yaml", b64(dump(good(ZP=3.0))), True)
    assert r["loss_data"]["motor"]["ZP"] == 3.0 and len(r["library"]) == 1
    assert api.thermal_library_get("Motor Z")["loss_data"]["motor"]["ZP"] == 3.0


def test_the_network_keys_missing_in_the_file_are_reported(user):
    d = good()
    for k in ("C_WS", "G_WSE"):
        d["network"].pop(k)
    r = api.thermal_library_import("z.yaml", b64(dump(d)))
    assert r["network_defaulted"] == ["C_WS", "G_WSE"]
    assert api.thermal_library_get("Motor Z")["network_defaulted"] == ["C_WS", "G_WSE"]


def test_the_library_get_and_delete(user):
    api.thermal_library_import("z.yaml", b64(dump(good())))
    assert api.thermal_library()["library"][0]["name"] == "Motor Z"
    assert api.thermal_library_delete("Motor Z")["library"] == []
    with pytest.raises(api.UserError, match="not found"):
        api.thermal_library_get("Motor Z")
    assert api.motor_model_check(None)["info"] is None and api.motor_model_check({})["problems"]


# ---------------------------------------------------------------------------------------------- the built-in library
def test_builtin_library_of_batteries_and_motors(tmp_path, monkeypatch):
    from simtool.battery import library as blib
    monkeypatch.setenv("SIMTOOL_USER_DIR", str(tmp_path / "user"))
    lib = tmp_path / "library"
    (lib / "thermal_models").mkdir(parents=True)
    (lib / "battery_models").mkdir(parents=True)
    (lib / "thermal_models" / "a.yaml").write_text(dump(good("Built-in motor")), encoding="utf-8")
    (lib / "thermal_models" / "broken.yaml").write_text("motor: {ZP: 2}\n", encoding="utf-8")
    pack = (ROOT / "tests" / "data" / "battery_illustrative_pack.yaml").read_text(encoding="utf-8")
    (lib / "battery_models" / "p.yaml").write_text(pack, encoding="utf-8")
    monkeypatch.setenv("SIMTOOL_BUILTIN_LIBRARY", str(lib))

    ms = {m["name"]: m for m in library.models()}
    assert ms["Built-in motor"]["builtin"] is True and "patterns" in ms["Built-in motor"]
    assert "error" in ms["broken"] and ms["broken"]["builtin"] is True                 # listed, never skipped silently
    bs = blib.models()
    assert len(bs) == 1 and bs[0]["builtin"] is True and "error" not in bs[0]
    assert library.load("Built-in motor")["motor"]["ZP"] == 2.0 and blib.load(bs[0]["name"])["kind"] == "pack"
    with pytest.raises(ValueError, match="built-in"):
        library.delete("Built-in motor")
    with pytest.raises(ValueError, match="built-in"):
        blib.delete(bs[0]["name"])
    # a model of the user with the same name wins and the built-in one stays
    r = api.thermal_library_import("mine.yaml", b64(dump(good("Built-in motor", ZP=4.0))))
    assert "exists" not in r and library.load("Built-in motor")["motor"]["ZP"] == 4.0
    assert [m["builtin"] for m in library.models() if m["name"] == "Built-in motor"] == [False]
    # a folder named by the variable that does not exist: no built-in library, no error
    monkeypatch.setenv("SIMTOOL_BUILTIN_LIBRARY", str(tmp_path / "nothing"))
    assert [m["name"] for m in library.models()] == ["Built-in motor"] and library.models()[0]["builtin"] is False


def test_no_builtin_library_by_default(user, tmp_path):
    from simtool.core import builtin
    assert builtin.root() is None and builtin.files("thermal_models") == []


# ------------------------------------------------------------------------------------------------------ packaging
def _bundle_module(monkeypatch, tmp_path):
    spec = importlib.util.spec_from_file_location("bundle_library", ROOT / "packaging" / "bundle_library.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, "DEST", tmp_path / "out" / "library")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    return mod


def _models(tmp_path, bad=False):
    m = tmp_path / "03. Models"
    (m / "Traction Batteries" / "models" / "cells").mkdir(parents=True)
    (m / "Traction Motors" / "Motor_Z").mkdir(parents=True)
    (m / "Traction Motors" / "_code").mkdir(parents=True)
    pack = (ROOT / "tests" / "data" / "battery_illustrative_pack.yaml").read_text(encoding="utf-8")
    cell = (ROOT / "tests" / "data" / "battery_illustrative_cell.yaml").read_text(encoding="utf-8")
    (m / "Traction Batteries" / "models" / "pack.yaml").write_text(pack, encoding="utf-8")
    (m / "Traction Batteries" / "models" / "cells" / "cell.yaml").write_text(cell.replace("Illustrative", "Illustrative cell", 1),
                                                                         encoding="utf-8")
    (m / "Traction Motors" / "Motor_Z" / "Motor_Z.yaml").write_text("motor: {ZP: 2}\n" if bad else dump(good("Motor Z")),
                                                                    encoding="utf-8")
    (m / "Traction Motors" / "_code" / "_code.yaml").write_text("not: a motor\n", encoding="utf-8")   # "_" folders are not motors
    return m


def test_bundle_library_copies_every_model_and_loads_them_all(tmp_path, monkeypatch, capsys):
    mod = _bundle_module(monkeypatch, tmp_path)
    assert mod.main([str(_models(tmp_path))]) == 0
    dest = mod.DEST
    assert sorted(p.relative_to(dest).as_posix() for p in dest.rglob("*.yaml")) == [
        "battery_models/cells/cell.yaml", "battery_models/pack.yaml", "thermal_models/Motor_Z.yaml"]
    assert "Motor_Z.yaml" in (dest / "MANIFEST.txt").read_text(encoding="utf-8")
    assert "2 battery models, 1 motor model" in capsys.readouterr().out
    # a second build moves the old folder aside, it never deletes it
    assert mod.main([str(_models(tmp_path / "again"))]) == 0
    assert len(list(dest.parent.glob("_library_old_*"))) == 1
    # and the built-in loaders read what was bundled
    monkeypatch.setenv("SIMTOOL_BUILTIN_LIBRARY", str(dest))
    monkeypatch.setenv("SIMTOOL_USER_DIR", str(tmp_path / "user"))
    from simtool.battery import library as blib
    assert [m["name"] for m in library.models()] == ["Motor Z"] and len(blib.models()) == 2
    assert not [m for m in blib.models() + library.models() if "error" in m]


def test_bundle_library_stops_if_a_model_is_unreadable(tmp_path, monkeypatch, capsys):
    mod = _bundle_module(monkeypatch, tmp_path)
    assert mod.main([str(_models(tmp_path, bad=True))]) == 1
    err = capsys.readouterr().err
    assert "NOT bundled" in err and "Motor_Z.yaml" in err and "motor.ZP" not in err and "motor.RS_150: missing" in err
    assert not mod.DEST.exists()                                        # nothing is bundled, none left out silently


def test_bundle_library_refuses_on_github_and_without_models(tmp_path, monkeypatch):
    mod = _bundle_module(monkeypatch, tmp_path)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert mod.main([str(_models(tmp_path))]) == 2 and not mod.DEST.exists()
    monkeypatch.delenv("GITHUB_ACTIONS")
    assert mod.main([str(tmp_path / "missing")]) == 1
    (tmp_path / "empty").mkdir()
    assert mod.main([str(tmp_path / "empty")]) == 1


def test_bundle_library_needs_unique_names(tmp_path, monkeypatch, capsys):
    mod = _bundle_module(monkeypatch, tmp_path)
    m = _models(tmp_path)
    twin = m / "Traction Batteries" / "models" / "cells" / "cell.yaml"
    twin.write_text((m / "Traction Batteries" / "models" / "pack.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    assert mod.main([str(m)]) == 1 and "already used" in capsys.readouterr().err and not mod.DEST.exists()


def test_packaging_never_publishes_the_library():
    spec = (ROOT / "packaging" / "simtool.spec").read_text(encoding="utf-8")
    assert 'os.path.join(ROOT, "packaging", "library")' in spec and "GITHUB_ACTIONS" in spec and 'datas.append((LIBRARY, "library"))' in spec
    ignore = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "/packaging/library/" in ignore and "/packaging/_library_old_*/" in ignore
    bat = (ROOT / "packaging" / "build_windows.bat").read_text(encoding="utf-8")
    assert "bundle_library.py" in bat
    wf = (ROOT / ".github" / "workflows" / "release-windows.yml").read_text(encoding="utf-8")
    assert "bundle_library" not in wf and "03. Models" not in wf                     # the published build has no models


def test_the_page_loads_the_motor_form():
    static = ROOT / "src" / "simtool" / "app" / "static"
    assert "js/m_motor.js" in (static / "index.html").read_text(encoding="utf-8")
    js = (static / "js" / "m_general.js").read_text(encoding="utf-8")
    assert "motorForm(n, t, d)" in js and "motBind(box, n, t, d, types)" in js
    assert "motFormHtml(n)" in (static / "js" / "m_motor.js").read_text(encoding="utf-8")      # model at the top (REQ-VEH-072)
    assert "Traction motor model" in (static / "js" / "guides.js").read_text(encoding="utf-8")


def test_optional_network_keys_are_accepted_and_not_reported(user):
    """REQ-THERM-033/034: speed factors and the optional rotor node default to 0 (absent): not listed as «generic»."""
    d = good()
    d["network"] = {k: v for k, v in defaults.NETWORK.items() if v != 0.0}
    d["network"].update(C_RX=1200.0, G_RBX=50.0, G_RXC=40.0, G_RXT=30.0, K_RX=0.2, X_FE_1=0.1)
    r = api.thermal_library_import("rx.yaml", b64(dump(d)))
    assert r["network_defaulted"] == [] and r["loss_data"]["network"]["C_RX"] == 1200.0
    assert api.thermal_library_get("Motor Z")["network_defaulted"] == []
    d["network"]["C_RX"] = -1.0
    with pytest.raises(api.UserError, match="C_RX"):
        api.thermal_library_import("rx.yaml", b64(dump(d)), True)
