"""Changes between two revisions of the schematic (REQ-SCH-019) and what happens to the corrections (REQ-SCH-039).

Wires are compared by car + NAME (ends, length, cross-section, cable type, SIGNAL), devices by car + tag. A correction
is kept while the new lists still have no value for its field, or the same value as when it was made; when the new
lists bring another value, the lists win and the correction is discarded (listed in the changes).
"""
from __future__ import annotations

from .lists import cable_section
from .model import raw_value

MAX_ITEMS = 2000


def _ends(w) -> str:
    return f"{w['a'][0]}:{w['a'][1]}:{w['a'][2]} → {w['b'][0]}:{w['b'][1]}:{w['b'][2]}"


def _fmt(v) -> str:
    if v is None or v == "":
        return "—"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def diff(old: dict | None, new: dict, cars: list[str] | None = None) -> dict:
    """Changes from ``old`` to ``new`` (datasets). ``cars``: only these cars are compared (the others were not
    re-imported and are the same)."""
    if old is None:
        return {"counts": {}, "items": [], "first": True}
    sel = (lambda c: c in cars) if cars else (lambda c: True)
    ow = {(w["car"], w["name"]): w for w in old["wires"] if sel(w["car"])}
    nw = {(w["car"], w["name"]): w for w in new["wires"] if sel(w["car"])}
    items = []
    for k in sorted(nw.keys() - ow.keys()):
        items.append({"what": "wire added", "car": k[0], "ref": k[1], "detail": _ends(nw[k])})
    for k in sorted(ow.keys() - nw.keys()):
        items.append({"what": "wire removed", "car": k[0], "ref": k[1], "detail": _ends(ow[k])})
    for k in sorted(ow.keys() & nw.keys()):
        a, b = ow[k], nw[k]
        ch = []
        if (a["a"], a["b"]) != (b["a"], b["b"]):
            ch.append(f"ends {_ends(a)} ⇒ {_ends(b)}")
        if a["length_mm"] != b["length_mm"]:
            ch.append(f"length {_fmt(a['length_mm'])} ⇒ {_fmt(b['length_mm'])} mm")
        if cable_section(a["cable_type"])[0] != cable_section(b["cable_type"])[0] or a["cable_type"] != b["cable_type"]:
            ch.append(f"cable type «{a['cable_type']}» ⇒ «{b['cable_type']}»")
        if a["signal"] != b["signal"]:
            ch.append(f"SIGNAL {a['signal']} ⇒ {b['signal']}")
        if ch:
            items.append({"what": "wire changed", "car": k[0], "ref": k[1], "detail": "; ".join(ch)})
    od = {k for k in old["devices"] if sel(k[0])}
    nd = {k for k in new["devices"] if sel(k[0])}
    for k in sorted(nd - od):
        items.append({"what": "device added", "car": k[0], "ref": k[1], "detail": new["devices"][k].get("description", "")})
    for k in sorted(od - nd):
        items.append({"what": "device removed", "car": k[0], "ref": k[1], "detail": old["devices"][k].get("description", "")})
    counts = {}
    for i in items:
        counts[i["what"]] = counts.get(i["what"], 0) + 1
    return {"counts": counts, "items": items[:MAX_ITEMS], "truncated": len(items) > MAX_ITEMS}


def prune_corrections(corrections: list[dict], new: dict, cars: list[str] | None = None) -> tuple[list, list]:
    """(kept, discarded) corrections against the new lists."""
    kept, gone = [], []
    for c in corrections or []:
        if cars and c.get("car") not in cars:
            kept.append(c)
            continue
        v = raw_value(new, c.get("item"), c.get("car"), c.get("name"), c.get("field"))
        exists = (c.get("item") == "wire" and any(w["car"] == c.get("car") and w["name"] == c.get("name")
                                                  for w in new["wires"])) or \
                 (c.get("item") == "device" and (c.get("car"), c.get("name")) in new["devices"])
        orig = c.get("original")
        same = v in (None, "") or (orig not in (None, "") and _fmt(v) == _fmt(_num(orig)))
        if exists and same:
            kept.append(c)
        else:
            reason = "the item is no longer in the lists" if not exists else \
                f"the new lists bring a value ({_fmt(v)})"
            gone.append({**c, "reason": reason})
    return kept, gone


def _num(v):
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return v
