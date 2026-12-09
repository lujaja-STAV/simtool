"""History of the changes of the project (REQ-GEN-063): each save adds, or updates within one working session, an
entry with the date, the author and what changed; the file of format 9 gets an empty history."""
import copy
import json
from pathlib import Path

import yaml

from simtool.app import api, branding
from simtool.core import history as h
from simtool.core.project import FORMAT_VERSION, empty_project, normalize

DATA = Path(__file__).parent / "data"


def _project():
    p = empty_project("Generic")
    p["architecture"]["nodes"] = [{"id": "inv1", "type": "traction_inverter", "name": "Inverter 1", "x": 10, "y": 20,
                                   "params": {"P_kW": 400}}]
    p["performance"]["cases"] = [{"id": "C-01", "name": "All-out", "load": "AW2", "vehicles": 1}]
    return p


def test_changes_are_grouped_with_the_labels_of_the_fields():
    a = _project()
    b = copy.deepcopy(a)
    b["architecture"]["nodes"][0]["params"]["P_kW"] = 450
    b["architecture"]["nodes"][0]["x"] = 300                      # a move in the diagram is not a change
    b["performance"]["cases"][0]["load"] = "AW3"
    b["performance"]["cases"].append({"id": "C-02", "name": "Degraded"})
    b["vehicle"]["davis"]["A_kN"] = 2.0
    ch = {g["group"]: g["items"] for g in h.changes(a, b)}
    assert ch["Component Inverter 1"] == ["Maximum power (DC side) (kW): 400 → 450"]
    assert ch["Case C-01 · All-out"] == ["Load case: AW2 → AW3"]
    assert ch["Simulation cases: added"] == ["C-02 · Degraded"]
    assert ch["Vehicle"] == ["Running resistance A (kN): 1.2 → 2"]
    moved = copy.deepcopy(a)
    moved["architecture"]["nodes"][0]["y"] = 999
    assert h.changes(a, moved) == []
    assert h.changes(None, a) == [{"group": "Project created", "items": []}]


def test_saves_of_one_session_update_one_entry_and_a_new_session_adds_one():
    base = _project()
    cur = copy.deepcopy(base)
    cur["performance"]["cases"][0]["vehicles"] = 2
    hist, sid = h.record(cur, base, None, "Engineer A", when="2026-12-08T09:00:00")
    assert len(hist) == 1 and hist[0]["author"] == "Engineer A" and "Case C-01" in hist[0]["summary"]
    cur["history"] = hist
    saved = copy.deepcopy(cur)
    cur2 = copy.deepcopy(cur)
    cur2["architecture"]["nodes"][0]["params"]["P_kW"] = 500
    hist2, sid2 = h.record(cur2, base, sid, "Engineer A", when="2026-12-08T10:00:00", saved=saved)
    assert sid2 == sid and len(hist2) == 1                         # same session: the entry grows
    assert {g["group"] for g in hist2[0]["changes"]} == {"Case C-01 · All-out", "Component Inverter 1"}
    cur2["history"] = hist2
    hist3, sid3 = h.record(cur2, base, sid, "Engineer A", when="2026-12-08T15:00:00", saved=saved)
    assert sid3 != sid and len(hist3) == 2                         # hours later: a new entry from the last save
    assert [g["group"] for g in hist3[1]["changes"]] == ["Component Inverter 1"]
    hist4, _ = h.record(cur2, base, sid, "Engineer B", when="2026-12-08T10:05:00", saved=saved)
    assert len(hist4) == 2 and hist4[1]["author"] == "Engineer B"  # another user: a new entry
    back = copy.deepcopy(base)
    back["history"] = hist
    hist5, sid5 = h.record(back, base, sid, "Engineer A", when="2026-12-08T09:30:00", saved=saved)
    assert hist5 == [] and sid5 == sid                             # undone back to the base: the entry goes


def test_the_note_of_an_entry_stays_when_the_session_goes_on():
    base = _project()
    cur = copy.deepcopy(base)
    cur["project"]["description"] = "x"
    hist, sid = h.record(cur, base, None, "A", when="2026-12-08T09:00:00")
    hist[0]["note"] = "motors of supplier X"
    cur["history"] = hist
    cur["project"]["description"] = "y"
    hist2, _ = h.record(cur, base, sid, "A", when="2026-12-08T09:10:00", saved=copy.deepcopy(cur))
    assert hist2[0]["note"] == "motors of supplier X"


def test_save_writes_the_history_in_the_file_with_the_user_name(tmp_path):
    branding.save_user_name("Test engineer")
    p = normalize(_project())
    f = tmp_path / "train.simtool"
    r = api.file_save(p, str(f), hist={"base": None, "saved": None, "session": None})
    assert r["history"][0]["author"] == "Test engineer" and r["history"][0]["summary"] == "Project created"
    p2 = copy.deepcopy(p)
    p2["history"] = r["history"]
    p2["performance"]["cases"][0]["load"] = "AW3"
    r2 = api.file_save(p2, str(f), hist={"base": None, "saved": json.dumps(p), "session": r["session"]})
    assert len(r2["history"]) == 1 and r2["session"] == r["session"]    # the same session: still «created»
    stored = yaml.safe_load(f.read_text(encoding="utf-8"))
    assert stored["history"] == r2["history"]
    # without history information (older clients) the file is saved as it is
    r3 = api.file_save(p2, str(f))
    assert "history" not in r3
    # from the browser (no path): the text carries the history
    d = api.dump_project(p2, {"base": json.dumps(p), "saved": json.dumps(p), "session": None})
    assert "history:" in d["text"] and d["history"][-1]["changes"][0]["group"] == "Case C-01 · All-out"


def test_timeline_puts_the_revisions_between_the_changes():
    p = _project()
    p["history"] = [{"id": "a", "date": "2026-12-01T10:00:00", "author": "A", "summary": "first", "changes": []},
                    {"id": "b", "date": "2026-12-05T10:00:00", "author": "A", "summary": "second", "changes": []}]
    p["performance"]["revisions"] = [{"code": "A0", "date": "2026-12-03 12:00", "description": "for the review"}]
    t = api.history_timeline(p)["entries"]
    assert [e.get("id") or e.get("code") for e in t] == ["b", "A0", "a"]


def test_project_of_format_9_gets_an_empty_history():
    old = yaml.safe_load((DATA / "project_format9.yaml").read_text(encoding="utf-8"))
    assert old["format_version"] == 9 and "history" not in old
    p = normalize(old)
    assert p["format_version"] == FORMAT_VERSION >= 10 and p["history"] == []
    assert p["architecture"]["nodes"][0]["name"] == "Motor 1"
