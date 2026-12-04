"""Removed architecture components (REQ-VEH-051): the library no longer offers them and old projects still open."""
import copy
from pathlib import Path

import pytest
import yaml

from simtool.core.library import arch_type, library
from simtool.core.project import REMOVED_COMPONENTS, normalize

DATA = Path(__file__).parent / "data"


def _node(i, t, **p):
    return {"id": i, "type": t, "name": i.upper(), "params": p}


def _link(i, a, pa, b, pb, **kw):
    return {"id": i, "from": {"node": a, "port": pa}, "to": {"node": b, "port": pb}, **kw}


def _project(nodes, links):
    return normalize({"architecture": {"nodes": nodes, "links": links}})


def _ends(p):
    return {((l["from"]["node"], l["from"]["port"]), (l["to"]["node"], l["to"]["port"]))
            for l in p["architecture"]["links"]}


def test_library_does_not_offer_removed_components():
    types = {c["type"] for c in library()["architecture"]}
    assert not types & set(REMOVED_COMPONENTS)
    assert all(arch_type(t) is None for t in REMOVED_COMPONENTS)
    assert {"pantograph", "line_filter", "dc_link", "esc", "traction_battery", "lv_distribution"} <= types


def test_series_component_is_replaced_by_a_direct_connection_and_noted():
    p = _project([_node("pt", "pantograph"), _node("k", "main_contactor"), _node("lf", "line_filter")],
                 [_link("a", "pt", "out", "k", "in"), _link("b", "k", "out", "lf", "in")])
    assert {n["id"] for n in p["architecture"]["nodes"]} == {"pt", "lf"}
    assert _ends(p) == {(("pt", "out"), ("lf", "in"))}
    assert any("K" in n and "Main contactor" in n for n in p["_migration_notes"])


def test_the_cable_of_the_replaced_connection_is_kept():
    cable = {"name": "W1", "type": "X", "length_m": 5}
    p = _project([_node("pt", "pantograph"), _node("h", "main_breaker"), _node("lf", "line_filter")],
                 [_link("a", "pt", "out", "h", "in", cable=cable), _link("b", "h", "out", "lf", "in")])
    [l] = p["architecture"]["links"]
    assert l["cable"] == cable and l["from"]["node"] == "pt" and l["to"]["node"] == "lf"


def test_two_cables_keep_the_input_one_and_report_it():
    c1, c2 = {"name": "W1"}, {"name": "W2"}
    p = _project([_node("pt", "pantograph"), _node("f", "fuse"), _node("lf", "line_filter")],
                 [_link("a", "pt", "out", "f", "in", cable=c1), _link("b", "f", "out", "lf", "in", cable=c2)])
    assert p["architecture"]["links"][0]["cable"] == c1
    assert any("W1" in n and "both" in n for n in p["_migration_notes"])


def test_one_sided_components_go_with_their_connections():
    p = _project([_node("pt", "pantograph"), _node("lf", "line_filter"), _node("mc", "main_contactor"),
                  _node("pc", "precharge_contactor"), _node("pr", "precharge_resistor"),
                  _node("cu", "control_unit"), _node("es", "energy_storage"), _node("dc", "dc_link")],
                 [_link("a", "pt", "out", "lf", "in"), _link("b", "lf", "out", "mc", "in"),
                  _link("c", "mc", "out", "dc", "a"), _link("d", "lf", "out", "pc", "in"),
                  _link("e", "pc", "out", "pr", "in"), _link("f", "pr", "out", "dc", "a"),
                  _link("g", "dc", "c", "es", "dc")])
    assert {n["id"] for n in p["architecture"]["nodes"]} == {"pt", "lf", "dc"}
    ends = _ends(p)
    assert (("pt", "out"), ("lf", "in")) in ends and (("lf", "out"), ("dc", "a")) in ends
    assert all(e[0][0] in ("pt", "lf", "dc") and e[1][0] in ("pt", "lf", "dc") for e in ends)


@pytest.mark.parametrize("name", ["project_v0_3.yaml", "project_format3.yaml", "project_format4.yaml",
                                  "project_format6.yaml", "project_v0_2.yaml"])
def test_old_projects_with_a_breaker_still_open_connected(name):
    old = yaml.safe_load((DATA / name).read_text(encoding="utf-8"))
    had = [n for n in (old.get("architecture") or {}).get("nodes") or [] if n.get("type") == "main_breaker"]
    assert had
    p = normalize(copy.deepcopy(old))
    ids = {n["id"] for n in p["architecture"]["nodes"]}
    assert not {n["id"] for n in had} & ids
    assert not {n["type"] for n in p["architecture"]["nodes"]} & set(REMOVED_COMPONENTS)
    for l in p["architecture"]["links"]:
        assert l["from"]["node"] in ids and l["to"]["node"] in ids
    assert any("Removed component" in n for n in p["_migration_notes"])
    old_nodes = {n["id"] for n in p["architecture"]["nodes"]}
    pt = next(n["id"] for n in p["architecture"]["nodes"] if n["type"] == "pantograph")
    assert any(l["from"]["node"] == pt for l in p["architecture"]["links"]) or len(old_nodes) < 2


def test_projects_without_removed_components_are_untouched():
    p = _project([_node("pt", "pantograph"), _node("lf", "line_filter")], [_link("a", "pt", "out", "lf", "in")])
    assert not any("Removed component" in n for n in p.get("_migration_notes", [])) and len(p["architecture"]["links"]) == 1
