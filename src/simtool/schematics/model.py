"""Schematics: wiring network of the vehicle from its dataset (REQ-SCH-001…044).

Project section ``schematics`` (only metadata and data typed by the user; the imported lists stay in the user folder,
see :mod:`store`)::

    revisions:  [{id, label, date, files: [{name, hash, kind, car}], changes, discarded}]   # last = current
    rho_ohm_mm2_per_m: 0.0175       # copper at 20 °C (REQ-SCH-009); no temperature correction
    U_nom_V: 110                    # nominal voltage of the low-voltage network (P / Z / I loads)
    zones: {"14": "Roof"}           # zone code without the car letter → location name (REQ-SCH-025)
    signals: {"03": {name: Low voltage, calc: true}}                  # SIGNAL classes (REQ-SCH-026)
    sources: [{id, name, car, device, pin_pos, pin_neg, U_min_V, U_nom_V, U_max_V, R_int_mohm}]
    loads:   [{id, name, car, device, pin_pos, pin_neg, P_W, type: P|Z|I, U_min_V}]
    scenarios: [{id, name, level: min|nom|max, load_factor}]           # all contacts closed (REQ-SCH-041)
    corrections: [{item: wire|device, car, name, field, value, original, date, note}]     # REQ-SCH-039
    cable_types: {"<CABLE TYPE text>": {section_mm2, shielded, material}}   # copy of the entries used (SCH-040)
    acknowledged: [{kind, car, ref, sig, note, revision, date}]        # accepted warnings (REQ-SCH-034)

Network (REQ-SCH-009, 013): every ``car|device|pin`` is a node; a wire of a calculated SIGNAL class is a branch
R = ρ·L/S; the component library adds the internal connections of the devices (bridges, contacts — all closed —,
fuses, resistances); sources are Norton equivalents (U, R_int) and loads draw constant power, impedance or current
at the nominal voltage. DC nodal analysis, sparse; constant-power loads by fixed-point iteration.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import heapq
import math
import re
from collections import Counter, defaultdict

import numpy as np

from .lists import cable_section, car_of_zone
from .readers import build  # noqa: F401  (the dataset comes from a reader, REQ-SCH-036)

R_MIN = 1e-5          # Ω of the ideal elements (bridges, closed contacts, length-0 wires, fuses)
DEFAULT_SIGNALS = {"00": {"name": "High voltage", "calc": False}, "01": {"name": "Medium-voltage power", "calc": False},
                   "02": {"name": "Earth / PE", "calc": False}, "03": {"name": "Low voltage", "calc": True},
                   "04": {"name": "Data and sensors", "calc": False}, "BL": {"name": "Shield", "calc": False}}
#: fields the user can correct (REQ-SCH-039)
CORRECTABLE = {"wire": ("length_mm", "cable_type", "section_mm2"), "device": ("type",)}
#: where each kind of warning is fixed (REQ-SCH-034): (where, page, label)
FIX = {
    "no source": ("simtool", "sch.loads", "Sources and loads"),
    "source": ("simtool", "sch.loads", "Sources and loads"),
    "load": ("simtool", "sch.loads", "Sources and loads"),
    "no library entry": ("simtool", "sch.settings", "Component library"),
    "zone": ("simtool", "veh.layout", "Car letters (Vehicle → Layout)"),
    "car not imported": ("simtool", "sch.import", "Import"),
    "length": ("both", "sch.data", "Corrections"),
    "cross-section": ("both", "sch.data", "Cable types"),
    "island": ("both", "sch.view", "Network view"),
    "length 0": ("schematic", None, None),
    "unknown device": ("schematic", None, None),
    "duplicated wire name": ("schematic", None, None),
    "inter-car difference": ("schematic", None, None),
    "floating node": ("schematic", None, None),
    "cable cores": ("schematic", None, None),
}
PIN_NEG = re.compile(r"^(-|−|0V?|GND|PE|M|N|NEG|RET.*|L-|DC-|-\d*)$", re.I)
PIN_POS = re.compile(r"^(\+|L\+|DC\+|P|POS|\+\d*|1)$", re.I)


def defaults() -> dict:
    return {"revisions": [], "rho_ohm_mm2_per_m": 0.0175, "U_nom_V": 110.0, "zones": {}, "signals": {},
            "sources": [], "loads": [], "corrections": [], "cable_types": {}, "acknowledged": [],
            "scenarios": [{"id": "nom", "name": "Nominal", "level": "nom", "load_factor": 1.0}]}


def settings(project: dict) -> dict:
    s = {**defaults(), **(project.get("schematics") or {})}
    s["signals"] = {**DEFAULT_SIGNALS, **(s.get("signals") or {})}
    return s


def _f(v, default=0.0) -> float:
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return default


def node_id(car: str, tag: str, pin: str) -> str:
    return f"{car}|{tag}|{pin}"


def apparatus(devices: dict, car: str, tag: str) -> str:
    """Top apparatus of a tag (``XX-A01-X3`` → ``XX-A01`` when listed)."""
    d = devices.get((car, tag))
    if d is None:                                   # not listed: nearest listed ancestor, else the tag itself
        parts = tag.split("-")
        for k in range(len(parts) - 1, 0, -1):
            d = devices.get((car, "-".join(parts[:k])))
            if d:
                break
        if d is None:
            return tag
    seen = set()
    while d and d.get("parent") and d["tag"] not in seen:
        seen.add(d["tag"])
        d = devices.get((car, d["parent"]))
    return d["tag"] if d else tag


# ======================================================================== component library (REQ-SCH-010, 033)
def class_key(t) -> str:
    """Device class for matching: case, spaces and a trailing plural «S» ignored (REQ-SCH-033)."""
    t = re.sub(r"\s+", " ", str(t or "").strip().upper())
    return t[:-1] if len(t) > 3 and t.endswith("S") else t


def library_entry(lib: list[dict], dev: dict) -> dict | None:
    ref = str(dev.get("reference") or "").strip().upper()
    typ = class_key(dev.get("type"))
    for e in lib:
        m = e.get("match") or {}
        if m.get("reference") and ref and str(m["reference"]).strip().upper() == ref:
            return e
    for e in lib:
        m = e.get("match") or {}
        if m.get("type") and typ and class_key(m["type"]) == typ:
            return e
    return None


_TERM = re.compile(r"^\s*(\d+)\s*([A-Za-z]{0,2})\s*$")


def terminal_links(pins: set[str], single: bool = False) -> list[dict]:
    """Pins of the same terminal joined, never the whole strip (REQ-SCH-046/048): pins with the same number and a
    letter suffix (``1A``, ``1B``) are one terminal; a plain number (``1``, ``2``…) is a terminal of its own. In a
    single-terminal device (``single``, class TERMINAL) its two sides are joined."""
    groups: dict[str, list[str]] = defaultdict(list)
    for p in sorted(pins):
        m = _TERM.match(str(p))
        groups[m.group(1) if m else f"={p}"].append(p)
    out = [{"a": g[0], "b": q, "kind": "bridge"} for g in groups.values() if len(g) > 1 for q in g[1:]]
    if single and not out and len(pins) == 2:
        a, b = sorted(pins)
        out = [{"a": a, "b": b, "kind": "bridge"}]
    return out


def _explicit(e: dict) -> bool:
    """An entry chosen for one device or one part number, not for a whole class."""
    m = e.get("match") or {}
    return bool(m.get("reference") or m.get("device"))


def internal_links(lib: list[dict], dev: dict, pins: set[str]) -> list[dict]:
    """Internal connections of a device from its role and pin-pair rules (REQ-SCH-047/048, roles.py): explicit
    links of the library, terminals, poles, contacts; nothing through loads, sources, black boxes and ignored ones."""
    from .roles import internal
    return internal(lib, dev, pins)


# ======================================================================== corrections and cable types (SCH-039, 040)
def cable_lookup(st: dict, user_lib: list[dict] | None) -> dict:
    """CABLE TYPE text → entry: the project copy, overridden by the shared library of the user folder."""
    out = {k: dict(v, name=k) for k, v in (st.get("cable_types") or {}).items()}
    for t in user_lib or []:
        if t.get("name"):
            out[str(t["name"])] = t
    return out


def effective(ds: dict, st: dict, cables: dict | None = None) -> dict:
    """The dataset with the user's corrections and the cable type library applied. Each wire gets ``origin``
    of its cross-section (correction, library, list) and ``corrected`` {field: original}. Precedence of a wire value:
    correction of the wire > cable library > value read from the list (REQ-SCH-039)."""
    cables = cables or {}
    corr = defaultdict(dict)
    for c in st.get("corrections") or []:
        corr[(c.get("item"), str(c.get("car")), str(c.get("name")))][c.get("field")] = c
    wires = []
    for w in ds["wires"]:
        w2 = dict(w)
        c = corr.get(("wire", w["car"], w["name"])) or {}
        w2["corrected"] = {}
        if "cable_type" in c:
            w2["corrected"]["cable_type"] = w["cable_type"]
            w2["cable_type"] = str(c["cable_type"]["value"])
        if "length_mm" in c:
            w2["corrected"]["length_mm"] = w["length_text"]
            w2["length_mm"] = _f(c["length_mm"]["value"], None)
        lib = cables.get(w2["cable_type"]) if w2["cable_type"] else None
        sec_list, sh_list = cable_section(w2["cable_type"])
        if "section_mm2" in c and _f(c["section_mm2"]["value"]) > 0:
            w2["corrected"]["section_mm2"] = w["section"]
            w2["section"], w2["origin"] = _f(c["section_mm2"]["value"]), "correction"
        elif lib and _f(lib.get("section_mm2")) > 0:
            w2["section"], w2["origin"] = _f(lib["section_mm2"]), "library"
        else:
            w2["section"], w2["origin"] = sec_list, "list"
        w2["shielded"] = bool(w.get("shielded") or sh_list or (lib or {}).get("shielded"))
        if lib and lib.get("material") == "Al":
            w2["material"] = "Al"
        wires.append(w2)
    devices = {}
    for k, d in ds["devices"].items():
        c = corr.get(("device", d["car"], d["tag"])) or {}
        if "type" in c:
            devices[k] = {**d, "type": str(c["type"]["value"]), "corrected": {"type": d["type"]}}
        else:
            devices[k] = d
    return {**ds, "wires": wires, "devices": devices}


def correction(item: str, car: str, name: str, field: str, value, original="", note: str = "") -> dict:
    if field not in CORRECTABLE.get(item, ()):
        raise ValueError(f"The field «{field}» of a {item} cannot be corrected")
    if field in ("length_mm", "section_mm2"):
        v = _f(value, None)
        if v is None or not math.isfinite(v) or v < 0 or (field == "section_mm2" and v == 0):
            raise ValueError(f"«{value}» is not a valid {'length (mm)' if field == 'length_mm' else 'cross-section (mm²)'}")
        value = v
    return {"item": item, "car": car, "name": name, "field": field, "value": value,
            "original": "" if original is None else original, "note": note or "",
            "date": _dt.datetime.now().strftime("%Y-%m-%d %H:%M")}


def raw_value(ds: dict, item: str, car: str, name: str, field: str):
    """The value of a field as read from the lists (None when empty)."""
    if item == "wire":
        w = next((w for w in ds["wires"] if w["car"] == car and w["name"] == name), None)
        if w is None:
            return None
        return {"length_mm": w["length_mm"], "cable_type": w["cable_type"] or None,
                "section_mm2": cable_section(w["cable_type"])[0]}[field]
    d = ds["devices"].get((car, name))
    return (d or {}).get(field) or None


# ======================================================================== network
def _calc_wires(ds: dict, st: dict) -> list[dict]:
    sig = st["signals"]
    return [w for w in ds["wires"] if (sig.get(w["signal"]) or {}).get("calc")]


def wire_R(w: dict, rho: float) -> float | None:
    if w["length_mm"] is None or w["section"] is None:
        return None
    if w["length_mm"] == 0:
        return R_MIN
    r = rho * (0.0282 / 0.0175 if w.get("material") == "Al" else 1.0)
    return max(r * w["length_mm"] / 1000 / w["section"], R_MIN)


def network(ds: dict, st: dict, lib: list[dict], scenario: dict | None = None) -> dict:
    """Branches of the calculated network: wires, internal connections (all contacts closed, REQ-SCH-041)."""
    rho = _f(st.get("rho_ohm_mm2_per_m"), 0.0175)
    branches = []
    pins = defaultdict(set)
    for w in _calc_wires(ds, st):
        a, b = node_id(*w["a"]), node_id(*w["b"])
        pins[(w["a"][0], w["a"][1])].add(w["a"][2])
        pins[(w["b"][0], w["b"][1])].add(w["b"][2])
        branches.append({"kind": "wire", "a": a, "b": b, "R": wire_R(w, rho), "name": w["name"], "car": w["car"],
                         "row": w["row"], "file": w["file"], "section": w["section"], "length_mm": w["length_mm"],
                         "signal": w["signal"]})
    for s in list(st.get("sources") or []) + list(st.get("loads") or []):
        pins[(s.get("car"), s.get("device"))] |= {str(s.get("pin_pos")), str(s.get("pin_neg"))}
    for (car, tag), ps in pins.items():
        dev = {**(ds["devices"].get((car, tag)) or {"tag": tag, "type": "", "reference": ""}), "car": car}
        for k in internal_links(lib, dev, ps):
            a, b = str(k.get("a")), str(k.get("b"))
            kind = k.get("kind", "bridge")
            if kind == "diode":                         # not modelled yet: a black box (REQ-SCH-066)
                continue
            R = max(_f(k.get("R_ohm"), 0.0), R_MIN) if kind == "resistor" else R_MIN
            branches.append({"kind": kind, "a": node_id(car, tag, a), "b": node_id(car, tag, b), "R": R,
                             "name": f"{tag} {a}–{b}", "car": car, "key": f"{car}|{tag}|{a}|{b}"})
    from .roles import mating_pairs                     # socket and plug of the same stem, pin to pin (SCH-048)
    for (ca, ta, pa), (cb, tb, pb) in mating_pairs(pins):
        branches.append({"kind": "bridge", "a": node_id(ca, ta, pa), "b": node_id(cb, tb, pb), "R": R_MIN,
                         "name": f"{ta}/{tb} {pa}", "car": ca, "key": f"{ca}|{ta}|{tb}|{pa}"})
    return {"branches": branches, "pins": pins}


def _wire_ends(ds: dict) -> dict:
    """Index (car, tag) → [(wire, its end at the device, the other end)], built once per dataset (REQ-SCH-064)."""
    idx = ds.get("_ends")
    if idx is None or idx[0] is not ds["wires"] or idx[1] != len(ds["wires"]):
        ends = defaultdict(list)
        for w in ds["wires"]:
            for end, other in ((w["a"], w["b"]), (w["b"], w["a"])):
                ends[(end[0], end[1])].append((w, end, other))
        idx = ds["_ends"] = (ds["wires"], len(ds["wires"]), ends)
    return idx[2]


def device_pins(ds: dict, st: dict, car: str, tag: str) -> dict:
    """Pins of a device (and of its connectors and parts) with their wires, and the proposed + and − pins
    (REQ-SCH-043)."""
    sig = st["signals"]
    pins = defaultdict(list)
    for w, end, other in _wire_ends(ds).get((car, tag), ()):
        if True:
            if True:
                g = sig.get(w["signal"]) or {}
                pins[str(end[2])].append({"wire": w["name"], "signal": w["signal"], "group": g.get("name", ""),
                                          "calc": bool(g.get("calc")), "to": f"{other[1]}:{other[2]}",
                                          "to_car": other[0]})
    out = [{"pin": p, "wires": ws} for p, ws in sorted(pins.items(), key=lambda x: _pin_sort(x[0]))]

    def earthy(ws):
        return any(x["signal"] == "02" or re.search(r"earth|\bpe\b|return|ground", x["group"], re.I) for x in ws)
    neg = next((p["pin"] for p in out if earthy(p["wires"])), None) or \
        next((p["pin"] for p in out if PIN_NEG.match(p["pin"])), None)
    pos = next((p["pin"] for p in out if p["pin"] != neg and PIN_POS.match(p["pin"]) and
                any(x["calc"] for x in p["wires"])), None) or \
        next((p["pin"] for p in out if p["pin"] != neg and any(x["calc"] for x in p["wires"])), None)
    d = ds["devices"].get((car, tag)) or {}
    return {"car": car, "device": tag, "listed": bool(d), "description": d.get("description", ""),
            "type": d.get("type", ""), "pins": out, "proposed": {"pin_pos": pos, "pin_neg": neg}}


def _pin_sort(p):
    m = re.match(r"(\D*)(\d+)(.*)", p)
    return (0 if p in ("+", "-") else 1, m.group(1), int(m.group(2)), m.group(3)) if m else (0, p, 0, "")


def connected_pins(net: dict, st: dict) -> set:
    """Nodes that continue beyond their wire: ends of internal connections of the library and pins of sources and
    loads. A pin with a single wire that is not one of these is an open end."""
    out = {b[k] for b in net["branches"] if b["kind"] != "wire" for k in ("a", "b")}
    for s in list(st.get("sources") or []) + list(st.get("loads") or []):
        out |= {node_id(s.get("car"), s.get("device"), s.get("pin_pos")), node_id(s.get("car"), s.get("device"), s.get("pin_neg"))}
    return out


def _sig(*parts) -> str:
    return hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()[:10]


def validate(ds: dict, st: dict, lib: list[dict], letters: list[str] | None = None) -> list[dict]:
    """Problems before calculating (REQ-SCH-012, 032, 034). Every item has: level (error stops the calculation),
    kind, ref, car, detail, calc (part of the calculated network), fix {where, page, label}, sig (signature of the
    data of the item: an acknowledged item reappears when it changes)."""
    out = [dict(r, calc=True) for r in ds["report"]]
    calc_ids = {id(w) for w in _calc_wires(ds, st)}
    names = defaultdict(list)
    for w in ds["wires"]:
        names[(w["car"], w["name"])].append(w)
    for (car, nm), ws in names.items():
        if nm and len(ws) > 1:
            out.append({"level": "warning", "kind": "duplicated wire name", "ref": nm, "car": car,
                        "calc": any(id(w) in calc_ids for w in ws), "detail": f"{len(ws)} wires named {nm} in car {car}"})
    deg = Counter()
    for w in ds["wires"]:
        deg[node_id(*w["a"])] += 1
        deg[node_id(*w["b"])] += 1
    imported = set(ds["cars"])
    net = network(ds, st, lib)
    through = connected_pins(net, st)
    for w in ds["wires"]:
        calc = id(w) in calc_ids
        lv = "warning" if calc else "info"
        base = {"car": w["car"], "row": w["row"], "file": w["file"], "calc": calc}
        if w["length_mm"] is None:
            out.append({**base, "level": lv, "kind": "length", "ref": w["name"], "detail": "empty length" if not
                        w["length_text"] else f"length «{w['length_text']}» is not a number"})
        elif w["length_mm"] == 0:
            own = w["a"][1].startswith(w["b"][1] + "-") or w["b"][1].startswith(w["a"][1] + "-")
            out.append({**base, "level": "info" if own else lv, "kind": "length 0", "ref": w["name"],
                        "detail": "cable that comes with the device (zero resistance)" if own else
                        "length 0 between unrelated devices"})
        if w["section"] is None:
            out.append({**base, "level": lv, "kind": "cross-section", "ref": w["name"],
                        "detail": f"no cross-section in «{w['cable_type'] or '—'}»", "cable_type": w["cable_type"]})
        for end in (w["a"], w["b"]):
            car, tag, _ = end
            if car not in imported:
                out.append({**base, "level": "info", "kind": "car not imported", "ref": f"{tag}:{end[2]}",
                            "detail": f"wire {w['name']} goes to car {car}, whose lists are not imported (open end)"})
                continue
            if car in ds["cars_with_devices"] and (car, tag) not in ds["devices"] and \
                    not any((car, tag[:i]) in ds["devices"] for i in range(len(tag)) if tag[i:i + 1] == "-"):
                out.append({**base, "level": lv, "kind": "unknown device", "ref": tag, "car": car,
                            "detail": f"wire {w['name']} ends on {tag}, not in the device list"})
            if deg[node_id(*end)] == 1 and calc and node_id(*end) not in through:
                out.append({**base, "level": "info", "kind": "floating node", "ref": node_id(*end), "car": car,
                            "detail": f"{tag}:{end[2]} has only wire {w['name']} and no internal connection"})
    by_cable = defaultdict(list)
    for w in ds["wires"]:
        if w["id_cable"]:
            by_cable[(w["car"], w["id_cable"])].append(w)
    for (car, cid), ws in by_cable.items():
        ends = {(apparatus(ds["devices"], *w["a"][:2]), apparatus(ds["devices"], *w["b"][:2])) for w in ws
                if w["signal"] != "BL"}
        if len(ends) > 1:
            out.append({"level": "info", "kind": "cable cores", "ref": cid, "car": car,
                        "calc": any(id(w) in calc_ids for w in ws),
                        "detail": f"cores of cable {cid} go to different devices"})
    for (car, tag), ps in net["pins"].items():
        dev = ds["devices"].get((car, tag))
        if dev and library_entry(lib, dev) is None:
            out.append({"level": "warning", "kind": "no library entry", "ref": tag, "car": car, "row": dev["row"],
                        "file": dev["file"], "calc": True, "class": dev["type"],
                        "detail": f"{tag} (class «{dev['type'] or 'none'}») has no entry in the component library"})
    for z in ds["zones_bad"]:
        out.append({"level": "warning", "kind": "zone", "ref": z, "calc": True,
                    "detail": f"zone {z}: its letter is not a car of the vehicle layout"})
    # sources and loads: device and pins must exist in the wire list (REQ-SCH-032)
    wired = defaultdict(set)
    for w in ds["wires"]:
        wired[(w["a"][0], w["a"][1])].add(str(w["a"][2]))
        wired[(w["b"][0], w["b"][1])].add(str(w["b"][2]))
    for kind, items in (("source", st.get("sources") or []), ("load", st.get("loads") or [])):
        for s in items:
            nm = s.get("name") or s.get("device") or s.get("id")
            key = (str(s.get("car")), str(s.get("device") or ""))
            base = {"level": "error", "kind": kind, "ref": nm, "car": key[0], "calc": True}
            if not key[1]:
                out.append({**base, "detail": f"{kind} {nm}: no device chosen"})
                continue
            if key not in wired:
                out.append({**base, "detail": f"{kind} {nm}: device {key[1]} has no wire in car {key[0]}"})
                continue
            pp, pn = str(s.get("pin_pos") or ""), str(s.get("pin_neg") or "")
            for lab, p in (("+", pp), ("−", pn)):
                if not p:
                    out.append({**base, "detail": f"{kind} {nm}: no {lab} pin"})
                elif p not in wired[key]:
                    out.append({**base, "detail": f"{kind} {nm}: pin «{p}» ({lab}) is not a pin of {key[1]} in the "
                                                  f"wire list (pins: {', '.join(sorted(wired[key], key=_pin_sort))})"})
            if pp and pp == pn:
                out.append({**base, "detail": f"{kind} {nm}: the same pin «{pp}» for + and −"})
    if not st.get("sources"):
        out.append({"level": "error", "kind": "no source", "ref": "", "calc": True,
                    "detail": "no source defined: add the battery or LVPS outputs on Sources and loads"})
    else:
        src_nodes = {node_id(s.get("car"), s.get("device"), s.get(k)) for s in st["sources"]
                     for k in ("pin_pos", "pin_neg")}
        dev_links = [{"a": node_id(l.get("car"), l.get("device"), l.get("pin_pos")), "R": 1.0,
                      "b": node_id(l.get("car"), l.get("device"), l.get("pin_neg"))} for l in st.get("loads") or []]
        for comp in island_components(net["branches"] + dev_links, src_nodes):
            first = sorted(comp)[0]
            devs = sorted({n.split("|")[1] for n in comp})
            out.append({"level": "warning", "kind": "island", "ref": first, "car": first.split("|")[0], "calc": True,
                        "nodes": sorted(comp)[:200],
                        "detail": f"{len(comp)} nodes not connected to any source: {', '.join(devs[:6])}"
                                  f"{'…' if len(devs) > 6 else ''}"})
    for v in out:
        v.setdefault("car", "")
        where, page, label = FIX.get(v["kind"], ("schematic", None, None))
        v["fix"] = {"where": where, "page": page, "label": label}
        v["sig"] = _sig(v["kind"], v.get("car"), v.get("ref"), v["detail"])
    order = {"error": 0, "warning": 1, "info": 2}
    out.sort(key=lambda v: order.get(v["level"], 3))
    return out


def island_components(branches, src_nodes) -> list[set]:
    return [c for c in _components(branches) if not c & src_nodes and len(c) > 2]


def _components(branches) -> list[set]:
    adj = defaultdict(set)
    for b in branches:
        if b["R"] is not None:
            adj[b["a"]].add(b["b"])
            adj[b["b"]].add(b["a"])
    seen, out = set(), []
    for n in adj:
        if n in seen:
            continue
        comp, stack = set(), [n]
        seen.add(n)
        while stack:
            x = stack.pop()
            comp.add(x)
            for y in adj[x]:
                if y not in seen:
                    seen.add(y)
                    stack.append(y)
        out.append(comp)
    return out


def solve(ds: dict, st: dict, lib: list[dict], scenario: dict) -> dict:
    """DC nodal analysis of the low-voltage network for one scenario (REQ-SCH-013, 041, 042): voltage at every node
    and current in every wire; no fuse or ampacity check."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.linalg import spsolve
    srcs = st.get("sources") or []
    if not srcs:
        raise ValueError("No source defined: add the battery or LVPS outputs first")
    net = network(ds, st, lib, scenario)
    br = [b for b in net["branches"] if b["R"] is not None]
    level = {"min": "U_min_V", "max": "U_max_V"}.get(scenario.get("level"), "U_nom_V")
    U_nom = _f(st.get("U_nom_V"), 110.0)
    lf = _f(scenario.get("load_factor"), 1.0)
    sources = []
    for s in srcs:
        U = _f(s.get(level), _f(s.get("U_nom_V"), U_nom))
        sources.append({**s, "U": U, "p": node_id(s["car"], s["device"], s["pin_pos"]),
                        "n": node_id(s["car"], s["device"], s["pin_neg"]),
                        "R": max(_f(s.get("R_int_mohm"), 1.0) * 1e-3, R_MIN)})
    loads = [{**l, "p": node_id(l["car"], l["device"], l["pin_pos"]), "n": node_id(l["car"], l["device"], l["pin_neg"]),
              "P": _f(l.get("P_W")) * lf, "type": str(l.get("type") or "P").upper()} for l in st.get("loads") or []]
    comps = _components(br + [{"a": s["p"], "b": s["n"], "R": s["R"]} for s in sources])
    live = set().union(*[c for c in comps if any(s["p"] in c for s in sources)]) if comps else set()
    nodes = sorted(live)
    idx = {n: i for i, n in enumerate(nodes)}
    grounds = {sorted(c & {s["n"] for s in sources})[0] for c in comps if c & {s["n"] for s in sources}}
    keep = [n for n in nodes if n not in grounds]
    kidx = {n: i for i, n in enumerate(keep)}
    N = len(keep)

    def stamp(rows, cols, vals, a, b, g):
        for x, y, v in ((a, a, g), (b, b, g), (a, b, -g), (b, a, -g)):
            if x in kidx and y in kidx:
                rows.append(kidx[x])
                cols.append(kidx[y])
                vals.append(v)

    base_r, base_c, base_v = [], [], []
    for b in br:
        if b["a"] in idx and b["b"] in idx:
            stamp(base_r, base_c, base_v, b["a"], b["b"], 1.0 / b["R"])
    I0 = np.zeros(N)
    for s in sources:
        stamp(base_r, base_c, base_v, s["p"], s["n"], 1.0 / s["R"])
        if s["p"] in kidx:
            I0[kidx[s["p"]]] += s["U"] / s["R"]
        if s["n"] in kidx:
            I0[kidx[s["n"]]] -= s["U"] / s["R"]
    live_loads = [l for l in loads if l["p"] in idx and l["n"] in idx]
    V = np.zeros(N)
    vl = {id(l): U_nom for l in live_loads}
    it = 0
    for it in range(60):
        r, c, v = list(base_r), list(base_c), list(base_v)
        I = I0.copy()
        for l in live_loads:
            if l["type"] == "Z":
                stamp(r, c, v, l["p"], l["n"], l["P"] / U_nom ** 2)
            elif l["type"] == "I":
                cur = l["P"] / U_nom
                if l["p"] in kidx:
                    I[kidx[l["p"]]] -= cur
                if l["n"] in kidx:
                    I[kidx[l["n"]]] += cur
            else:
                u = max(vl[id(l)], 0.2 * U_nom)
                stamp(r, c, v, l["p"], l["n"], l["P"] / u ** 2)
        if N == 0:
            break
        A = coo_matrix((v, (r, c)), shape=(N, N)).tocsc()
        Vn = spsolve(A, I)
        if not np.all(np.isfinite(Vn)):
            raise ValueError("The network cannot be solved: check the sources and the islands in the warnings")
        pot = lambda n: 0.0 if n not in kidx else Vn[kidx[n]]  # noqa: E731
        new = {id(l): pot(l["p"]) - pot(l["n"]) for l in live_loads}
        done = all(abs(new[k] - vl[k]) < 1e-6 * U_nom for k in new)
        vl, V = new, Vn
        if done:
            break
    pot = lambda n: 0.0 if n not in kidx else float(V[kidx[n]])  # noqa: E731
    warnings = []
    wres = []
    for b in br:
        if b["a"] not in idx:
            continue
        dv = pot(b["a"]) - pot(b["b"])
        cur = dv / b["R"]
        wres.append({**b, "I_A": cur, "dV_V": dv, "P_W": cur * cur * b["R"]})
    comp_of = {}
    for k, c in enumerate(_components(br)):
        for n in c:
            comp_of[n] = k
    pos = {comp_of.get(s["p"], ("s+", s["p"])) for s in sources}
    neg = {comp_of.get(s["n"], ("s-", s["n"])) for s in sources}
    lres = []
    for l in loads:
        if l["p"] not in idx or l["n"] not in idx or comp_of.get(l["p"], ("l", l["p"])) not in pos \
                or comp_of.get(l["n"], ("l", l["n"])) not in neg:
            lres.append({**l, "fed": False, "U_V": None, "drop_V": None})
            warnings.append({"kind": "load not fed", "ref": l.get("name") or l["device"], "car": l.get("car"),
                             "detail": "no path to a source: see the islands in the warnings"})
            continue
        u = pot(l["p"]) - pot(l["n"])
        src = next((s for s in sources if comp_of.get(s["p"]) == comp_of.get(l["p"])), sources[0])
        term = pot(src["p"]) - pot(src["n"])
        cur = l["P"] / U_nom if l["type"] == "I" else (u * l["P"] / U_nom ** 2 if l["type"] == "Z"
                                                      else l["P"] / u if u else 0.0)
        row = {**l, "fed": True, "U_V": u, "I_A": cur, "drop_V": term - u, "U_source_V": term,
               "source": src.get("name") or src["device"]}
        if _f(l.get("U_min_V")) and u < _f(l["U_min_V"]):
            warnings.append({"kind": "minimum voltage", "ref": l.get("name") or l["device"], "car": l.get("car"),
                             "detail": f"{u:.1f} V below its minimum {_f(l['U_min_V']):g} V"})
        lres.append(row)
    # voltage of every device of the calculated network: its highest and lowest pin against the − of the source
    dev_v = {}
    for n in nodes:
        car, tag, _ = n.split("|", 2)
        lo, hi = dev_v.get((car, tag), (math.inf, -math.inf))
        dev_v[(car, tag)] = (min(lo, pot(n)), max(hi, pot(n)))
    return {"nodes": {n: pot(n) for n in nodes}, "branches": wres, "loads": lres, "warnings": warnings,
            "devices": [{"car": c, "device": t, "U_V": hi, "U_low_V": lo} for (c, t), (lo, hi) in sorted(dev_v.items())],
            "sources": [{"name": s.get("name") or s["device"], "U_V": s["U"]} for s in sources],
            "iterations": it + 1, "scenario": scenario.get("name") or scenario.get("id")}


def _finder(res: dict):
    """Least-resistance path search over the solved branches."""
    adj = defaultdict(list)
    for b in res["branches"]:
        adj[b["a"]].append((b["b"], b, 1))
        adj[b["b"]].append((b["a"], b, -1))

    def dijkstra(start, targets):
        dist, prev, q = {start: 0.0}, {}, [(0.0, start)]
        while q:
            d, n = heapq.heappop(q)
            if n in targets:
                out, x = [], n
                while x != start:
                    p, b, sgn = prev[x]
                    out.append((p, x, b, sgn))
                    x = p
                return out[::-1]
            if d > dist.get(n, math.inf):
                continue
            for m, b, sgn in adj[n]:
                nd = d + b["R"]
                if nd < dist.get(m, math.inf):
                    dist[m], prev[m] = nd, (n, b, sgn)
                    heapq.heappush(q, (nd, m))
        return []
    return dijkstra


def load_path(res: dict, st: dict, load: dict) -> dict:
    """View 1 (REQ-SCH-015): outgoing and return path from a load to its source, by least resistance, with the drop
    of every segment and its share of the total."""
    srcs = [{**s, "p": node_id(s["car"], s["device"], s["pin_pos"]), "n": node_id(s["car"], s["device"], s["pin_neg"])}
            for s in st.get("sources") or []]
    finder = _finder(res)
    lp, ln = node_id(load["car"], load["device"], load["pin_pos"]), node_id(load["car"], load["device"], load["pin_neg"])
    out = finder(lp, {s["p"] for s in srcs})
    ret = finder(ln, {s["n"] for s in srcs})

    def segs(steps, direction):
        rows = []
        for a, b, br, sgn in steps:
            dv = res["nodes"].get(b, 0.0) - res["nodes"].get(a, 0.0)
            rows.append({"from": a, "to": b, "name": br["name"], "kind": br["kind"], "R_ohm": br["R"],
                         "I_A": abs(br["I_A"]), "drop_V": abs(dv), "row": br.get("row"), "file": br.get("file"),
                         "car": br.get("car"), "section": br.get("section"), "length_mm": br.get("length_mm"),
                         "direction": direction})
        return rows
    rows = segs(out, "out") + segs(ret, "return")
    total = sum(r["drop_V"] for r in rows) or 1.0
    for r in rows:
        r["share"] = r["drop_V"] / total
    worst = max(rows, key=lambda r: r["drop_V"]) if rows else None
    return {"segments": rows, "total_drop_V": sum(r["drop_V"] for r in rows), "worst": worst,
            "found": bool(out) and bool(ret)}
