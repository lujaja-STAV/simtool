"""Library picker grouped by supplier (REQ-VEH-102): the supplier and the key figures of every model of the battery and
motor libraries. Only invented models and invented supplier names."""
import copy
import re
from pathlib import Path

import pytest
import yaml

from simtool.battery import file as bfile
from simtool.battery import library as blib
from simtool.core import builtin
from simtool.thermal import defaults, modelfile
from simtool.thermal import library as mlib

DATA = Path(__file__).resolve().parent / "data"
PACK = (DATA / "battery_illustrative_pack.yaml").read_text(encoding="utf-8")
CELL = (DATA / "battery_illustrative_cell.yaml").read_text(encoding="utf-8")


def bat(text, name, supplier=None):
    t = re.sub(r"^name: .*$", f"name: {name}", text, count=1, flags=re.M)
    return t.replace(f"name: {name}", f"name: {name}\nsupplier: {supplier}", 1) if supplier else t


def mot(name, supplier=None):
    d = {"format": modelfile.FORMAT, "name": name}
    if supplier:
        d["supplier"] = supplier
    d.update({"network": dict(defaults.NETWORK), "motor": {**defaults.MOTOR, "harmonic": copy.deepcopy(defaults.HARMONIC)}})
    return yaml.safe_dump(d, sort_keys=False)


@pytest.fixture
def libs(tmp_path, monkeypatch):
    user, built = tmp_path / "user", tmp_path / "builtin"
    monkeypatch.setenv("SIMTOOL_USER_DIR", str(user))
    monkeypatch.setenv("SIMTOOL_BUILTIN_LIBRARY", str(built))
    w = lambda p, t: (p.parent.mkdir(parents=True, exist_ok=True), p.write_text(t, encoding="utf-8"))
    b = built / "battery_models"
    w(b / "Alpha" / "a1.simbat", bat(PACK, "A pack 10"))
    w(b / "Alpha" / "deeper" / "a2.simbat", bat(CELL, "A cell 2"))
    w(b / "Beta" / "b1.simbat", bat(PACK, "B pack", supplier="Gamma"))       # the key wins over the folder
    w(b / "flat.simbat", bat(PACK, "Flat pack"))
    w(b / "Alpha" / "broken.simbat", "format: simtool-battery-1\nkind: cell\n")
    w(user / "battery_models" / "Delta" / "mine.simbat", bat(CELL, "My cell"))
    w(user / "battery_models" / "top.simbat", bat(PACK, "My pack"))
    m = built / "thermal_models"
    w(m / "Alpha" / "m1.simmot", mot("Motor A"))
    w(m / "m2.simmot", mot("Motor B", supplier="Beta"))
    w(m / "m3.simmot", mot("Motor C"))
    w(user / "thermal_models" / "Delta" / "m4.simmot", mot("Motor D"))
    return user, built


def test_battery_supplier_from_key_then_folder(libs):
    got = {x["name"]: x for x in blib.models()}
    assert got["A pack 10"]["supplier"] == "Alpha" and got["A cell 2"]["supplier"] == "Alpha"   # first sub-folder
    assert got["B pack"]["supplier"] == "Gamma"
    assert got["Flat pack"]["supplier"] == "" and got["My pack"]["supplier"] == ""
    assert got["My cell"]["supplier"] == "Delta" and got["My cell"]["builtin"] is False     # sub-folders of the user folder
    assert got["A pack 10"]["builtin"] is True
    broken = got["broken"]
    assert "error" in broken and broken["supplier"] == "Alpha"                             # listed, never skipped


def test_battery_key_figures(libs):
    got = {x["name"]: x for x in blib.models()}
    p, c = yaml.safe_load(PACK), yaml.safe_load(CELL)
    f = got["A pack 10"]["figures"]
    ns, np_ = p["pack"]["ns"], p["pack"]["np"]
    assert f["U_nom_V"] == pytest.approx(ns * p["cell"]["nominal_V"])
    assert f["capacity_Ah"] == pytest.approx(np_ * p["cell"]["capacity_Ah"])
    assert f["E_kWh"] == pytest.approx(ns * np_ * p["cell"]["capacity_Ah"] * p["cell"]["nominal_V"] / 1000)
    assert f["c_peak_30s"] == p["pack"]["c_peak_30s"]
    assert got["A cell 2"]["figures"] == {"U_nom_V": c["cell"]["nominal_V"], "capacity_Ah": c["cell"]["capacity_Ah"]}


def test_battery_supplier_key_is_checked_and_kept(libs):
    assert bfile.check(yaml.safe_load(bat(PACK, "X", supplier="Omega"))) == []
    d = yaml.safe_load(PACK)
    d["supplier"] = "  "
    assert any("supplier" in e for e in bfile.check(d))
    d["supplier"] = 3
    assert any("supplier" in e for e in bfile.check(d))
    m = bfile.parse(bat(PACK, "X", supplier="Omega").encode(), "x.simbat")
    assert bfile.parse(bfile.to_yaml(m).encode(), "x.simbat")["supplier"] == "Omega"        # round trip
    assert "supplier" not in bfile.parse(PACK.encode(), "p.simbat")                         # files without it stay valid


def test_battery_library_operations_with_sub_folders(libs):
    assert blib.load("My cell")["name"] == "My cell"
    blib.delete("My cell")
    assert "My cell" not in [x["name"] for x in blib.models()]
    with pytest.raises(ValueError, match="built-in"):
        blib.delete("A pack 10")


def test_motor_supplier_and_figures(libs):
    got = {x["name"]: x for x in mlib.models()}
    assert got["Motor A"]["supplier"] == "Alpha"
    assert got["Motor B"]["supplier"] == "Beta"
    assert got["Motor C"]["supplier"] == ""
    assert got["Motor D"]["supplier"] == "Delta" and got["Motor D"]["builtin"] is False
    f = got["Motor A"]["figures"]
    assert f == {"ZP": defaults.MOTOR["ZP"], "U_TRAC_V": defaults.MOTOR["U_TRAC"], "patterns": len(defaults.HARMONIC)}


def test_motor_supplier_key_checked_kept_and_copied(libs):
    assert modelfile.check(yaml.safe_load(mot("X", supplier="Omega")))[0] == []
    bad = yaml.safe_load(mot("X"))
    bad["supplier"] = ""
    assert any("supplier" in e for e in modelfile.check(bad)[0])
    m = mlib.load("Motor B")
    assert m["supplier"] == "Beta"
    assert yaml.safe_load(mlib.to_yaml(m))["supplier"] == "Beta"
    data = mlib.loss_data(m)
    assert data["supplier"] == "Beta"                                                       # copied into the component
    assert mlib.from_component(data, m["network"], "Motor 1")["supplier"] == "Beta"          # and exported again
    assert "supplier" not in mlib.load("Motor A")                                           # from the folder only


def test_folder_supplier(tmp_path):
    r = tmp_path / "lib"
    assert builtin.folder_supplier(r / "A" / "B" / "x.simbat", r) == "A"
    assert builtin.folder_supplier(r / "x.simbat", r) == ""
    assert builtin.folder_supplier(tmp_path / "other" / "x.simbat", r, None) == ""
