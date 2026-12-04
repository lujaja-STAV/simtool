"""Data of the network view (REQ-SCH-038): train → car → groups (zone or SIGNAL group) → devices → pins.

The view works at the level of the **apparatus** (top of the tag hierarchy, REQ-SCH-024): a wire to ``XX-A01-X3``
belongs to ``XX-A01``, and the pin is shown as ``X3:4``. Broken parts are marked: devices of islands (not connected to
any source), open ends (floating pins, wires to cars not imported, devices not in the device list).
"""
from __future__ import annotations

from collections import Counter, defaultdict

from .model import _calc_wires, apparatus, connected_pins, island_components, network, node_id


def _zone_key(z: str) -> str:
    z = str(z or "")
    return z[1:] if z[:1].isalpha() else z


def train(ds: dict, st: dict, letters: list[str], validation: list[dict]) -> dict:
    """Level 1: one box per car (order of the vehicle layout) and the inter-car connections per SIGNAL group."""
    dev = Counter(c for c, _ in ds["devices"])
    wires = Counter(w["car"] for w in ds["wires"])
    warn = Counter(v.get("car") for v in validation if v["level"] in ("error", "warning") and not v.get("ack"))
    links = Counter()
    for w in ds["wires"]:
        if w["a"][0] != w["b"][0]:
            a, b = sorted((w["a"][0], w["b"][0]))
            links[(a, b, w["signal"])] += 1
    return {"cars": [{"car": c, "imported": c in ds["cars"], "devices": dev.get(c, 0), "wires": wires.get(c, 0),
                      "warnings": warn.get(c, 0)} for c in letters] +
                    [{"car": c, "imported": True, "devices": dev.get(c, 0), "wires": wires.get(c, 0),
                      "warnings": warn.get(c, 0), "unknown": True} for c in ds["cars"] if c not in letters],
            "links": [{"a": a, "b": b, "signal": s, "wires": n} for (a, b, s), n in sorted(links.items())]}


def car(ds: dict, st: dict, lib: list[dict], c: str) -> dict:
    """Level 2 and below for one car: apparatus with zone, dominant SIGNAL group, pins; wires between apparatus."""
    devs = ds["devices"]
    sig = st["signals"]
    calc_ids = {id(w) for w in _calc_wires(ds, st)}
    app_of = {}

    def app(car_, tag):
        k = (car_, tag)
        if k not in app_of:
            app_of[k] = apparatus(devs, car_, tag)
        return app_of[k]

    net = network(ds, st, lib)
    through = connected_pins(net, st)
    nodes: dict[str, dict] = {}
    wires = []
    deg = Counter()
    for w in ds["wires"]:
        deg[node_id(*w["a"])] += 1
        deg[node_id(*w["b"])] += 1
    sig_count = defaultdict(Counter)

    def touch(end, w):
        car_, tag, pin = end
        a = app(car_, tag)
        nid = f"{car_}|{a}"
        n = nodes.get(nid)
        if n is None:
            d = devs.get((car_, a)) or {}
            n = nodes[nid] = {"id": nid, "car": car_, "tag": a, "listed": bool(d), "description": d.get("description", ""),
                              "type": d.get("type", ""), "zone": d.get("zone") or "", "pins": {}, "open": [],
                              "external": car_ != c, "corrected": bool(d.get("corrected"))}
        if not n["zone"]:
            n["zone"] = w["zone_a"] if end is w["a"] else w["zone_b"]
        label = f"{tag[len(a) + 1:]}:{pin}" if tag != a else str(pin)
        n["pins"].setdefault(label, {"pin": pin, "tag": tag, "wires": []})["wires"].append(w["name"])
        sig_count[nid][w["signal"]] += 1
        if deg[node_id(*end)] == 1 and id(w) in calc_ids and node_id(*end) not in through:
            n["open"].append(f"{label} (only wire {w['name']})")
        return nid

    imported = set(ds["cars"])
    for w in ds["wires"]:
        if w["a"][0] != c and w["b"][0] != c:
            continue
        na, nb = touch(w["a"], w), touch(w["b"], w)
        wires.append({"id": f"{w['car']}|{w['name']}", "name": w["name"], "car": w["car"], "a": na, "b": nb,
                      "pa": f"{w['a'][1]}:{w['a'][2]}", "pb": f"{w['b'][1]}:{w['b'][2]}", "signal": w["signal"],
                      "calc": id(w) in calc_ids, "length_mm": w["length_mm"], "section": w["section"],
                      "cable_type": w["cable_type"], "origin": w.get("origin"), "corrected": bool(w.get("corrected")),
                      "node_a": node_id(*w["a"]), "node_b": node_id(*w["b"])})
    for n in nodes.values():
        n["signal"] = sig_count[n["id"]].most_common(1)[0][0] if sig_count[n["id"]] else ""
        n["zkey"] = _zone_key(n["zone"])
        n["pins"] = [{"label": k, **v} for k, v in sorted(n["pins"].items())]
        if n["external"] and n["car"] not in imported:
            n["open"].append(f"car {n['car']} not imported")
        elif not n["listed"] and n["car"] in ds["cars_with_devices"]:
            n["open"].append("not in the device list")
    # islands of the calculated network (devices drawn greyed)
    src_nodes = {node_id(s.get("car"), s.get("device"), s.get(k)) for s in st.get("sources") or []
                 for k in ("pin_pos", "pin_neg")}
    loads = [{"a": node_id(l.get("car"), l.get("device"), l.get("pin_pos")), "R": 1.0,
              "b": node_id(l.get("car"), l.get("device"), l.get("pin_neg"))} for l in st.get("loads") or []]
    island = set()
    if src_nodes:
        for comp in island_components(net["branches"] + loads, src_nodes):
            for x in comp:
                cc, tag, _ = x.split("|", 2)
                island.add(f"{cc}|{app(cc, tag)}")
    for nid in island:
        if nid in nodes:
            nodes[nid]["island"] = True
    roles = {}
    for kind, items in (("source", st.get("sources") or []), ("load", st.get("loads") or [])):
        for s in items:
            nid = f"{s.get('car')}|{app(s.get('car'), s.get('device') or '')}"
            if nid in nodes:
                nodes[nid].setdefault("roles", []).append({"kind": kind, "name": s.get("name") or s.get("device")})
            roles[nid] = kind
    return {"car": c, "nodes": list(nodes.values()), "wires": wires,
            "zones": st.get("zones") or {},
            "signals": {k: {"name": v.get("name", ""), "calc": bool(v.get("calc"))} for k, v in sig.items()}}


def find(ds: dict, text: str, limit: int = 30) -> list[dict]:
    """Search by device tag or wire name (REQ-SCH-038)."""
    t = str(text or "").strip().upper()
    if not t:
        return []
    out = []
    for (c, tag), d in ds["devices"].items():
        if t in tag.upper():
            out.append({"kind": "device", "car": c, "ref": tag, "app": apparatus(ds["devices"], c, tag),
                        "detail": d.get("description", "")})
            if len(out) >= limit:
                return out
    for w in ds["wires"]:
        if t in w["name"].upper():
            out.append({"kind": "wire", "car": w["car"], "ref": w["name"],
                        "app": apparatus(ds["devices"], w["a"][0], w["a"][1]), "app_car": w["a"][0],
                        "detail": f"{w['a'][1]}:{w['a'][2]} → {w['b'][1]}:{w['b'][2]}"})
            if len(out) >= limit:
                break
    return out
