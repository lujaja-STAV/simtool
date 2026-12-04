"""Project files (REQ-GEN-036, REQ-GEN-037): save in place, whole-or-nothing writes, one backup, recovery copy,
recent projects that keep the path of their own file."""
import os

import pytest

from simtool.app import api, files


@pytest.fixture
def folder(tmp_path):
    """Project files in their own folder (the user folder of the tests is also under tmp_path)."""
    d = tmp_path / "projects"
    d.mkdir()
    files._BACKED_UP.clear()
    return d


def _project(name="Saved project"):
    p = api.new_project()["project"]
    p["project"]["name"] = name
    return p


def test_save_in_place_and_reopen(folder):
    f = folder / "train.yaml"
    out = api.file_save(_project("First"), str(f))
    assert out["path"] == str(f.resolve()) and out["backup"] is None
    assert list(folder.iterdir()) == [f]                       # no temporary file left behind
    again = api.file_open(str(f))
    assert again["path"] == str(f.resolve()) and again["filename"] == "train.yaml"
    assert again["project"]["project"]["name"] == "First"
    api.file_save(_project("Second"), str(f))                     # same file, no new copy
    assert api.file_open(str(f))["project"]["project"]["name"] == "Second"
    bak = folder / "train.yaml.bak"
    assert bak.is_file() and "First" in bak.read_text()          # the state before the first overwrite
    api.file_save(_project("Third"), str(f))
    assert "First" in bak.read_text()                             # one backup per session, not per save
    assert sorted(x.name for x in folder.iterdir()) == ["train.yaml", "train.yaml.bak"]


def test_extension_added(folder):
    out = api.file_save(_project(), str(folder / "noext"))
    assert out["name"] == "noext.simtool"                  # REQ-GEN-044


def test_write_is_whole_or_nothing(folder, monkeypatch):
    f = folder / "p.yaml"
    api.file_save(_project("Good"), str(f))

    def broken_fsync(fd):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(os, "fsync", broken_fsync)
    with pytest.raises(api.UserError, match="No space left"):
        api.file_save(_project("Bad"), str(f))
    assert api.file_open(str(f))["project"]["project"]["name"] == "Good"
    assert [x.name for x in folder.iterdir() if x.suffix == ".tmp"] == []


def test_clear_errors(folder):
    with pytest.raises(api.UserError, match="does not exist"):
        api.file_save(_project(), str(folder / "gone" / "p.yaml"))
    ro = folder / "ro.yaml"
    ro.write_text("x")
    ro.chmod(0o444)
    if not os.access(ro, os.W_OK):                                # (root ignores the read-only flag)
        with pytest.raises(api.UserError, match="read-only"):
            api.file_save(_project(), str(ro))
    with pytest.raises(api.UserError, match="does not exist"):
        api.file_open(str(folder / "missing.yaml"))


def test_recovery_copy_and_clear_on_save(folder):
    assert api.recovery_get()["recovery"] is None
    api.recovery_save(_project("Not yet saved"), "project.yaml")
    r = api.recovery_get()["recovery"]
    assert r["project_name"] == "Not yet saved" and r["path"] is None and r["time"] > 0
    api.file_save(_project(), str(folder / "x.yaml"))           # saving to a file drops the recovery copy
    assert api.recovery_get()["recovery"] is None
    api.recovery_save(_project(), "x.yaml", str(folder / "x.yaml"))
    assert api.recovery_get()["recovery"]["path"] == str(folder / "x.yaml")
    api.recovery_clear()
    assert api.recovery_get()["recovery"] is None


def test_recent_project_reopens_its_own_file(folder):
    f = folder / "line.yaml"
    api.file_save(_project("On disk"), str(f))
    rec = api.recent_list()["recent"]
    assert rec[0]["path"] == str(f.resolve())
    p = _project("Changed outside")
    f.write_text(api.dump_yaml(p))
    o = api.recent_open(rec[0]["file"])
    assert o["path"] == str(f.resolve()) and o["project"]["project"]["name"] == "Changed outside"
    f.unlink()                                                    # file gone: the copy, without a path, with a note
    o = api.recent_open(rec[0]["file"])
    assert o["path"] is None and o["project"]["project"]["name"] == "On disk" and "not found" in o["notes"][-1]


def test_two_projects_with_the_same_name_in_different_folders(folder):
    (folder / "a").mkdir()
    (folder / "b").mkdir()
    api.file_save(_project("A"), str(folder / "a" / "project.yaml"))
    api.file_save(_project("B"), str(folder / "b" / "project.yaml"))
    rec = api.recent_list()["recent"]
    assert len(rec) == 2 and rec[0]["file"] != rec[1]["file"]
