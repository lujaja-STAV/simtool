"""Schematics ↔ vehicle model (REQ-SCH-016…018, 022, 023; REQ-VEH-025…027, 029, 032; REQ-AUX-033).

* **Links** between components of the power architecture and devices of the schematic: proposed from the device type
  or description against the component type, and the car of the device against the car of the component; the user
  confirms or rejects; a confirmed link is a device tag of the component (REQ-VEH-025). A device belongs to at most
  one component.
* **Consistency check**: components without a device, relevant devices without a component (with a one-step «add to
  the vehicle model»), car mismatches and different counts per type. Information only: nothing is ever generated or
  changed in the architecture automatically.
* **Published values** with their origin (*schematic rev. X*): the wiring resistance of the path between two linked
  components (connections of the architecture, REQ-VEH-026) and the AC loads of the device list (auxiliary load table,
  REQ-AUX-033). The receiving module decides; a manual value is never replaced without confirmation.
* **Power cables**: a cable of the power diagram can be linked to physical cables (car + ID.CABLE) or wires (car +
  NAME) of the wire list; it takes their length, cross-section, type and number of conductors. On a new revision a
  found link takes the new values and the change is listed; a missing one keeps its last values, is marked broken and
  gets proposals between the same devices (REQ-VEH-032). The simulation never fails because of a broken link.
"""
from __future__ import annotations

import heapq
import re
from collections import Counter, defaultdict

#: words of the device TYPE or DESCRIPTION that identify each component type (generic, uppercase)
TYPE_KEYS = {
    "pantograph": ("PANTOGRAPH",),
    "line_filter": ("LINE FILTER", "FILTER REACTOR", "FILTER CHOKE", "LINE REACTOR"),
    "dc_link": ("DC LINK", "DC-LINK", "FILTER CAPACITOR"),
    "transformer": ("MAIN TRANSFORMER", "TRANSFORMER"),
    "line_converter": ("LINE CONVERTER", "4QC"),
    "traction_inverter": ("TRACTION CONVERTER", "MOTOR CONVERTER", "TRACTION INVERTER", "PROPULSION", "INVERTER"),
    "traction_motor": ("TRACTION MOTOR",),
    "brake_chopper": ("BRAKE CHOPPER", "CHOPPER"),
    "brake_resistor": ("BRAKE RESISTOR", "BRAKING RESISTOR"),
    "aux_converter": ("AUXILIARY CONVERTER", "AUX CONVERTER", "AUXILIARY INVERTER", "STATIC INVERTER"),
    "battery_charger": ("BATTERY CHARGER", "LVPS", "LOW VOLTAGE POWER SUPPLY", "CHARGER"),
    "battery": ("BATTERY", "BATTERIES"),
    "lv_distribution": ("BATTERY DISTRIBUTION", "DISTRIBUTION BOX", "DISTRIBUTION"),
}
#: types whose devices must have a component in the vehicle model (REQ-SCH-017)
RELEVANT = ("battery", "battery_charger", "aux_converter", "traction_inverter", "line_filter", "brake_resistor",
            "pantograph")
#: words of AC loads of the auxiliary balance (REQ-AUX-033)
AC_LOAD_KEYS = ("FAN", "BLOWER", "HEATER", "HEATING", "COMPRESSOR", "PUMP", "AIR CONDITION", "HVAC", "COOLING UNIT")


def _text(dev: dict) -> str:
    return f"{dev.get('type') or ''} {dev.get('description') or ''}".upper()


def device_type(dev: dict) -> tuple[str | None, int]:
    """Component type that a device stands for, with the length of the words matched (more specific wins)."""
    t = _text(dev)
    best, score = None, 0
    for typ, keys in TYPE_KEYS.items():
        for k in keys:
            if re.search(r"(?<![A-Z])" + re.escape(k) + r"(?![A-Z])", t) and len(k) > score:
                best, score = typ, len(k)
    return best, score


def _letters(project: dict) -> list[str]:
    cars = ((project.get("vehicle") or {}).get("layout") or {}).get("cars") or []
    return [str(c.get("letter") or chr(65 + i)) for i, c in enumerate(cars)]


def apparatus_devices(ds: dict) -> list[dict]:
    """Top-level devices (the apparatus, REQ-SCH-024) of the schematic."""
    return [d for d in ds["devices"].values() if not d.get("parent")]


def linked(project: dict) -> dict:
    """(car, tag) → component id for every device tag of the architecture (a tag without a car: every car)."""
    from ..core.arrange import node_cars
    cars = node_cars(project)
    let = _letters(project)
    out = {}
    for n in (project.get("architecture") or {}).get("nodes") or []:
        c = cars.get(n["id"])
        for t in n.get("tags") or []:
            m = re.match(r"^([A-Z]):(.+)$", str(t))
            if m:
                out[(m.group(1), m.group(2))] = n["id"]
            else:
                out[(let[c - 1] if c and c <= len(let) else "*", str(t))] = n["id"]
    return out


def _is_linked(lk: dict, car: str, tag: str) -> str | None:
    return lk.get((car, tag)) or lk.get(("*", tag))


def proposals(project: dict, ds: dict) -> list[dict]:
    """Proposed links component ↔ device (REQ-SCH-016): same type, same car first, devices not linked yet and
    pairs not rejected before."""
    from ..core.arrange import node_cars
    cars = node_cars(project)
    let = _letters(project)
    lk = linked(project)
    rejected = set((project.get("schematics") or {}).get("rejected_links") or [])
    by_type: dict[str, list] = defaultdict(list)
    for d in apparatus_devices(ds):
        typ, sc = device_type(d)
        if typ and not _is_linked(lk, d["car"], d["tag"]):
            by_type[typ].append((sc, d))
    out = []
    taken = set()
    for n in (project.get("architecture") or {}).get("nodes") or []:
        if n.get("tags"):
            continue
        c = cars.get(n["id"])
        car = let[c - 1] if c and c <= len(let) else None
        cands = [d for _, d in sorted(by_type.get(n["type"], []), key=lambda x: (-x[0], x[1]["car"], x[1]["tag"]))
                 if (d["car"], d["tag"]) not in taken and f"{n['id']}|{d['car']}|{d['tag']}" not in rejected]
        same = [d for d in cands if d["car"] == car]
        pick = (same or cands)[:1]
        for d in pick:
            taken.add((d["car"], d["tag"]))
            out.append({"node": n["id"], "name": n.get("name") or n["id"], "type": n["type"], "car": car,
                        "device": d["tag"], "device_car": d["car"], "description": d.get("description") or "",
                        "same_car": d["car"] == car,
                        "reason": f"{'same car, ' if d['car'] == car else ''}device {d.get('type') or ''} "
                                  f"«{d.get('description') or ''}»".strip()})
    return out


def consistency(project: dict, ds: dict) -> dict:
    """Vehicle model against the schematic (REQ-SCH-017): information only."""
    from ..core.arrange import node_cars
    from ..core.library import arch_type
    cars = node_cars(project)
    let = _letters(project)
    lk = linked(project)
    nodes = (project.get("architecture") or {}).get("nodes") or []
    no_dev = [{"node": n["id"], "name": n.get("name") or n["id"], "type": n["type"]} for n in nodes
              if n["type"] in TYPE_KEYS and not n.get("tags")]
    missing, wrong_car = [], []
    count_dev: Counter = Counter()
    for d in apparatus_devices(ds):
        typ, _ = device_type(d)
        if not typ:
            continue
        count_dev[typ] += 1
        nid = _is_linked(lk, d["car"], d["tag"])
        if nid is None:
            if typ in RELEVANT:
                lab = (arch_type(typ) or {}).get("label", typ)
                missing.append({"car": d["car"], "device": d["tag"], "description": d.get("description") or "",
                                "type": typ, "type_label": lab})
            continue
        c = cars.get(nid)
        if c and c <= len(let) and let[c - 1] != d["car"]:
            n = next(x for x in nodes if x["id"] == nid)
            wrong_car.append({"node": nid, "name": n.get("name") or nid, "node_car": let[c - 1], "device": d["tag"],
                              "device_car": d["car"]})
    count_veh = Counter(n["type"] for n in nodes)
    counts = [{"type": t, "label": (arch_type(t) or {}).get("label", t), "schematic": count_dev[t],
               "vehicle": count_veh.get(t, 0)} for t in sorted(count_dev) if count_dev[t] != count_veh.get(t, 0)]
    return {"no_device": no_dev, "missing": missing, "wrong_car": wrong_car, "counts": counts}


# =========================================================================== published values (REQ-SCH-018)
def path_resistance(ds: dict, st: dict, lib: list[dict], a: tuple, b: tuple) -> float | None:
    """Resistance (Ω) of the lowest-resistance path of wires and internal connections between two devices."""
    from .model import network
    net = network(ds, st, lib)
    adj = defaultdict(list)
    for br in net["branches"]:
        if br.get("R") is not None:
            adj[br["a"]].append((br["b"], br["R"]))
            adj[br["b"]].append((br["a"], br["R"]))
    start = [n for n in adj if tuple(n.split("|")[:2]) == a]
    goal = {n for n in adj if tuple(n.split("|")[:2]) == b}
    if not start or not goal:
        return None
    dist = {n: 0.0 for n in start}
    pq = [(0.0, n) for n in start]
    while pq:
        d, x = heapq.heappop(pq)
        if x in goal:
            return d
        if d > dist.get(x, float("inf")):
            continue
        for y, r in adj[x]:
            nd = d + r
            if nd < dist.get(y, float("inf")):
                dist[y] = nd
                heapq.heappush(pq, (nd, y))
    return None


def connection_resistances(project: dict, ds: dict, st: dict, lib: list[dict], rev: str) -> list[dict]:
    """Wiring resistance of every connection of the architecture whose two components are linked to devices
    (REQ-SCH-018 a, REQ-VEH-026): the loop (out and back), with its origin."""
    lk = linked(project)
    devs_of = defaultdict(list)
    for (car, tag), nid in lk.items():
        if car != "*":
            devs_of[nid].append((car, tag))
    out = []
    for l in (project.get("architecture") or {}).get("links") or []:
        a, b = l["from"]["node"], l["to"]["node"]
        best = None
        for da in devs_of.get(a, []):
            for db in devs_of.get(b, []):
                r = path_resistance(ds, st, lib, da, db)
                if r is not None and (best is None or r < best[0]):
                    best = (r, da, db)
        if best:
            out.append({"link": l.get("id"), "R_mohm": round(2 * best[0] * 1e3, 3), "origin": f"schematic rev. {rev}",
                        "from": f"{best[1][0]}·{best[1][1]}", "to": f"{best[2][0]}·{best[2][1]}",
                        "current": (l.get("wiring") or {}).get("R_mohm"),
                        "current_origin": (l.get("wiring") or {}).get("origin") or "estimated"})
    return out


def ac_loads(project: dict, ds: dict, rev: str) -> list[dict]:
    """AC loads of the device list for the auxiliary load table (REQ-AUX-033): grouped by description, with the
    units per car from the device locations."""
    let = _letters(project)
    idx = {l: str(i + 1) for i, l in enumerate(let)}
    have = {str(t) for l in (project.get("auxiliaries") or {}).get("loads") or [] for t in l.get("tags") or []}
    groups: dict[str, dict] = {}
    for d in apparatus_devices(ds):
        t = _text(d)
        if not any(re.search(r"(?<![A-Z])" + re.escape(k), t) for k in AC_LOAD_KEYS):
            continue
        if f"{d['car']}:{d['tag']}" in have:
            continue
        name = (d.get("description") or d["tag"]).strip()
        g = groups.setdefault(name.upper(), {"name": name, "units": Counter(), "tags": [], "origin": f"schematic rev. {rev}"})
        g["units"][idx.get(d["car"], d["car"])] += 1
        g["tags"].append(f"{d['car']}:{d['tag']}")
    return [{**g, "units": dict(g["units"])} for g in groups.values()]


# =========================================================================== power cables (REQ-SCH-022/023, VEH-029/032)
def power_wires(ds: dict, text: str = "", car: str | None = None, min_section: float = 0.0, by: str = "cable") -> list:
    """Physical cables (car + ID.CABLE, all their cores) or wires (car + NAME) of the wire list, filtered."""
    t = (text or "").strip().upper()
    if by == "cable":
        grp = defaultdict(list)
        for w in ds["wires"]:
            if w.get("id_cable"):
                grp[(w["car"], w["id_cable"])].append(w)
        items = [{"car": c, "id": k, "by": "cable", "cores": len(ws), "section": ws[0].get("section"),
                  "type": ws[0].get("cable_type"), "length_m": _mean([x["length_mm"] for x in ws]) / 1000
                  if _mean([x["length_mm"] for x in ws]) else None,
                  "between": f"{ws[0]['a'][1]} → {ws[0]['b'][1]}"} for (c, k), ws in grp.items()]
    else:
        items = [{"car": w["car"], "id": w["name"], "by": "wire", "cores": 1, "section": w.get("section"),
                  "type": w.get("cable_type"), "length_m": w["length_mm"] / 1000 if w.get("length_mm") else None,
                  "between": f"{w['a'][1]} → {w['b'][1]}"} for w in ds["wires"]]
    out = [i for i in items if (not car or i["car"] == car) and (i["section"] or 0) >= min_section
           and (not t or t in str(i["id"]).upper() or t in str(i["type"] or "").upper() or t in i["between"].upper())]
    return sorted(out, key=lambda i: (-(i["section"] or 0), i["car"], str(i["id"])))[:400]


def _mean(v):
    v = [x for x in v if x]
    return sum(v) / len(v) if v else None


def resolve_cable(cable: dict, ds: dict) -> dict | None:
    """Values of a linked cable from the wire list: length (mean of its cores), cross-section, type and number of
    conductors in parallel; None when its identifiers are gone."""
    ws = []
    for ref in cable.get("schematic") or []:
        if ref.get("by", "cable") == "cable":
            ws += [w for w in ds["wires"] if w["car"] == ref["car"] and w.get("id_cable") == ref["id"]]
        else:
            ws += [w for w in ds["wires"] if w["car"] == ref["car"] and w["name"] == ref["id"]]
    if not ws:
        return None
    L = _mean([w["length_mm"] for w in ws])
    return {"length_m": round(L / 1000, 3) if L else None, "section_mm2": ws[0].get("section"),
            "type": ws[0].get("cable_type"), "parallel": max(len(ws) // max(int(cable.get("poles") or 1), 1), 1)}


def sync_cables(project: dict, ds: dict, rev: str) -> list[dict]:
    """Apply a schematic revision to the linked cables (in place) and list what happened (REQ-VEH-032)."""
    changes = []
    for l in (project.get("architecture") or {}).get("links") or []:
        c = l.get("cable")
        if not c or c.get("mode") != "schematic" or not c.get("schematic"):
            continue
        v = resolve_cable(c, ds)
        name = c.get("name") or l.get("id")
        if v is None:
            if not c.get("broken"):
                c["broken"] = f"link broken (last values from {c.get('origin') or 'an earlier revision'})"
                changes.append({"cable": name, "change": c["broken"], "link": l.get("id")})
            continue
        diff = {k: (c.get(k), v[k]) for k in ("length_m", "type", "parallel") if v[k] is not None and c.get(k) != v[k]}
        for k, (_, new) in diff.items():
            c[k] = new
        c.pop("broken", None)
        c["origin"] = f"schematic rev. {rev}"
        if diff:
            changes.append({"cable": name, "link": l.get("id"),
                            "change": ", ".join(f"{k}: {a} → {b}" for k, (a, b) in diff.items())})
    return changes


def cable_proposals(project: dict, ds: dict) -> list[dict]:
    """For connections between two components with device tags: the physical cables of the wire list that run
    between those devices (REQ-SCH-022 link proposal; also the re-link of a broken cable)."""
    lk = linked(project)
    devs_of = defaultdict(set)
    for (car, tag), nid in lk.items():
        devs_of[nid].add(tag)
    out = []
    for l in (project.get("architecture") or {}).get("links") or []:
        c = l.get("cable")
        if not c or (c.get("mode") == "schematic" and not c.get("broken")):
            continue
        a, b = devs_of.get(l["from"]["node"], set()), devs_of.get(l["to"]["node"], set())
        if not a or not b:
            continue
        seen = set()
        for w in ds["wires"]:
            ends = {w["a"][1], w["b"][1]}
            if ends & a and ends & b:
                key = (w["car"], w.get("id_cable") or w["name"], "cable" if w.get("id_cable") else "wire")
                if key not in seen:
                    seen.add(key)
                    out.append({"link": l.get("id"), "cable": c.get("name") or l.get("id"), "car": key[0],
                                "id": key[1], "by": key[2], "section": w.get("section"), "type": w.get("cable_type")})
    return out
