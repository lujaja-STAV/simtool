"""Own file extensions and the identifier of every simtool file (REQ-GEN-044). Invented, illustrative data only."""
import copy
from pathlib import Path

import pytest
import yaml

from simtool.app import api, files
from simtool.battery import library as blib
from simtool.battery import parse as bparse
from simtool.core import filetypes as ft
from simtool.core.project import FORMAT_VERSION, PROJECT_FORMAT, normalize
from simtool.strategy import StrategyError
from simtool.strategy import parse as sparse
from simtool.thermal import defaults, library as mlib, modelfile

DATA = Path(__file__).parent / "data"
BAT = (DATA / "battery_illustrative_pack.yaml").read_text(encoding="utf-8")
STRAT = (DATA / "strategy_illustrative.yaml").read_text(encoding="utf-8")


def motor(name="Motor F"):
    return {"name": name, "network": dict(defaults.NETWORK),
            "motor": {**defaults.MOTOR, "harmonic": copy.deepcopy(defaults.HARMONIC)}}


@pytest.fixture
def user(tmp_path, monkeypatch):
    monkeypatch.setenv("SIMTOOL_USER_DIR", str(tmp_path / "user"))
    monkeypatch.setenv("SIMTOOL_BUILTIN_LIBRARY", str(tmp_path / "builtin"))
    return tmp_path / "user"


def test_kinds_are_recognised_from_the_content():
    assert ft.detect(yaml.safe_load(BAT)) == "battery"
    assert ft.detect(yaml.safe_load(STRAT)) == "strategy"
    assert ft.detect(motor()) == "motor" and ft.detect({**motor(), "format": "simtool-motor-1"}) == "motor"
    assert ft.detect(yaml.safe_load((DATA / "project_format8.yaml").read_text(encoding="utf-8"))) == "project"
    assert ft.detect({"format": "something-else"}) is None
    assert ft.with_ext("model.yaml", "motor") == "model.simmot" and ft.with_ext("p", "project") == "p.simtool"
    assert ft.accept("battery") == ".simbat,.yaml,.yml"


def test_a_file_of_another_type_names_both_types():
    with pytest.raises(ValueError, match=r"is a traction battery model \(format simtool-battery-1\), not a traction motor model"):
        modelfile.parse(BAT, "pack.simmot")
    with pytest.raises(ValueError, match="is a traction motor model .* not a traction battery model"):
        bparse(yaml.safe_dump({**motor(), "format": "simtool-motor-1"}), "m.simbat")
    with pytest.raises(StrategyError, match="is a traction battery model"):
        sparse(BAT)
    with pytest.raises(ValueError, match="is a traction battery model .* not a simtool project"):
        api.open_project(BAT)
    with pytest.raises(ValueError, match="format = «simtool-motor-9»"):
        modelfile.parse(yaml.safe_dump({**motor(), "format": "simtool-motor-9"}), "m.simmot")


def test_motor_file_carries_its_identifier_and_old_files_are_accepted():
    m = mlib.parse(yaml.safe_dump(motor()), "old.yaml")                 # earlier version: no identifier
    text = mlib.to_yaml(m)
    assert text.startswith("format: simtool-motor-1\n")
    assert mlib.parse(text, "m.simmot")["name"] == "Motor F"


def test_libraries_read_both_extensions_and_write_the_new_one(user):
    bdir, mdir = user / blib.FAMILY, user / mlib.FAMILY
    bdir.mkdir(parents=True)
    mdir.mkdir(parents=True)
    (bdir / "old_pack.yaml").write_text(BAT, encoding="utf-8")
    (mdir / "old_motor.yml").write_text(yaml.safe_dump(motor("Old motor")), encoding="utf-8")
    assert [m["name"] for m in blib.models()] == ["Illustrative"]
    assert [m["name"] for m in mlib.models()] == ["Old motor"]
    m = bparse(BAT)
    f = blib.save(m, replace=True)                                       # replacing the old file writes a .simbat
    assert f.suffix == ".simbat" and not (bdir / "old_pack.yaml").exists()
    g = mlib.save(mlib.parse(yaml.safe_dump(motor("New motor"))))
    assert g.suffix == ".simmot" and bparse(f.read_bytes(), f.name)["name"] == "Illustrative"


def test_project_of_format_8_gets_the_identifier():
    old = yaml.safe_load((DATA / "project_format8.yaml").read_text(encoding="utf-8"))
    assert old["format_version"] == 8 and "format" not in old
    p = normalize(copy.deepcopy(old))
    assert p["format_version"] == FORMAT_VERSION >= 9
    assert list(p)[0] == "format" and p["format"] == PROJECT_FORMAT
    assert api.dump_yaml(p).startswith("format: simtool-project\n")
    again = normalize(yaml.safe_load(api.dump_yaml(p)))
    assert again["format"] == PROJECT_FORMAT and not again.get("_migration_notes")


def test_project_is_self_contained():
    """The battery model and the strategy are copied in the project, never a path to a file."""
    p = normalize(yaml.safe_load((DATA / "project_format8.yaml").read_text(encoding="utf-8")))
    text = api.dump_yaml(p)
    assert "simtool-battery-1" in text and p["vehicle"]["energy_strategies"][0]["states"]
    assert not any(s in text for s in (".simbat", ".simmot", ".simsys"))


def test_save_gives_new_files_the_project_extension(tmp_path):
    r = files.save(str(tmp_path / "train"), "format: simtool-project\n", backup=False)
    assert r["path"].endswith("train.simtool")
    r = files.save(str(tmp_path / "old.yaml"), "format: simtool-project\n", backup=False)
    assert r["path"].endswith("old.yaml")                                # a file of an earlier version stays in place


def test_example_project_opens_with_the_new_name():
    r = api.load_example("example_project.yaml")
    assert r["filename"] == "example_project.simtool" and r["project"]["format"] == PROJECT_FORMAT
