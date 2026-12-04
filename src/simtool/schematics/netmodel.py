"""Network model of Schematics (REQ-SCH-054…063, 066): the file that says what is connected inside each device, per
part number, class or single device. It is produced outside the application (from the schematics, reviewed by the
user) and loaded as a file; the wires and devices always come from the lists.

Format (Appendix A of ``docs/requirements/schematics.md``)::

    format: 1
    header: {name, generated_by, generated_on, lists_revision, cars, documents}
    entries:
      - match: {reference: …} | {type: …} | {device: …, car: …}
        role: pass | load | source | blackbox | ignore
        links: [{a, b, kind: bridge | fuse | contact | resistor, R_ohm}]
        rule: poles | contacts | connector | terminal | terminal_single
        bridge_all: true            # every pin joined (busbars), device or part number only
        changeover: no | nc
        status: confirmed | check
        note: …
        source: {document, page}

The older library (a bare list of entries) is read as format 1 without header.
"""
from __future__ import annotations

import copy
import hashlib
from collections import defaultdict

import yaml

FORMAT = 1                  # internal connections only (Appendix A)
WIRING_FORMAT = 2           # the whole wiring: cars, devices, wires and internal connections (Appendix B)
ROLES = ("pass", "load", "source", "blackbox", "ignore")
KINDS = ("bridge", "fuse", "contact", "resistor", "diode")
RULES = ("poles", "contacts", "connector", "terminal", "terminal_single")
ENTRY_KEYS = {"match", "role", "links", "rule", "bridge_all", "changeover", "status", "note", "source", "material",
              "R_ohm", "learnt", "origin", "check"}
MATCH_KEYS = {"device", "car", "reference", "type"}
HEADER_KEYS = ("name", "generated_by", "generated_on", "lists_revision", "cars", "documents")


# ------------------------------------------------------------------ reading and writing
def parse(text: str, generated: bool = True) -> dict:
    """The model of a YAML text. ``generated``: entries without status count as «check» (REQ-SCH-058)."""
    try:
        d = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f" (line {mark.line + 1}, column {mark.column + 1})" if mark else ""
        raise ValueError(f"The network model is not valid YAML{where}: {getattr(exc, 'problem', exc)}") from None
    if d is None:
        d = []
    if isinstance(d, list):                                    # the older library: a bare list of entries
        d = {"format": FORMAT, "header": {}, "entries": d}
    if not isinstance(d, dict) or not isinstance(d.get("entries", []), list):
        raise ValueError("The network model must have «entries»: a list of entries, each with «match»")
    fmt = int(d.get("format") or FORMAT)
    if fmt > WIRING_FORMAT:
        raise ValueError(f"Network model format {fmt} is newer than this simtool (format {WIRING_FORMAT}): update simtool")
    entries = []
    for e in d.get("entries") or []:
        if not isinstance(e, dict):
            continue
        e = dict(e)
        if e.get("check") is True and not e.get("status"):              # older «check: true» of REQ-SCH-054
            e["status"] = "check"
        e.pop("check", None)
        if not e.get("status"):
            e["status"] = "confirmed" if (e.get("learnt") or not generated) else "check"
        entries.append(e)
    extra = {k: v for k, v in d.items() if k not in ("format", "header", "entries")}
    header = {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in dict(d.get("header") or {}).items()}
    return {"format": FORMAT, "header": header, "entries": entries, "extra": extra}


def dump(model: dict) -> str:
    out = {"format": FORMAT, "header": model.get("header") or {}, **(model.get("extra") or {}),
           "entries": [dict(e) for e in model.get("entries") or []]}
    head = "# Network model of Schematics: internal connections and roles of the devices (format of REQ-SCH-056).\n"
    return head + yaml.safe_dump(out, allow_unicode=True, sort_keys=False, default_flow_style=None, width=110)


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def match_key(m: dict) -> tuple:
    m = m or {}
    if m.get("device"):
        return ("device", str(m["device"]), str(m.get("car") or ""))
    if m.get("reference"):
        return ("reference", str(m["reference"]).strip().upper())
    if m.get("type"):
        from .model import class_key
        return ("type", class_key(m["type"]))
    return ("?",)


def match_text(m: dict) -> str:
    m = m or {}
    if m.get("device"):
        return f"device {m['device']}" + (f" (car {m['car']})" if m.get("car") else "")
    if m.get("reference"):
        return f"part number {m['reference']}"
    if m.get("type"):
        return f"class {m['type']}"
    return "?"


def unconfirmed(e: dict | None) -> bool:
    return bool(e) and str(e.get("status") or "confirmed") == "check"


# ------------------------------------------------------------------ validation (REQ-SCH-059)
def validate(model: dict, ds: dict | None = None) -> dict:
    """Errors (not imported), warnings (imported) and counts of a model, against the loaded lists when given."""
    errors, warnings = [], []
    seen = {}
    pins_of_dev: dict[tuple, set] = defaultdict(set)
    pins_of_ref: dict[str, set] = defaultdict(set)
    refs_present = set()
    if ds:
        for (car, tag), dev in (ds.get("devices") or {}).items():
            if dev.get("reference"):
                refs_present.add(str(dev["reference"]).strip().upper())
        for w in ds.get("wires") or []:
            for end in (w.get("a"), w.get("b")):
                if not end:
                    continue
                car, tag, pin = end[0], end[1], str(end[2])
                pins_of_dev[(car, tag)].add(pin)
                dev = (ds.get("devices") or {}).get((car, tag)) or {}
                if dev.get("reference"):
                    pins_of_ref[str(dev["reference"]).strip().upper()].add(pin)
    for i, e in enumerate(model.get("entries") or [], start=1):
        where = f"entry {i} ({match_text(e.get('match'))})"
        m = e.get("match")
        if not isinstance(m, dict) or not (set(m) & {"device", "reference", "type"}):
            errors.append(f"entry {i}: «match» needs device (+ car), reference or type")
            continue
        bad = set(m) - MATCH_KEYS
        if bad:
            errors.append(f"{where}: unknown match key(s) {', '.join(sorted(bad))}")
        unknown = set(e) - ENTRY_KEYS
        if unknown:
            errors.append(f"{where}: unknown key(s) {', '.join(sorted(unknown))}")
        k = match_key(m)
        if k in seen:
            errors.append(f"{where}: same match as entry {seen[k]}")
        seen[k] = i
        if e.get("role") is not None and e["role"] not in ROLES:
            errors.append(f"{where}: unknown role «{e['role']}» ({', '.join(ROLES)})")
        if e.get("rule") is not None and e["rule"] not in RULES:
            errors.append(f"{where}: unknown rule «{e['rule']}» ({', '.join(RULES)})")
        if e.get("status") not in (None, "confirmed", "check"):
            errors.append(f"{where}: status must be confirmed or check")
        links = e.get("links") or []
        if not isinstance(links, list):
            errors.append(f"{where}: «links» must be a list of pin pairs")
            links = []
        for ln in links:
            if not isinstance(ln, dict) or "a" not in ln or "b" not in ln:
                errors.append(f"{where}: every link needs pins «a» and «b»")
                continue
            if ln.get("kind", "bridge") not in KINDS:
                errors.append(f"{where}: unknown link kind «{ln.get('kind')}» ({', '.join(KINDS)})")
            if ln.get("kind") == "resistor" and ln.get("R_ohm") in (None, ""):
                errors.append(f"{where}: a resistor link needs R_ohm")
            if ln.get("kind") == "diode":
                warnings.append(f"{where}: diodes are not modelled yet: the link is treated as a black box "
                                "and the polarity is not checked (REQ-SCH-066)")
        if e.get("role") == "pass" and not links and not e.get("rule") and not e.get("bridge_all"):
            errors.append(f"{where}: a pass-through role needs links, a rule or bridge_all")
        if e.get("bridge_all") and m.get("type"):
            errors.append(f"{where}: bridge_all is only for one device or one part number, never for a class")
        if ds:                                              # pins of the links must exist in the wire list
            if m.get("device"):
                have = pins_of_dev.get((str(m.get("car") or ""), str(m["device"])))
                if have is None and not m.get("car"):
                    have = set().union(*[p for (c, t), p in pins_of_dev.items() if t == str(m["device"])] or [set()])
                if not have:
                    warnings.append(f"{where}: no wire reaches this device in the loaded lists")
            elif m.get("reference"):
                ref = str(m["reference"]).strip().upper()
                have = pins_of_ref.get(ref)
                if ref not in refs_present:
                    warnings.append(f"{where}: no device with this part number in the loaded lists")
            else:
                have = None
            if have:
                for ln in links:
                    if isinstance(ln, dict):
                        miss = [p for p in (str(ln.get("a")), str(ln.get("b"))) if p not in have]
                        if miss:
                            errors.append(f"{where}: pin(s) {', '.join(miss)} appear in no wire of the loaded lists")
    counts = defaultdict(int)
    for e in model.get("entries") or []:
        m = e.get("match") or {}
        counts["device" if m.get("device") else "reference" if m.get("reference") else "type"] += 1
        counts[str(e.get("status") or "confirmed")] += 1
    return {"errors": errors, "warnings": warnings, "counts": dict(counts), "entries": len(model.get("entries") or [])}


# ------------------------------------------------------------------ merge (REQ-SCH-054, REQ-SCH-062)
def _content(e: dict) -> dict:
    return {k: v for k, v in e.items() if k not in ("status", "note", "source", "origin", "learnt")}


def merge(old: list[dict], new: list[dict], replace: bool = False) -> dict:
    """Preview and result of loading ``new`` over ``old``: per entry new / changed / unchanged / kept / removed. A
    confirmed entry is not set back to «check» by a merge unless its content differs."""
    by_old = {match_key(e.get("match")): e for e in old}
    rows, out, keys = [], [], set()
    for e in new:
        k = match_key(e.get("match"))
        keys.add(k)
        o = by_old.get(k)
        if o is None:
            rows.append({"match": match_text(e.get("match")), "change": "new", "status": e.get("status")})
            out.append(e)
        elif _content(o) == _content(e):
            keep = dict(e)
            if o.get("status") == "confirmed":
                keep["status"] = "confirmed"
            rows.append({"match": match_text(e.get("match")), "change": "unchanged", "status": keep.get("status")})
            out.append(keep)
        else:
            rows.append({"match": match_text(e.get("match")), "change": "changed", "status": e.get("status")})
            out.append(e)
    for k, o in by_old.items():
        if k in keys:
            continue
        if replace:
            rows.append({"match": match_text(o.get("match")), "change": "removed", "status": o.get("status")})
        else:
            rows.append({"match": match_text(o.get("match")), "change": "kept", "status": o.get("status")})
            out.append(o)
    n = defaultdict(int)
    for r in rows:
        n[r["change"]] += 1
    return {"rows": rows, "entries": out, "counts": dict(n)}


# ------------------------------------------------------------------ coverage (REQ-SCH-060, REQ-SCH-053)
def coverage(ds: dict, st: dict, lib: list[dict]) -> dict:
    """Devices, part numbers and wires covered by an entry of the model, by class; part numbers without entry ranked
    by devices and wires; entries that match no device. A device is undefined only with two or more wired pins and
    no entry (and no class rule)."""
    from .model import _calc_wires, class_key
    from .roles import library_match, role_of
    wired: dict[tuple, set] = defaultdict(set)
    wires_of: dict[tuple, int] = defaultdict(int)
    for w in _calc_wires(ds, st):
        for end in (w["a"], w["b"]):
            wired[(end[0], end[1])].add(end[2])
            wires_of[(end[0], end[1])] += 1
    devs = ds.get("devices") or {}
    used = set()
    by_class = defaultdict(lambda: {"devices": 0, "covered": 0, "wires": 0, "wires_covered": 0})
    undefined = defaultdict(lambda: {"devices": 0, "wires": 0, "type": "", "tags": []})
    n_cov = n_dev = w_cov = w_all = n_unconf = 0
    refs_all, refs_cov = set(), set()
    for key in sorted(set(wired) | set(devs)):
        dev = {**(devs.get(key) or {"tag": key[1], "type": "", "reference": ""}), "car": key[0], "tag": key[1]}
        e, scope = library_match(lib, dev)
        cls = class_key(dev.get("type")) or "(no class)"
        nw = wires_of.get(key, 0)
        ref = str(dev.get("reference") or "").strip()
        n_dev += 1
        w_all += nw
        by_class[cls]["devices"] += 1
        by_class[cls]["wires"] += nw
        if ref:
            refs_all.add(ref.upper())
        if e is not None:
            used.add(id(e))
            n_cov += 1
            w_cov += nw
            by_class[cls]["covered"] += 1
            by_class[cls]["wires_covered"] += nw
            if ref:
                refs_cov.add(ref.upper())
            if unconfirmed(e):
                n_unconf += 1
            continue
        if len(wired.get(key, ())) < 2:
            continue                                      # one wired pin: never undefined
        r = role_of(lib, dev)
        if r["role"] in ("load", "source", "blackbox", "ignore") or (r["role"] == "pass" and r["rule"]):
            continue                                      # a class rule decides it
        u = undefined[ref.upper() if ref else f"(no part number) {cls}"]
        u["devices"] += 1
        u["wires"] += nw
        u["type"] = dev.get("type") or ""
        u["reference"] = ref
        if len(u["tags"]) < 6:
            u["tags"].append(f"{key[0]}·{key[1]}")
        if not u.get("first"):
            u["first"], u["pins"] = f"{key[0]}·{key[1]}", sorted(wired.get(key, ()))
    obsolete = [match_text(e.get("match")) for e in lib if id(e) not in used and not (e.get("match") or {}).get("type")]
    und = sorted(({"key": k, **v} for k, v in undefined.items()), key=lambda x: (-x["devices"], -x["wires"], x["key"]))
    return {"devices": n_dev, "covered": n_cov, "share": n_cov / n_dev if n_dev else 0.0,
            "wires": w_all, "wires_covered": w_cov, "wires_share": w_cov / w_all if w_all else 0.0,
            "references": len(refs_all), "references_covered": len(refs_all & refs_cov),
            "unconfirmed_devices": n_unconf,
            "classes": sorted(({"class": k, **v} for k, v in by_class.items()), key=lambda x: -x["devices"]),
            "undefined": und, "obsolete": obsolete}


def review_rows(lib: list[dict], ds: dict) -> list[list]:
    """One row per entry for the review workbook (REQ-SCH-068): match, class, role, pins, status, note, source,
    devices and wires affected."""
    from .roles import library_match
    devs = ds.get("devices") or {}
    hits = defaultdict(lambda: [0, 0])
    wires_of = defaultdict(int)
    for w in ds.get("wires") or []:
        for end in (w.get("a"), w.get("b")):
            if end:
                wires_of[(end[0], end[1])] += 1
    for key, dev in devs.items():
        e, _ = library_match(lib, {**dev, "car": key[0], "tag": key[1]})
        if e is not None:
            hits[id(e)][0] += 1
            hits[id(e)][1] += wires_of.get(key, 0)
    rows = []
    for e in lib:
        m = e.get("match") or {}
        pins = "; ".join(f"{x.get('a')}–{x.get('b')}" + (f" {x.get('kind')}" if x.get("kind") not in (None, "bridge") else "")
                         for x in e.get("links") or [] if isinstance(x, dict))
        src = e.get("source") or {}
        rows.append([match_text(m), m.get("type") or "", e.get("role") or "", pins or (e.get("rule") or ("all pins" if e.get("bridge_all") else "")),
                     e.get("status") or "", e.get("note") or "", src.get("document") or "", src.get("page") or "",
                     hits[id(e)][0], hits[id(e)][1]])
    return rows


def entries_with_origin(user: list[dict], company: list[dict]) -> list[dict]:
    """User model over the company one (REQ-SCH-054 (4)): a company entry applies only where the user has none."""
    keys = {match_key(e.get("match")) for e in user}
    out = [{**e, "origin": "taught" if e.get("learnt") else e.get("origin") or "imported"} for e in user]
    out = [e for e in out if e["origin"] != "company"]
    out += [{**e, "origin": "company"} for e in company if match_key(e.get("match")) not in keys]
    return copy.deepcopy(out)


# ------------------------------------------------------------------ wiring model (REQ-SCH-069, Appendix B)
def wiring_parts(text: str) -> tuple[dict, list[dict], list[str]]:
    """A wiring model (format 2): (model of internal connections, per-car device and wire lists in the form of the
    list reader, problems found). Format 1 has no wiring: the lists are empty."""
    import yaml as _yaml
    from .lists import DEVICE_REQUIRED, WIRE_REQUIRED
    try:
        raw = _yaml.safe_load(text) or {}
    except _yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f" (line {mark.line + 1}, column {mark.column + 1})" if mark else ""
        raise ValueError(f"The wiring model is not valid YAML{where}: {getattr(exc, 'problem', exc)}") from None
    body = {k: v for k, v in (raw.items() if isinstance(raw, dict) else []) if k != "cars"}
    model = parse(_yaml.safe_dump(body or {"entries": []}, allow_unicode=True) if isinstance(raw, dict) else text, True)
    model["extra"].pop("cars", None)
    parts, problems = [], []
    if not isinstance(raw, dict):
        return model, parts, problems
    cars = raw.get("cars") or []
    if not isinstance(cars, list):
        raise ValueError("«cars» must be a list of cars, each with «letter», «devices» and «wires»")
    for c in cars:
        if not isinstance(c, dict) or not str(c.get("letter") or "").strip():
            problems.append("a car without «letter»")
            continue
        L = str(c["letter"]).strip().upper()
        for kind, req in (("devices", DEVICE_REQUIRED), ("wires", WIRE_REQUIRED)):
            rows = []
            seen = set()
            for i, r in enumerate(c.get(kind) or [], start=1):
                if not isinstance(r, dict):
                    problems.append(f"car {L}, {kind} item {i}: not a mapping")
                    continue
                row = {str(k).strip().upper(): ("" if v is None else str(v).strip()) for k, v in r.items()}
                miss = [k for k in req if not row.get(k)]
                if miss:
                    problems.append(f"car {L}, {kind[:-1]} {row.get('NAME') or i}: no {', '.join(miss)}")
                    continue
                if kind == "wires" and row["NAME"] in seen:
                    problems.append(f"car {L}: wire name {row['NAME']} repeated")
                seen.add(row["NAME"])
                row["_row"] = i
                rows.append(row)
            parts.append({"kind": kind, "name": f"wiring model · car {L} · {kind}", "car": L, "rows": rows,
                          "header": [], "revision": str((model["header"] or {}).get("lists_revision") or ""),
                          "report": {"rows": len(rows), "empty": [], "bad": [], "duplicates": [], "info": []}})
    # wire ends whose device is not listed (per car, as the lists would show it)
    listed = {(p["car"], r["NAME"]) for p in parts if p["kind"] == "devices" for r in p["rows"]}
    from .lists import car_of_zone
    unknown = set()
    for p in parts:
        if p["kind"] != "wires":
            continue
        for r in p["rows"]:
            for dev, zone in (("DEVICE ORIG", "ZONE LOC ORIG"), ("DEVICE DEST", "ZONE LOC DEST")):
                car = car_of_zone(r.get(zone, "")) or p["car"]
                if (car, r[dev]) not in listed and any(q["car"] == car and q["kind"] == "devices" for q in parts):
                    unknown.add(f"{car}·{r[dev]}")
    if unknown:
        problems.append(f"{len(unknown)} wire ends on devices that are not listed: "
                        + ", ".join(sorted(unknown)[:12]) + (" …" if len(unknown) > 12 else ""))
    return model, parts, problems


def dataset_of(parts: list[dict]) -> dict:
    """Devices and wires of the wiring model as the reader gives them, for validating the entries."""
    from .readers import build
    letters = sorted({p["car"] for p in parts}) or ["A"]
    return build(parts, letters)
