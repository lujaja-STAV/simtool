"""Role of every device in the network and the pin pairs of pass-through devices (REQ-SCH-047…049, 052).

The lists say where the wires go, not what happens inside the devices. Every device gets a **role**:

* ``pass``     current goes through it from pin to pin, with the pin pairs of the rules below;
* ``load``     it consumes between a supply pin and a return pin (lamps, coils, equipment inputs);
* ``source``   battery, LVPS output;
* ``blackbox`` supplier equipment: nothing passes through it unless the user defines it;
* ``ignore``   not part of the calculated network.

The role comes from the component library (user folder), most specific first: an entry for this device
(``match: {device, car}``), for its part number (``reference``) or for its class (``type``); otherwise from the
default of its class (generic electrical conventions below). The role and its origin are shown on the device.

Pin-pair rules of a pass-through device (generic conventions, REQ-SCH-048):

* main poles in consecutive pairs ``1-2``, ``3-4``, ``5-6`` and ``L1-T1``, ``L2-T2``, ``L3-T3``;
* auxiliary contacts by two-digit numbers: ``x3-x4`` normally open, ``x1-x2`` normally closed; a changeover
  ``x1-x2`` / ``x1-x4`` closes only one side (normally open by default, all contacts being closed, REQ-SCH-041);
* coils ``A1-A2`` are never bridged;
* terminals: pins of the same terminal (``1A-1B``), or the two sides of a single-terminal device;
* mating connectors: a socket and a plug of the same stem (``…-XS`` / ``…-XP``, ``…-XS2`` / ``…-XP2``) are joined
  pin to pin.
"""
from __future__ import annotations

import re
from collections import defaultdict

ROLES = {"pass": "pass-through", "load": "load", "source": "source", "blackbox": "black box", "ignore": "ignore"}

#: default role and rule of a device class (keywords of the class, generic)
CLASS_DEFAULTS = [
    (("TERMINAL BOARD", "TERMINAL STRIP"), "pass", "terminal"),
    (("TERMINAL",), "pass", "terminal_single"),
    (("CONNECTOR", "PLUG", "SOCKET"), "pass", "connector"),
    (("CIRCUIT BREAKER", "BREAKER", "MCB", "FUSE", "DISCONNECTOR", "ISOLATOR"), "pass", "poles"),
    (("CONTACTOR", "RELAY", "PUSHBUTTON", "SWITCH"), "pass", "contacts"),
    (("BATTER",), "source", None),
    (("LAMP", "LIGHT", "HEATER", "FAN", "COIL", "SOLENOID", "HORN", "BUZZER"), "load", None),
    (("APPARATUS", "EQUIPMENT", "CONVERTER", "UNIT", "CONTROLLER", "CABINET"), "blackbox", None),
]


def class_default(dev_type: str) -> tuple[str | None, str | None]:
    t = str(dev_type or "").upper()
    for keys, role, rule in CLASS_DEFAULTS:
        if any(k in t for k in keys):
            return role, rule
    return None, None


def _num(p: str):
    m = re.fullmatch(r"\s*(\d+)\s*", str(p))
    return int(m.group(1)) if m else None


def pole_pairs(pins: set[str]) -> list[tuple[str, str]]:
    """Main poles 1-2, 3-4, 5-6 (odd with the next even) and L1-T1… (REQ-SCH-048)."""
    out = []
    nums = {_num(p): p for p in pins if _num(p) is not None and _num(p) < 10}
    for k in (1, 3, 5, 7):
        if k in nums and k + 1 in nums:
            out.append((nums[k], nums[k + 1]))
    up = {str(p).strip().upper(): p for p in pins}
    for k in (1, 2, 3):
        if f"L{k}" in up and f"T{k}" in up:
            out.append((up[f"L{k}"], up[f"T{k}"]))
    return out


def contact_pairs(pins: set[str], changeover: str = "no") -> list[tuple[str, str]]:
    """Auxiliary contacts by two-digit numbers: x3-x4 (NO), x1-x2 (NC); a changeover x1/x2/x4 closes one side."""
    out = []
    two = {}
    for p in pins:
        m = re.fullmatch(r"\s*(\d)(\d)\s*", str(p))
        if m:
            two[(int(m.group(1)), int(m.group(2)))] = p
    for x in range(1, 10):
        has = {d: two.get((x, d)) for d in (1, 2, 3, 4)}
        if has[1] and has[2] and has[4]:                          # changeover: one side only
            out.append((has[1], has[4]) if changeover != "nc" else (has[1], has[2]))
            continue
        if has[3] and has[4]:
            out.append((has[3], has[4]))
        if has[1] and has[2]:
            out.append((has[1], has[2]))
        if has[1] and has[4] and not has[2]:
            out.append((has[1], has[4]))
    return out + pole_pairs(pins)


def terminal_pairs(pins: set[str], single: bool = False) -> list[tuple[str, str]]:
    groups: dict[str, list[str]] = defaultdict(list)
    for p in sorted(pins):
        m = re.fullmatch(r"\s*(\d+)\s*([A-Za-z]{0,2})\s*", str(p))
        groups[m.group(1) if m else f"={p}"].append(p)
    out = [(g[0], q) for g in groups.values() if len(g) > 1 for q in g[1:]]
    if single and not out and len(pins) == 2:
        out = [tuple(sorted(pins))]
    return out


def rule_pairs(rule: str | None, pins: set[str], changeover: str = "no") -> list[tuple[str, str]]:
    if rule in ("terminal", "terminal_single"):
        return terminal_pairs(pins, rule == "terminal_single")
    if rule == "poles":
        return pole_pairs(pins)
    if rule == "contacts":
        return contact_pairs(pins, changeover)
    if rule == "auto":
        return contact_pairs(pins, changeover) + terminal_pairs(pins)
    return []


_MATE = re.compile(r"^(.*)-X([SP])(\d*)$", re.I)


def mating_pairs(pins: dict) -> list[tuple[tuple, tuple]]:
    """Socket and plug of the same stem joined pin to pin: ((car, tag, pin), (car, tag, pin)) pairs."""
    by = defaultdict(dict)
    for (car, tag), ps in pins.items():
        m = _MATE.match(str(tag or ""))
        if m:
            by[(car, m.group(1).upper(), m.group(3))][m.group(2).upper()] = (tag, ps)
    out = []
    for (car, _, _), sides in by.items():
        if "S" in sides and "P" in sides:
            (ts, ps), (tp, pp) = sides["S"], sides["P"]
            for p in sorted(set(ps) & set(pp)):
                out.append(((car, ts, p), (car, tp, p)))
    return out


def library_match(lib: list[dict], dev: dict) -> tuple[dict | None, str]:
    """The most specific library entry of a device and its scope: device, reference or class."""
    from .model import class_key
    tag, car = str(dev.get("tag") or ""), str(dev.get("car") or "")
    for e in lib:
        m = e.get("match") or {}
        if m.get("device") and str(m["device"]) == tag and str(m.get("car") or car) == car:
            return e, "device"
    ref = str(dev.get("reference") or "").strip().upper()
    for e in lib:
        m = e.get("match") or {}
        if m.get("reference") and ref and str(m["reference"]).strip().upper() == ref:
            return e, "reference"
    typ = class_key(dev.get("type"))
    for e in lib:
        m = e.get("match") or {}
        if m.get("type") and typ and class_key(m["type"]) == typ:
            return e, "class"
    return None, ""


def role_of(lib: list[dict], dev: dict) -> dict:
    """Role of a device with its origin, its rule and its explicit links (REQ-SCH-047)."""
    e, scope = library_match(lib, dev)
    d_role, d_rule = class_default(dev.get("type"))
    if e is not None:
        role = e.get("role")
        rule = e.get("rule")
        links = e.get("links")
        if e.get("bridge_all") and not rule:
            rule = "bridge_all" if scope in ("device", "reference") else "terminal"
        if role is None:
            role = "pass" if (links or rule) else (d_role or ("blackbox" if links == [] else None))
        origin = {"device": "this device", "reference": "its part number", "class": "its class"}[scope]
        if e.get("learnt"):
            origin += " (taught)"
        elif e.get("origin") in ("imported", "company"):
            origin += f" ({e['origin']} model)"
        unconf = str(e.get("status") or "confirmed") == "check"           # REQ-SCH-061: never silent
        if unconf:
            origin += " · unconfirmed model"
        return {"role": role, "rule": rule or (d_rule if role == "pass" and not links else None),
                "links": list(links or []), "origin": origin, "changeover": e.get("changeover", "no"),
                "entry": e, "unconfirmed": unconf}
    return {"role": d_role, "rule": d_rule, "links": [], "origin": "class rule" if d_role else "none",
            "changeover": "no", "entry": None, "unconfirmed": False}


def internal(lib: list[dict], dev: dict, pins: set[str]) -> list[dict]:
    """Internal connections of a device in the calculated network, from its role."""
    r = role_of(lib, dev)
    if r["role"] != "pass":
        return []
    if r["links"]:
        return [dict(x) for x in r["links"]]
    if r["rule"] == "bridge_all":
        ps = sorted(pins)
        return [{"a": ps[0], "b": p, "kind": "bridge"} for p in ps[1:]]
    kind = "contact" if r["rule"] == "contacts" else "fuse" if r["rule"] == "poles" else "bridge"
    return [{"a": a, "b": b, "kind": kind} for a, b in rule_pairs(r["rule"], pins, r["changeover"])]


# =========================================================================== blocking devices (REQ-SCH-049)
def reach(branches: list[dict], start: set) -> set:
    adj = defaultdict(set)
    for b in branches:
        if b.get("R") is not None:
            adj[b["a"]].add(b["b"])
            adj[b["b"]].add(b["a"])
    seen, stack = set(start), list(start)
    while stack:
        for y in adj[stack.pop()]:
            if y not in seen:
                seen.add(y)
                stack.append(y)
    return seen


def analysis(ds: dict, st: dict, lib: list[dict]) -> dict:
    """Walk the network from every source: coverage, blocking devices ranked by what they cut off, and the loads
    that can be proposed (REQ-SCH-049, 051, 052)."""
    from .model import _calc_wires, network, node_id
    net = network(ds, st, lib)
    src = {node_id(s.get("car"), s.get("device"), s.get(k)) for s in st.get("sources") or [] for k in ("pin_pos", "pin_neg")}
    reached = reach(net["branches"], src) if src else set()
    wired: dict[tuple, set] = defaultdict(set)
    groups: dict[tuple, set] = defaultdict(set)
    for w in _calc_wires(ds, st):
        for end in (w["a"], w["b"]):
            wired[(end[0], end[1])].add(end[2])
            groups[(end[0], end[1])].add(w["signal"])
    devs = set(wired)
    # a device is reached when every wired pin of it is (a load reached only on its return is not)
    reached_devs = {d for d in devs if all(node_id(d[0], d[1], p) in reached for p in wired[d])}
    touched = {d for d in devs if any(node_id(d[0], d[1], p) in reached for p in wired[d])}
    placed = {(x.get("car"), x.get("device")) for x in list(st.get("loads") or []) + list(st.get("sources") or [])}
    # what is behind a blocking device: the parts of the network not reached, found once (REQ-SCH-064: a walk per
    # device would take minutes on a whole vehicle); the reached part is closed, so a walk never enters it
    adj = defaultdict(set)
    for b_ in net["branches"]:
        if b_.get("R") is not None:
            adj[b_["a"]].add(b_["b"])
            adj[b_["b"]].add(b_["a"])
    comp, comp_devs = {}, []
    for n0 in adj:
        if n0 in reached or n0 in comp:
            continue
        k, stack, devs_k = len(comp_devs), [n0], set()
        comp[n0] = k
        while stack:
            x = stack.pop()
            devs_k.add(tuple(x.split("|")[:2]))
            for y in adj[x]:
                if y not in comp and y not in reached:
                    comp[y] = k
                    stack.append(y)
        comp_devs.append(devs_k)
    blocking = []
    for d in sorted(devs):
        if d in placed:
            continue
        ps = wired[d]
        hit = {p for p in ps if node_id(d[0], d[1], p) in reached}
        if not hit or len(ps) < 2 or hit == ps:
            continue
        dev = ds["devices"].get(d) or {"tag": d[1], "car": d[0], "type": "", "reference": ""}
        r = role_of(lib, {**dev, "car": d[0]})
        if r["role"] in ("load", "blackbox", "ignore", "source"):
            continue
        ks = {comp[n] for n in (node_id(d[0], d[1], p) for p in ps - hit) if n in comp}
        cut = set().union(*[comp_devs[k] for k in ks]) - {d} if ks else set()
        blocking.append({"car": d[0], "tag": d[1], "type": dev.get("type") or "", "reference": dev.get("reference") or "",
                         "description": dev.get("description") or "", "role": r["role"] or "none", "origin": r["origin"],
                         "pins": sorted(ps), "reached_pins": sorted(hit), "cut_off": len(cut),
                         "circuit": ", ".join(sorted(groups[d]))})
    blocking.sort(key=lambda b: (-b["cut_off"], b["car"], b["tag"]))
    proposed = []
    for d in sorted(touched):
        if d in placed:
            continue
        dev = ds["devices"].get(d) or {"tag": d[1], "car": d[0], "type": "", "reference": ""}
        r = role_of(lib, {**dev, "car": d[0]})
        if r["role"] not in ("load", "blackbox"):
            continue
        from .model import device_pins
        pp = device_pins(ds, st, d[0], d[1])
        pos, neg = pp["proposed"].get("pin_pos"), pp["proposed"].get("pin_neg")
        if pos and neg and pos != neg and all(node_id(d[0], d[1], x) in reached for x in (pos, neg)):
            proposed.append({"car": d[0], "device": d[1], "name": dev.get("description") or d[1], "pin_pos": pos,
                             "pin_neg": neg, "role": r["role"]})
    return {"coverage": len(reached_devs) / len(devs) if devs else 0.0, "devices": len(devs),
            "reached": len(reached_devs), "blocking": blocking, "proposed_loads": proposed,
            "reached_nodes": reached}


def teach_entry(scope: str, dev: dict, role: str, pairs: list | None = None, changeover: str | None = None) -> dict:
    """Library entry for what the user teaches on a device (REQ-SCH-049): for this device, its part number or its
    class."""
    if role not in ROLES:
        raise ValueError(f"Role «{role}» not known")
    if scope == "device":
        match = {"device": dev["tag"], "car": dev["car"]}
    elif scope == "reference":
        if not dev.get("reference"):
            raise ValueError(f"{dev['tag']} has no part number in the device list: teach it for the device or the class")
        match = {"reference": dev["reference"]}
    elif scope == "class":
        if not dev.get("type"):
            raise ValueError(f"{dev['tag']} has no class (TYPE) in the device list: teach it for the device")
        match = {"type": dev["type"]}
    else:
        raise ValueError(f"Scope «{scope}» not known")
    e = {"match": match, "role": role, "learnt": True}
    if role == "pass":
        if not pairs:
            raise ValueError("Give at least one pin pair (pin a ↔ pin b) for a pass-through device")
        e["links"] = [{"a": str(a), "b": str(b), "kind": "bridge"} for a, b in pairs]
    if changeover:
        e["changeover"] = changeover
    return e


# =========================================================================== circuits from the sources (REQ-SCH-050)
TRANSPARENT_RULES = {"terminal", "terminal_single", "connector"}


def circuits(ds: dict, st: dict, lib: list[dict], simplified: bool = True, blocking: list | None = None,
             max_devices: int = 600) -> list[dict]:
    """The network as trees that start at each source and unfold outwards (source → protection → distribution →
    loads), at the level of the devices. In the simplified view the transparent devices (terminals, connectors) are
    hidden: a chain source → terminal → connector → terminal → device is one segment that lists them."""
    from .model import _calc_wires
    adj: dict[tuple, list] = defaultdict(list)
    for w in _calc_wires(ds, st):
        a, b = (w["a"][0], w["a"][1]), (w["b"][0], w["b"][1])
        if a != b:
            adj[a].append((b, w["name"], w["signal"]))
            adj[b].append((a, w["name"], w["signal"]))
    block = {(b["car"], b["tag"]) for b in blocking or []}
    loads = {(x.get("car"), x.get("device")) for x in st.get("loads") or []}

    def info(d):
        dev = ds["devices"].get(d) or {"tag": d[1], "car": d[0], "type": "", "reference": ""}
        r = role_of(lib, {**dev, "car": d[0]})
        return dev, r

    out = []
    seen_all: set = set()
    for s in st.get("sources") or []:
        root = (s.get("car"), s.get("device"))
        seen = {root}
        count = [0]

        def walk(d, depth=0):
            kids = []
            for nb, wire, sig in sorted(adj.get(d, []), key=lambda x: (x[0][0], x[0][1])):
                if nb in seen or count[0] >= max_devices or depth > 60:
                    continue
                seen.add(nb)
                count[0] += 1
                hidden, wires, cur = [], [wire], nb
                while simplified:
                    dev, r = info(cur)
                    nxt = [x for x in adj.get(cur, []) if x[0] not in seen]
                    if r["role"] == "pass" and r["rule"] in TRANSPARENT_RULES and len(nxt) == 1 and cur not in block:
                        hidden.append(cur[1])
                        seen.add(nxt[0][0])
                        wires.append(nxt[0][1])
                        cur = nxt[0][0]
                        continue
                    break
                dev, r = info(cur)
                kids.append({"car": cur[0], "device": cur[1], "description": dev.get("description") or "",
                             "role": r["role"] or "none", "hidden": hidden, "wires": wires, "signal": sig,
                             "blocking": cur in block, "load": cur in loads,
                             "children": walk(cur, depth + 1) if r["role"] in ("pass", None) or cur == root else []})
            return kids

        tree = walk(root)
        seen_all |= seen
        out.append({"source": s.get("name") or s.get("device"), "car": root[0], "device": root[1],
                    "children": tree, "devices": len(seen), "truncated": count[0] >= max_devices})
    return out
