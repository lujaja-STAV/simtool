"""Schematics (REQ-SCH-003…028): list reading, joined vehicle, validation and the DC network against analytical
solutions. Only invented lists (REQ-SCH-007)."""
import io
import math

import pytest

from simtool import schematics as sch
from simtool.schematics import example, lists
from simtool.schematics.lists import DEVICE_COLUMNS, WIRE_COLUMNS, cable_section, revision_from_name
from simtool.schematics.model import solve, validate

LIB = [{"match": {"type": "APPARATUS"}, "links": []}, {"match": {"type": "TERMINAL"}, "bridge_all": True}]


def book(head, rows, title_rows=0):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    for _ in range(title_rows):
        ws.append(["Wire list of a car — document EX-001"])
    ws.append(list(head))
    for r in rows:
        ws.append([str(x) for x in r])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def wire(name, ct, ln, sig, da, pa, za, db, pb, zb, cid=""):
    return (name, ct, ln, "", sig, "", cid, "", "", da, pa, za, za, "", db, pb, zb, zb, "")


@pytest.mark.parametrize("text, sec, sh", [("SINGLE CORE 600V 2.5 M", 2.5, False), ("XX 1.8/3kV CU 70 MM S", 70, True),
                                           ("DATA 4x(2x24AWG)+P", 0.205, False), ("4x22AWG-BUS", 0.326, False),
                                           ("SPECIAL CABLE", None, False), ("", None, False)])
def test_cross_section_from_the_cable_type(text, sec, sh):
    s, shielded = cable_section(text)
    assert (s == pytest.approx(sec) if sec else s is None) and shielded == sh


def test_lists_recognised_by_header_even_below_a_title():
    raw = book(WIRE_COLUMNS, [wire("W1", "X 600V 2.5 M", "1000", "03", "A-1", "1", "A10", "A-2", "1", "B10")],
               title_rows=2)
    p = lists.read(raw, "EX_C3_wires.xlsx")
    assert p["kind"] == "wires" and p["header_row"] == 3 and p["rows"][0]["NAME"] == "W1"
    assert p["car"] in ("A", "B")
    with pytest.raises(ValueError, match="no header row"):
        lists.read(book(["FOO", "BAR"], [("1", "2")]), "other.xlsx")
    assert revision_from_name("EX0001_A_B0_device_list.xlsx") == "B0"
    bad = lists.read(book(WIRE_COLUMNS, [wire("W1", "X", "12a", "03", "A-1", "1", "A1", "A-2", "1", "A1")]), "w.xlsx")
    assert bad["report"]["bad"] and "not a number" in bad["report"]["bad"][0]["detail"]


def _loop_project(load_type, P, R_int_mohm=10.0, section=2.5, length_mm=10000):
    """Battery 110 V → wire + → load → wire − → battery, all in car A."""
    files = [{"kind": "wires", "car": "A", "name": "w.xlsx", "rows": [
        {"NAME": "W1", "CABLE TYPE": f"X 600V {section} M", "LENGTH": str(length_mm), "SIGNAL": "03",
         "DEVICE ORIG": "BT", "PIN ORIG": "+", "ZONE LOC ORIG": "A1", "DEVICE DEST": "LD", "PIN DEST": "+",
         "ZONE LOC DEST": "A2", "_row": 2},
        {"NAME": "W2", "CABLE TYPE": f"X 600V {section} M", "LENGTH": str(length_mm), "SIGNAL": "03",
         "DEVICE ORIG": "LD", "PIN ORIG": "-", "ZONE LOC ORIG": "A2", "DEVICE DEST": "BT", "PIN DEST": "-",
         "ZONE LOC DEST": "A1", "_row": 3}]}]
    ds = sch.build(files, ["A"])
    st = sch.settings({"schematics": {
        "U_nom_V": 110, "sources": [{"car": "A", "device": "BT", "pin_pos": "+", "pin_neg": "-", "U_nom_V": 110,
                                     "R_int_mohm": R_int_mohm}],
        "loads": [{"id": "L", "car": "A", "device": "LD", "pin_pos": "+", "pin_neg": "-", "P_W": P,
                   "type": load_type}]}})
    return ds, st, R_int_mohm * 1e-3 + 2 * 0.0175 * (length_mm / 1000) / section


def test_dc_loop_with_impedance_load_analytic():
    ds, st, Rs = _loop_project("Z", 1100.0)
    res = solve(ds, st, LIB, {"level": "nom"})
    RL = 110 ** 2 / 1100.0
    I = 110 / (Rs + RL)
    load = res["loads"][0]
    assert load["U_V"] == pytest.approx(I * RL, rel=1e-6)
    w1 = next(b for b in res["branches"] if b["name"] == "W1")
    assert abs(w1["I_A"]) == pytest.approx(I, rel=1e-6)
    assert w1["P_W"] == pytest.approx(I * I * 0.0175 * 10 / 2.5, rel=1e-6)


def test_dc_loop_with_constant_power_load_analytic():
    ds, st, Rs = _loop_project("P", 2000.0, section=1.5, length_mm=40000)
    res = solve(ds, st, LIB, {"level": "nom"})
    V = (110 + math.sqrt(110 ** 2 - 4 * Rs * 2000.0)) / 2          # V = U − R·P/V
    assert res["loads"][0]["U_V"] == pytest.approx(V, rel=1e-5)
    I = 2000.0 / V
    assert res["loads"][0]["drop_V"] == pytest.approx(110 - 0.010 * I - V, rel=1e-4)   # from the terminals


def _example_ds():
    files = []
    for name, raw in example.workbooks().items():
        p = lists.read(raw, name)
        files.append({**p, "car": p["car"]})
    return sch.build(files, ["A", "B", "C"])


def _example_settings(**kw):
    return sch.settings({"schematics": {**example.project_section(), **kw}})


def test_example_vehicle_joined_validated_and_solved():
    ds = _example_ds()
    assert {c for c in ds["cars"]} == {"A", "B"}
    assert sum(1 for w in ds["wires"] if w["name"] == "W009") == 1          # listed in both cars, counted once
    w9 = next(w for w in ds["wires"] if w["name"] == "W009")
    assert w9["a"][0] == "A" and w9["b"][0] == "B"                         # car of each end from its zone
    assert ds["devices"][("A", "SN-B10-XP1")]["parent"] == "SN-B10"
    assert len(ds["devices"][("A", "BT-F01")]["parts"]) == 2
    assert ds["cables"][("A", "C20")]["shielded"]                           # shield wire of the same ID.CABLE (SCH-027)
    lib = sch.store.library()
    st = _example_settings()
    cur = sch.effective(ds, st, sch.model.cable_lookup(st, []))
    v = validate(cur, st, lib, ["A", "B", "C"])
    kinds = {(x["kind"], x["level"]) for x in v}
    assert ("length 0", "info") in kinds and not any(x["level"] == "error" for x in v)
    assert not any(x["kind"] == "no library entry" for x in v)               # plural classes matched (SCH-033)
    assert ("length", "warning") in kinds and ("car not imported", "info") in kinds
    assert not any(x["kind"] == "length" and x["ref"] == "W011" for x in v)  # corrected in the example project
    islands = [x for x in v if x["kind"] == "island"]
    assert len(islands) == 1 and "LT-E12" in islands[0]["detail"]          # the reading lamp of car B
    assert all(x["fix"]["where"] in ("simtool", "schematic", "both") and x["sig"] for x in v)
    res = solve(cur, st, lib, {"level": "nom"})                              # all contacts closed (SCH-041)
    fed = {l["id"] for l in res["loads"] if l["fed"]}
    assert fed == {"D1", "D2", "D3", "D4"}                                   # D5: W104 has no length; D6: island
    assert all(0 < l["drop_V"] < 10 for l in res["loads"] if l["fed"])
    assert not any(w["kind"] in ("fuse", "ampacity") for w in res["warnings"])   # no fuse check (SCH-042)
    assert res["devices"] and all(d["U_V"] <= 110 + 1e-9 for d in res["devices"])
    d1 = next(l for l in res["loads"] if l["id"] == "D1")
    path = sch.load_path(res, st, d1)
    assert path["found"] and path["total_drop_V"] == pytest.approx(d1["drop_V"], rel=1e-6)
    assert path["worst"]["name"] in {s["name"] for s in path["segments"]}
    assert sum(s["share"] for s in path["segments"]) == pytest.approx(1.0)
    fix = sch.effective(ds, _example_settings(corrections=example.CORRECTIONS + [
        {"item": "wire", "car": "B", "name": "W104", "field": "length_mm", "value": 5000}]), sch.model.cable_lookup(st, []))
    res2 = solve(fix, st, lib, {"level": "nom"})
    assert "D5" in {l["id"] for l in res2["loads"] if l["fed"]}               # the socket is fed once corrected
    low = solve(cur, st, lib, {"level": "min", "load_factor": 1.0})
    assert all(l["U_V"] < 77 for l in low["loads"] if l["fed"] and l["type"] == "P") or low["warnings"]


def test_library_class_match_ignores_case_spaces_and_plural():
    from simtool.schematics.model import class_key, library_entry
    assert class_key(" terminal  boards ") == class_key("TERMINAL BOARD") == "TERMINAL BOARD"
    lib = [{"match": {"type": "Relay"}, "links": [{"a": "11", "b": "14", "kind": "contact"}]},
           {"match": {"type": "TERMINAL BOARD"}, "bridge_all": True}]
    assert library_entry(lib, {"type": "RELAYS"}) is lib[0]
    assert library_entry(lib, {"type": "terminal boards"}) is lib[1]
    assert library_entry(lib, {"type": "CONNECTORS"}) is None


def test_corrections_cable_library_and_precedence():
    from simtool.schematics.model import cable_lookup, correction, effective
    ds = _example_ds()
    st = _example_settings()
    w103 = lambda d: next(w for w in d["wires"] if w["name"] == "W103")     # noqa: E731
    assert w103(ds)["section"] is None                                       # «SPECIAL CABLE FLEX»: no cross-section
    cur = effective(ds, st, cable_lookup(st, []))                            # project copy of the library
    assert w103(cur)["section"] == 4.0 and w103(cur)["origin"] == "library"
    own = [{"name": "SPECIAL CABLE FLEX", "section_mm2": 6.0}]               # the user library wins over the copy
    assert w103(effective(ds, st, cable_lookup(st, own)))["section"] == 6.0
    c = correction("wire", "B", "W103", "section_mm2", "10", None)
    cur = effective(ds, {**st, "corrections": [c]}, cable_lookup(st, own))  # the correction wins over the library
    assert w103(cur)["section"] == 10.0 and w103(cur)["origin"] == "correction"
    assert w103(cur)["corrected"] == {"section_mm2": None}
    c = correction("wire", "A", "W001", "cable_type", "SINGLE CORE 600V 25 M", "")
    cur = effective(ds, {**st, "corrections": [c]}, {})
    assert next(w for w in cur["wires"] if w["name"] == "W001")["section"] == 25.0
    c = correction("device", "A", "XX-K01", "type", "CONTACTORS")
    cur = effective(ds, {**st, "corrections": [c]}, {})
    assert cur["devices"][("A", "XX-K01")]["type"] == "CONTACTORS"
    with pytest.raises(ValueError, match="cannot be corrected"):
        correction("wire", "A", "W001", "signal", "03")
    with pytest.raises(ValueError, match="not a valid length"):
        correction("wire", "A", "W001", "length_mm", "abc")


def _api_project():
    from simtool.app import api
    p = api.new_project()["project"]
    ex = api.sch_example()
    p["schematics"] = {**api.sch_import(p, ex["files"], "B0")["schematics"], "sources": ex["sources"],
                       "loads": ex["loads"], "scenarios": ex["scenarios"], "cable_types": ex["cable_types"]}
    return api, p, ex


def test_new_revision_changes_and_corrections():
    """REQ-SCH-019, 039: changes against the previous revision; corrections kept while the lists have no value."""
    api, p, ex = _api_project()
    p["schematics"]["corrections"] = [
        api.sch_correct(p, "wire", "A", "W011", "length_mm", 17500)["corrections"][0],
        api.sch_correct(p, "wire", "B", "W104", "length_mm", 4000)["corrections"][0]]
    assert {c["original"] for c in p["schematics"]["corrections"]} == {""}
    rows_b = [list(r) for r in example.WIRES["B"]]
    for r in rows_b:
        if r[0] == "W104":
            r[2] = "4200"                                    # the new list brings a length: the list wins
        if r[0] == "W101":
            r[2] = "9000"
    rows_b = [r for r in rows_b if r[0] != "W102"] + [["W120", "SINGLE CORE 600V 1.5 M", "3000", "03", "", "LT-E11",
                                                       "-", "B20", "XX-X11-02", "4", "B14"]]
    full = [(n, ct, ln, "", sig, "", cid, "", "", da, pa, za, za, "", db, pb, zb, zb, "")
            for n, ct, ln, sig, cid, da, pa, za, db, pb, zb in rows_b]
    up = api.sch_upload(book(WIRE_COLUMNS, full), "EX0002_B_B1_wire_list.xlsx")
    new = api.sch_import(p, [{"hash": up["hash"], "name": up["name"], "car": "B"}], "B1")["schematics"]
    rev = new["revisions"][-1]
    assert rev["cars"] == ["B"] and rev["previous"] == "B0"
    c = rev["changes"]["counts"]
    assert c == {"wire added": 1, "wire removed": 1, "wire changed": 2}
    assert any("length 8000 ⇒ 9000" in i["detail"] for i in rev["changes"]["items"])
    assert [x["name"] for x in new["corrections"]] == ["W011"]               # car A not re-imported: kept
    assert [(x["name"], "4200" in x["reason"]) for x in rev["discarded"]] == [("W104", True)]
    p["schematics"] = new
    info = api.sch_info(p)
    assert info["changes"]["changes"]["counts"]["wire removed"] == 1


def test_pins_proposed_and_validated():
    """REQ-SCH-032, 043."""
    api, p, _ = _api_project()
    bt = api.sch_device(p, "A", "BT-G01")
    assert bt["proposed"] == {"pin_pos": "+", "pin_neg": "PE"} or bt["proposed"]["pin_pos"] == "+"
    sock = api.sch_device(p, "B", "PS-X21")
    assert sock["proposed"] == {"pin_pos": "L+", "pin_neg": "M"}
    assert {x["pin"] for x in sock["pins"]} == {"L+", "M"} and sock["pins"][0]["wires"][0]["to"]
    with pytest.raises(api.UserError, match="no wired pins"):
        api.sch_device(p, "A", "NOT-THERE")
    p["schematics"]["loads"] = p["schematics"]["loads"] + [
        {"id": "X1", "name": "Bad pin", "car": "A", "device": "LT-E01", "pin_pos": "+", "pin_neg": "9", "P_W": 1},
        {"id": "X2", "name": "Same pin", "car": "A", "device": "LT-E01", "pin_pos": "+", "pin_neg": "+", "P_W": 1}]
    errs = [v["detail"] for v in api.sch_info(p)["validation"] if v["level"] == "error"]
    assert any("Bad pin" in e and "«9»" in e for e in errs) and any("Same pin" in e and "same pin" in e for e in errs)


def test_warnings_grouped_acknowledged_and_exported():
    """REQ-SCH-034."""
    api, p, _ = _api_project()
    info = api.sch_info(p)
    kinds = [g["kind"] for g in info["groups"]]
    assert kinds.index("length") < kinds.index("length 0")                  # warnings before information
    g = next(g for g in info["groups"] if g["kind"] == "length")
    assert g["fix"]["where"] == "both" and g["open"] == 2
    item = next(v for v in info["validation"] if v["kind"] == "length" and v["ref"] == "W104")
    p["schematics"]["acknowledged"] = [{"kind": "length", "car": "B", "ref": "W104", "sig": item["sig"], "note": "ok"},
                                       {"kind": "cable cores", "all": True, "note": "known"}]
    info = api.sch_info(p)
    g = next(g for g in info["groups"] if g["kind"] == "length")
    assert g["acked"] == 1 and g["open"] == 1
    v = next(v for v in info["validation"] if v["kind"] == "length" and v["ref"] == "W104")
    assert v["ack"]["note"] == "ok"
    p["schematics"]["acknowledged"][0]["sig"] = "changed"                    # the data changed: it reappears
    assert next(v for v in api.sch_info(p)["validation"] if v["ref"] == "W104" and v["kind"] == "length")["ack"] is None
    xl = api.sch_warnings_export(p)
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(xl))
    assert any("schematic" in n for n in wb.sheetnames)


def test_network_view_train_car_and_search():
    """REQ-SCH-038."""
    api, p, _ = _api_project()
    p["vehicle"]["layout"]["cars"] = [{"name": "A", "letter": "A", "bogies": [2]}, {"name": "B", "letter": "B", "bogies": [2]},
                                      {"name": "C", "letter": "C", "bogies": [2]}]
    tr = api.sch_view(p)["train"]
    assert [c["car"] for c in tr["cars"]] == ["A", "B", "C"] and not tr["cars"][2]["imported"]
    assert {(l["a"], l["b"]) for l in tr["links"]} == {("A", "B"), ("B", "C")}
    car = api.sch_view(p, "B")["car"]
    nodes = {n["tag"]: n for n in car["nodes"]}
    assert nodes["LT-E12"].get("island") and nodes["XX-X12"].get("island")
    x31 = next(n for t, n in nodes.items() if t.startswith("XX-X31"))
    assert any("not imported" in o for o in x31["open"]) and x31["external"]   # wire to car C
    assert nodes["XX-X11"]["zkey"] == "14" and nodes["XX-X11"]["signal"] == "03"
    a = api.sch_view(p, "A")["car"]
    sn = next(n for n in a["nodes"] if n["tag"] == "SN-B10")                 # connector folded into its apparatus
    assert any(x["label"].startswith("XP1:") for x in sn["pins"]) or "SN-B10-XP1" not in {n["tag"] for n in a["nodes"]}
    assert api.sch_find(p, "w10")["found"][0]["ref"].startswith("W10")
    r = api.sch_calc(p, "nom")
    assert r["nodes"] and r["currents"] and r["devices"]


def test_example_project_has_schematics_at_first_open():
    """REQ-SCH-044: lists regenerated on any computer, the calculation runs at first open."""
    from simtool.app import api
    p = api.load_example("example_project.yaml")["project"]
    sch._DS.clear()
    sch.store._CACHE.clear()
    info = api.sch_info(p)
    assert not info.get("error") and info["coverage"]["cars"] == ["A", "B"]
    assert any(c["type"] == "SPECIAL CABLE FLEX" and c["section_mm2"] == 4.0 for c in info["cable_types"])
    assert info["corrections"] and any(g["kind"] == "island" for g in info["groups"])
    r = api.sch_calc(p, "nom")
    assert sum(l["fed"] for l in r["loads"]) >= 4
    assert len(p["schematics"]["scenarios"]) == 2


def test_cable_types_saved_in_the_shared_library():
    from simtool.vehicle.cables import library
    api, p, _ = _api_project()
    out = api.sch_cable_types_save(p, [{"type": "SPECIAL CABLE FLEX", "section_mm2": "6", "shielded": True}])
    assert out["cable_types"]["SPECIAL CABLE FLEX"]["section_mm2"] == 6.0
    t = next(t for t in library() if t["name"] == "SPECIAL CABLE FLEX")
    assert t["source"] == "user" and t["shielded"] and t["R20_ohm_per_km"] > 0
    p["schematics"]["cable_types"] = out["cable_types"]
    info = api.sch_info(p)
    assert next(c for c in info["cable_types"] if c["type"] == "SPECIAL CABLE FLEX")["section_mm2"] == 6.0


def test_api_flow_example_import_validate_calculate_path_export():
    api, p, ex = _api_project()
    assert {f["kind"] for f in ex["files"]} == {"wires", "devices"} and {f["car"] for f in ex["files"]} == {"A", "B"}
    info = api.sch_info(p)
    assert info["coverage"]["phase"] == "design (partial)" and info["coverage"]["cars"] == ["A", "B"]
    assert any(s["code"] == "03" and s["calc"] for s in info["signals"])
    assert all(c["has_entry"] for c in info["classes"])
    r = api.sch_calc(p, "nom")
    assert sum(l["fed"] for l in r["loads"]) == 3 and r["wires"]           # W011 not corrected here
    path = api.sch_path(p, "nom", "D1")
    assert path["found"] and path["segments"]
    xl = api.sch_export(p)
    assert xl[:2] == b"PK"
    p2 = {**p, "schematics": {**p["schematics"], "revisions": p["schematics"]["revisions"]}}
    p2["schematics"]["revisions"][-1]["files"][0]["hash"] = "missing"
    sch._DS.clear()
    assert "import them again" in api.sch_info(p2)["error"]


# ----------------------------------------------------------------------------- terminal boards (REQ-SCH-046)
def _strip_project(lib_entry):
    """Battery → terminal strip XT1 (pins 1/2 carry +, 4/5 carry −, invented) → load, all in car A."""
    def w(name, da, pa, db, pb, row):
        return {"NAME": name, "CABLE TYPE": "X 600V 2.5 M", "LENGTH": "5000", "SIGNAL": "03", "DEVICE ORIG": da,
                "PIN ORIG": pa, "ZONE LOC ORIG": "A1", "DEVICE DEST": db, "PIN DEST": pb, "ZONE LOC DEST": "A2",
                "_row": row}
    files = [{"kind": "devices", "car": "A", "name": "d.xlsx", "rows": [
                {"NAME": "XT1", "TYPE": "TERMINAL BOARDS", "_row": 2}, {"NAME": "BT", "TYPE": "APPARATUS", "_row": 3},
                {"NAME": "LD", "TYPE": "APPARATUS", "_row": 4}]},
             {"kind": "wires", "car": "A", "name": "w.xlsx", "rows": [
                w("W1", "BT", "+", "XT1", "1", 2), w("W2", "XT1", "1A", "LD", "+", 3),
                w("W3", "LD", "-", "XT1", "4", 4), w("W4", "XT1", "4A", "BT", "-", 5),
                w("W5", "XT1", "2", "XT1", "5", 6)]}]
    ds = sch.build(files, ["A"])
    st = sch.settings({"schematics": {
        "U_nom_V": 110, "sources": [{"car": "A", "device": "BT", "pin_pos": "+", "pin_neg": "-", "U_nom_V": 110,
                                     "R_int_mohm": 10}],
        "loads": [{"id": "L", "car": "A", "device": "LD", "pin_pos": "+", "pin_neg": "-", "P_W": 550, "type": "Z"}]}})
    return ds, st, [{"match": {"type": "APPARATUS"}, "links": []}, lib_entry]


def test_terminal_board_joins_only_pins_of_the_same_terminal():
    from simtool.schematics.model import terminal_links
    got = {(x["a"], x["b"]) for x in terminal_links({"1", "1A", "1B", "2", "4", "5", "6"})}
    assert got == {("1", "1A"), ("1", "1B")}
    assert terminal_links({"1", "2"}) == []
    assert {(x["a"], x["b"]) for x in terminal_links({"1", "2"}, single=True)} == {("1", "2")}
    # a class entry with bridge_all (old libraries) no longer shorts + and − of a strip
    for entry in ({"match": {"type": "TERMINAL BOARDS"}, "rule": "terminal"},
                  {"match": {"type": "TERMINAL BOARDS"}, "bridge_all": True}):
        ds, st, lib = _strip_project(entry)
        res = solve(ds, st, lib, {"level": "nom"})
        load = res["loads"][0]
        assert load["U_V"] > 100                                   # both potentials solved, no short
    # an explicit single bar (by device) still bridges every pin: here it shorts the supply, as the user asked
    ds, st, lib = _strip_project({"match": {"device": "XT1"}, "bridge_all": True})
    res = solve(ds, st, lib, {"level": "nom"})
    assert res["loads"][0]["U_V"] is None or res["loads"][0]["U_V"] < 1


# ----------------------------------------------------------------------------- roles and rules (REQ-SCH-047…052)
def test_pin_pair_rules():
    from simtool.schematics import roles
    assert roles.pole_pairs({"1", "2", "3", "4", "5", "6", "A1", "A2"}) == [("1", "2"), ("3", "4"), ("5", "6")]
    assert roles.pole_pairs({"L1", "T1", "L3", "T3"}) == [("L1", "T1"), ("L3", "T3")]
    got = roles.contact_pairs({"13", "14", "21", "22", "31", "32", "34", "A1", "A2"})
    assert ("13", "14") in got and ("21", "22") in got and ("31", "34") in got and ("31", "32") not in got
    assert ("31", "32") in roles.contact_pairs({"31", "32", "34"}, changeover="nc")
    assert not any("A1" in p for p in got)                                     # a coil is never bridged
    pins = {("A", "XX-X5-XS"): {"1", "2"}, ("A", "XX-X5-XP"): {"1", "2", "3"}, ("A", "YY-X1-XS2"): {"1"}}
    assert sorted(roles.mating_pairs(pins)) == [(("A", "XX-X5-XS", "1"), ("A", "XX-X5-XP", "1")),
                                                (("A", "XX-X5-XS", "2"), ("A", "XX-X5-XP", "2"))]


def test_roles_from_library_most_specific_first():
    from simtool.schematics import roles
    dev = {"car": "A", "tag": "K1", "type": "RELAYS", "reference": "R-1"}
    assert roles.role_of([], dev)["role"] == "pass" and roles.role_of([], dev)["origin"] == "class rule"
    lib = [{"match": {"type": "RELAYS"}, "role": "load"}, {"match": {"reference": "R-1"}, "role": "ignore"},
           {"match": {"device": "K1", "car": "A"}, "role": "pass", "links": [{"a": "11", "b": "14"}], "learnt": True}]
    r = roles.role_of(lib, dev)
    assert r["role"] == "pass" and r["origin"] == "this device (taught)" and r["links"]
    assert roles.role_of(lib[:2], dev)["role"] == "ignore"
    assert roles.role_of(lib[:1], dev)["role"] == "load"
    assert roles.role_of([], {**dev, "type": "APPARATUS"})["role"] == "blackbox"


def test_blocking_devices_teaching_and_proposed_loads(monkeypatch, tmp_path):
    """Battery → relay K1 (pins 11/14, unknown class) → lamp: K1 blocks; once taught, the lamp is reached and proposed."""
    monkeypatch.setenv("SIMTOOL_USER_DIR", str(tmp_path))
    from simtool.schematics import roles, store

    def w(name, da, pa, db, pb, row):
        return {"NAME": name, "CABLE TYPE": "X 600V 1.5 M", "LENGTH": "3000", "SIGNAL": "03", "DEVICE ORIG": da,
                "PIN ORIG": pa, "ZONE LOC ORIG": "A1", "DEVICE DEST": db, "PIN DEST": pb, "ZONE LOC DEST": "A2",
                "_row": row}
    files = [{"kind": "devices", "car": "A", "name": "d.xlsx", "rows": [
                {"NAME": "BT", "TYPE": "BATTERIES", "_row": 2}, {"NAME": "K1", "TYPE": "SPECIAL DEVICES", "_row": 3},
                {"NAME": "LT", "TYPE": "LAMPS", "_row": 4}]},
             {"kind": "wires", "car": "A", "name": "w.xlsx", "rows": [
                w("W1", "BT", "+", "K1", "11", 2), w("W2", "K1", "14", "LT", "+", 3), w("W3", "LT", "-", "BT", "-", 4)]}]
    ds = sch.build(files, ["A"])
    st = sch.settings({"schematics": {"U_nom_V": 110, "sources": [
        {"car": "A", "device": "BT", "pin_pos": "+", "pin_neg": "-", "U_nom_V": 110, "R_int_mohm": 10}]}})
    a = roles.analysis(ds, st, store.library())
    assert [b["tag"] for b in a["blocking"]] == ["K1"] and a["blocking"][0]["cut_off"] >= 1
    assert a["coverage"] < 1
    store.teach(roles.teach_entry("device", ds["devices"][("A", "K1")], "pass", [("11", "14")]))
    a = roles.analysis(ds, st, store.library())
    assert not a["blocking"] and a["coverage"] == 1
    assert [p["device"] for p in a["proposed_loads"]] == ["LT"]


# ----------------------------------------------------------------------------- links with the vehicle model (REQ-SCH-016…023)
def _linked_world():
    """Car A: battery BT1 and charger PS1 joined by two wires; a power cable C7 (two cores) BT1 → PS1; a fan."""
    def w(name, da, pa, db, pb, row, cid="", ln="4000", ct="SINGLE CORE 600V 16 MM"):
        return {"NAME": name, "CABLE TYPE": ct, "LENGTH": ln, "SIGNAL": "03", "DEVICE ORIG": da, "PIN ORIG": pa,
                "ZONE LOC ORIG": "A1", "DEVICE DEST": db, "PIN DEST": pb, "ZONE LOC DEST": "A2", "ID.CABLE": cid,
                "_row": row}
    files = [{"kind": "devices", "car": "A", "name": "d.xlsx", "rows": [
                {"NAME": "BT1", "TYPE": "APPARATUS", "DESCRIPTION": "Battery 110 V", "_row": 2},
                {"NAME": "PS1", "TYPE": "APPARATUS", "DESCRIPTION": "LVPS 12 kW", "_row": 3},
                {"NAME": "FN1", "TYPE": "APPARATUS", "DESCRIPTION": "Saloon fan", "_row": 4},
                {"NAME": "FN2", "TYPE": "APPARATUS", "DESCRIPTION": "Saloon fan", "_row": 5}]},
             {"kind": "wires", "car": "A", "name": "w.xlsx", "rows": [
                w("W1", "BT1", "+", "PS1", "+", 2, "C7"), w("W2", "BT1", "-", "PS1", "-", 3, "C7")]}]
    ds = sch.build(files, ["A"])
    project = {"vehicle": {"layout": {"cars": [{"name": "Car A", "letter": "A"}]}},
               "architecture": {"nodes": [{"id": "b", "type": "battery", "name": "Battery", "params": {"car": 1}},
                                          {"id": "c", "type": "battery_charger", "name": "LVPS", "params": {"car": 1}},
                                          {"id": "i", "type": "traction_inverter", "name": "Inv", "params": {"car": 1}}],
                                "links": [{"id": "l1", "from": {"node": "c", "port": "out"}, "to": {"node": "b", "port": "lv"},
                                           "cable": {"name": "LV1", "type": "X", "length_m": 1, "parallel": 1}}]},
               "auxiliaries": {"loads": []}, "schematics": {}}
    return ds, project


def test_link_proposals_and_consistency():
    from simtool.schematics import links
    ds, p = _linked_world()
    props = {x["node"]: x["device"] for x in links.proposals(p, ds)}
    assert props == {"b": "BT1", "c": "PS1"}
    p["schematics"]["rejected_links"] = ["b|A|BT1"]
    assert "b" not in {x["node"] for x in links.proposals(p, ds)}
    for n in p["architecture"]["nodes"]:
        n["tags"] = {"b": ["BT1"], "c": ["PS1"]}.get(n["id"], [])
    cons = links.consistency(p, ds)
    assert [x["name"] for x in cons["no_device"]] == ["Inv"] and not cons["missing"] and not cons["wrong_car"]
    ac = links.ac_loads(p, ds, "B0")
    assert ac[0]["units"] == {"1": 2} and ac[0]["origin"] == "schematic rev. B0"


def test_published_resistance_and_linked_cable():
    from simtool.schematics import links, store
    ds, p = _linked_world()
    for n in p["architecture"]["nodes"]:
        n["tags"] = {"b": ["BT1"], "c": ["PS1"]}.get(n["id"], [])
    st = sch.settings({"schematics": {}})
    r = links.connection_resistances(p, ds, st, store.library(), "B0")
    assert r and r[0]["R_mohm"] == pytest.approx(2 * 0.0175 * 4 / 16 * 1e3, rel=1e-6)   # loop of 4 m of 16 mm²
    prop = links.cable_proposals(p, ds)
    assert prop and prop[0]["id"] == "C7" and prop[0]["by"] == "cable"
    cab = p["architecture"]["links"][0]["cable"]
    cab.update(mode="schematic", schematic=[{"car": "A", "id": "C7", "by": "cable"}], poles=2)
    ch = links.sync_cables(p, ds, "B0")
    assert cab["length_m"] == 4.0 and cab["type"] == "SINGLE CORE 600V 16 MM" and cab["parallel"] == 1
    assert cab["origin"] == "schematic rev. B0" and ch
    ds2, _ = _linked_world()
    ds2["wires"] = [w for w in ds2["wires"] if w.get("id_cable") != "C7"]               # renamed in a new revision
    links.sync_cables(p, ds2, "B1")
    assert cab["broken"].startswith("link broken") and cab["length_m"] == 4.0          # keeps the last values


def test_schematics_pdf_report():
    from simtool.app import api
    p = api.load_example("example_project.yaml")["project"]
    assert api.sch_pdf(p)[:4] == b"%PDF"


def _synthetic_vehicle(n_per_car: int, cars: str = "ABCDE") -> dict:
    """Invented vehicle of the size of a real one (REQ-SCH-064): per car two terminal boards, n breakers and n lamps,
    five wires per lamp; the battery in car A; the cars chained by their terminal boards."""
    from simtool.schematics import store
    from simtool.schematics.example import _book
    from simtool.schematics.lists import DEVICE_COLUMNS, WIRE_COLUMNS, read
    files = []
    for ci, c in enumerate(cars):
        devs = [("TB-P", f"{c}14", "Terminal board +", "TERMINAL BOARDS"), ("TB-N", f"{c}14", "Terminal board -", "TERMINAL BOARDS")]
        wires = []
        if c == "A":
            devs.append(("BT-G01", "A12", "Battery", "BATTERIES"))
            wires += [("WB1", "BT-G01", "+", "A12", "TB-P", "0A", "A14"), ("WB2", "BT-G01", "-", "A12", "TB-N", "0A", "A14")]
        else:
            p = cars[ci - 1]
            wires += [(f"WX{c}1", "TB-P", "0Z", f"{p}14", "TB-P", "0A", f"{c}14"), (f"WX{c}2", "TB-N", "0Z", f"{p}14", "TB-N", "0A", f"{c}14")]
        for i in range(n_per_car):
            f, e = f"F{i:04d}", f"E{i:04d}"
            devs += [(f, f"{c}14", "Breaker", "CIRCUIT BREAKERS"), (e, f"{c}20", "Lamp", "LAMPS")]
            wires += [(f"{c}W{i}a", "TB-P", "0B", f"{c}14", f, "1", f"{c}14"), (f"{c}W{i}b", f, "2", f"{c}14", e, "+", f"{c}20"),
                      (f"{c}W{i}c", e, "-", f"{c}20", "TB-N", "0B", f"{c}14"), (f"{c}W{i}d", e, "S1", f"{c}20", f, "13", f"{c}14"),
                      (f"{c}W{i}e", e, "S2", f"{c}20", f, "14", f"{c}14")]
        drows = [(n, z, "", d, "1", "S", "S", f"REF-{t[:4]}", t) for n, z, d, t in devs]
        wrows = [(n, "SINGLE CORE 600V 1.5 M", "6000", "", "04" if n[-1] in "de" else "03", "", "", "", "", da, pa, za, za, "",
                  db, pb, zb, zb, "") for n, da, pa, za, db, pb, zb in wires]          # d, e: sensor wires (data)
        for kind, head, rows in (("devices", DEVICE_COLUMNS, drows), ("wires", WIRE_COLUMNS, wrows)):
            name = f"SYN_{c}_{kind}.xlsx"
            raw = _book(head, rows)
            files.append({"name": name, "hash": store.put(raw, read(raw, name)), "kind": kind, "car": c})
    return {"vehicle": {"layout": {"cars": [{"name": f"Car {c}", "letter": c, "bogies": [2, 2]} for c in cars]}},
            "schematics": {"revisions": [{"id": "R1", "label": "S", "date": "", "files": files}],
                           "sources": [{"id": "S1", "name": "Battery", "car": "A", "device": "BT-G01", "pin_pos": "+",
                                        "pin_neg": "-", "U_min_V": 77, "U_nom_V": 110, "U_max_V": 137.5, "R_int_mohm": 20}],
                           "loads": [{"id": f"L{c}{i}", "name": "Lamp", "car": c, "device": f"E{i:04d}", "pin_pos": "+",
                                      "pin_neg": "-", "P_W": 10, "type": "P", "U_min_V": 77}
                                     for c in cars for i in range(0, n_per_car, 10)],
                           "scenarios": [{"id": "nom", "name": "Nominal", "level": "nom", "load_factor": 1.0}]}}


def test_scale_of_a_real_vehicle(tmp_path):
    """REQ-SCH-064: about 8000 devices and 20000 wires: network build, walk from the sources, one DC solution and the
    pages' data in a few seconds, with bounded memory (measured in a process of its own)."""
    import json
    import subprocess
    import sys
    from pathlib import Path
    code = f"""
import json, os, sys, time
os.environ["SIMTOOL_USER_DIR"] = {str(tmp_path)!r}
sys.path[:0] = [{str(Path(__file__).parent)!r}, {str(Path(__file__).resolve().parents[1] / "src")!r}]
import test_schematics as T
from simtool import schematics as sch
from simtool.app import api
from simtool.schematics import roles, store
project = T._synthetic_vehicle(800)
t0 = time.perf_counter()
ds, st, lib = sch.current(project), sch.settings(project), store.library()
a = roles.analysis(ds, st, lib)
r = sch.solve(ds, st, lib, sch.scenario(project, "nom"))
t1 = time.perf_counter()
for fn in (api.sch_info, api.sch_network, api.sch_model_info, api.sch_view):
    fn(project)
t2 = time.perf_counter()
peak = 0
try:                               # high-water mark of this process (Linux); ru_maxrss would include the parent's
    for line in open("/proc/self/status"):
        if line.startswith("VmHWM:"):
            peak = int(line.split()[1]) * 1024
except OSError:
    pass
print(json.dumps({{"devices": len(ds["devices"]), "wires": len(ds["wires"]), "reached": a["reached"], "all": a["devices"],
                  "fed": all(x["fed"] for x in r["loads"]), "t_calc": t1 - t0, "t_pages": t2 - t1, "peak": peak}}))
"""
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=600)
    assert out.returncode == 0, out.stderr[-2000:]
    m = json.loads(out.stdout.strip().splitlines()[-1])
    assert m["devices"] > 8000 and m["wires"] > 20000 and m["reached"] == m["all"] and m["fed"]
    assert m["t_calc"] < 15 and m["t_pages"] < 15, m
    assert m["peak"] < 1.5e9, m


def test_network_model_file_validation_merge_and_coverage(tmp_path, monkeypatch):
    """REQ-SCH-054…061: format with header and entries, statuses, validation against the lists, merge preview, coverage
    and confirmation; the older bare list is still read."""
    import pytest
    from simtool.schematics import netmodel as nm
    from simtool.schematics import store
    monkeypatch.setenv("SIMTOOL_USER_DIR", str(tmp_path))
    old = nm.parse("- {match: {type: FUSES}, links: [{a: '1', b: '2', kind: fuse}]}", generated=False)
    assert old["format"] == 1 and old["entries"][0]["status"] == "confirmed"
    text = """format: 1
header: {name: M, generated_on: 2026-11-24, lists_revision: B0}
custom: kept
entries:
  - match: {reference: REF-CIRC}
    links: [{a: "1", b: "2", kind: fuse}]
    note: read on page 3
  - match: {reference: REF-CIRC}
    role: load
  - match: {type: LAMPS}
    bridge_all: true
  - match: {reference: NOT-THERE}
    role: pass
  - match: {device: BT-F01, car: A}
    role: pass
    links: [{a: "1", b: "9"}, {a: "3", b: "4", kind: diode}]
"""
    m = nm.parse(text)
    assert m["header"]["generated_on"] == "2026-11-24" and m["extra"] == {"custom": "kept"}
    assert all(e["status"] == "check" for e in m["entries"])                 # generated file: to be confirmed
    assert "custom: kept" in nm.dump(m)
    ds = {"devices": {("A", "BT-F01"): {"reference": "REF-CIRC", "type": "CIRCUIT BREAKERS"}},
          "wires": [{"a": ("A", "BT-F01", "1"), "b": ("A", "X", "1")}, {"a": ("A", "BT-F01", "2"), "b": ("A", "X", "2")}]}
    v = nm.validate(m, ds)
    errs = " | ".join(v["errors"])
    assert "same match as entry 1" in errs and "bridge_all is only for one device" in errs
    assert "needs links, a rule or bridge_all" in errs and "pin(s) 9 appear in no wire" in errs
    assert any("diodes are not modelled" in w for w in v["warnings"])
    assert any("NOT-THERE" in w and "no device" in w for w in v["warnings"])
    with pytest.raises(ValueError, match="line"):
        nm.parse("entries: [\n  - {match: {type: X}\n")
    mine = [{"match": {"reference": "A"}, "role": "load", "status": "confirmed"},
            {"match": {"reference": "B"}, "role": "load", "status": "confirmed"}]
    new = [{"match": {"reference": "A"}, "role": "load", "status": "check"},
           {"match": {"reference": "C"}, "role": "blackbox", "status": "check"}]
    mg = nm.merge(mine, new)
    assert mg["counts"] == {"unchanged": 1, "new": 1, "kept": 1}
    assert next(e for e in mg["entries"] if e["match"]["reference"] == "A")["status"] == "confirmed"   # not downgraded
    assert nm.merge(mine, new, replace=True)["counts"]["removed"] == 1
    import yaml
    from pathlib import Path
    from simtool import schematics as sch
    from simtool.core import project as pj
    ex = Path(__file__).resolve().parents[1] / "src" / "simtool" / "examples" / "example_project.yaml"
    p = pj.migrate(yaml.safe_load(ex.read_text(encoding="utf-8")))[0]
    dsx, st = sch.current(p), sch.settings(p)
    cov = nm.coverage(dsx, st, store.library())
    assert cov["devices"] > 0 and 0 < cov["share"] <= 1 and cov["undefined"] == []
    cov0 = nm.coverage(dsx, st, [])
    assert cov0["covered"] == 0 and cov0["references_covered"] == 0
    store.teach({"match": {"reference": "REF-X"}, "role": "blackbox", "learnt": True})
    assert next(e for e in store.library() if e["match"].get("reference") == "REF-X")["status"] == "confirmed"
    assert store.model_file().is_file()


def test_wiring_model_import_makes_a_revision(tmp_path, monkeypatch):
    """REQ-SCH-069: one wiring model file (cars, devices, wires, internal connections) → a revision of the lists and
    the entries merged into the network model; the same network as from the Excel lists."""
    import copy
    import pytest
    import yaml
    from pathlib import Path
    from simtool import schematics as sch
    from simtool.app import api as _api
    from simtool.core import project as pj
    from simtool.schematics import example, roles, store
    monkeypatch.setenv("SIMTOOL_USER_DIR", str(tmp_path))
    ex = Path(__file__).resolve().parents[1] / "src" / "simtool" / "examples" / "example_project.yaml"
    p = pj.migrate(yaml.safe_load(ex.read_text(encoding="utf-8")))[0]
    ref = sch.current(p)
    q = copy.deepcopy(p)
    q["schematics"]["revisions"] = []
    text = example.wiring_model_text()
    pv = _api.sch_wiring_preview(q, text)
    assert pv["cars"] == ["A", "B"] and pv["devices"] == sum(len(v) for v in example.DEVICES.values())
    assert not pv["validation"]["errors"]
    r = _api.sch_wiring_import(q, text, "B0")
    q["schematics"] = r["schematics"]
    ds = sch.current(q)
    assert set(ds["devices"]) == set(ref["devices"]) and len(ds["wires"]) == len(ref["wires"])
    a0, a1 = roles.analysis(ref, sch.settings(p), store.library()), roles.analysis(ds, sch.settings(q), store.library())
    assert a1["reached"] == a0["reached"] and r["model"]["name"] == "Example wiring model"
    bad = text.replace("PIN DEST: '1'", "PIN DEST: ''", 1)
    assert any("no PIN DEST" in x for x in _api.sch_wiring_preview(q, bad)["problems"])
    q["vehicle"]["layout"]["cars"] = q["vehicle"]["layout"]["cars"][:1]
    with pytest.raises(_api.UserError, match="not cars of the vehicle layout"):
        _api.sch_wiring_import(q, text)
