"""Schematics module (REQ-SCH-001…044): wiring network of the vehicle from the device and wire lists of every car.

0.2: import of the Excel lists, import report, revisions, validation, low-voltage DC network with sources, loads and
scenarios, path from a device to its source, tables and rankings, Excel export.
0.3: reader separated from the rest (dataset), network view, corrections, cable type library, all contacts closed,
pins proposed for sources and loads, warnings grouped and acknowledged, changes between revisions, example project.
"""
from __future__ import annotations

import datetime as _dt

from . import changes, example, lists, store
from .model import (build, cable_lookup, defaults, device_pins, effective, load_path, settings, solve,
                    validate)

_DS: dict[tuple, dict] = {}


def upload(raw: bytes, name: str) -> dict:
    """One workbook: parsed, stored in the user folder, summarised (no rows are sent back)."""
    parsed = lists.read(raw, name)
    h = store.put(raw, parsed)
    return {"hash": h, "name": name, "kind": parsed["kind"], "rows": len(parsed["rows"]), "car": parsed["car"],
            "cars_seen": parsed["cars_seen"], "revision": parsed["revision"], "report": parsed["report"]}


def _load(files: list[dict], letters: list[str]) -> dict:
    loaded, missing = [], []
    for f in files:
        p = store.get(f["hash"])
        if p is None:
            missing.append(f["name"])
        else:
            loaded.append({**p, "car": f["car"], "name": f["name"]})
    if missing:
        raise ValueError("The imported lists are not on this computer: import them again (" + ", ".join(missing) + ")")
    return build(loaded, letters)


def _letters(project: dict) -> list[str]:
    return [c.get("letter") for c in ((project.get("vehicle") or {}).get("layout") or {}).get("cars") or []]


def add_revision(project: dict, files: list[dict], label: str) -> dict:
    """A new revision from the uploaded files ({hash, car}); cars not in the files keep their current lists
    (cars can be imported one at a time, REQ-SCH-028). The changes against the previous revision and the corrections
    discarded are stored with it (REQ-SCH-019, 039). Returns the updated ``schematics`` section."""
    sch = {**defaults(), **(project.get("schematics") or {})}
    letters = _letters(project)
    new = []
    for f in files:
        p = store.get(f.get("hash", ""))
        if p is None:
            raise ValueError(f"The file «{f.get('name')}» is no longer loaded: import it again")
        car = str(f.get("car") or p["car"] or "").upper()
        if car not in letters:
            raise ValueError(f"«{p['name']}»: choose its car (letters of the vehicle layout: {', '.join(letters)})")
        new.append({"name": p["name"], "hash": f["hash"], "kind": p["kind"], "car": car})
    if not new:
        raise ValueError("No file to import")
    prev = (sch["revisions"][-1]["files"] if sch["revisions"] else [])
    replaced = {(f["car"], f["kind"]) for f in new}
    keep = [f for f in prev if (f["car"], f["kind"]) not in replaced]
    cars = sorted({f["car"] for f in new})
    try:
        old_ds = _load(prev, letters) if prev else None
    except ValueError:
        old_ds = None
    new_ds = _load(keep + new, letters)
    ch = changes.diff(old_ds, new_ds, cars)
    kept, gone = changes.prune_corrections(sch.get("corrections") or [], new_ds, cars)
    rev = {"id": f"R{len(sch['revisions']) + 1}", "label": label or new[0]["name"],
           "date": _dt.datetime.now().strftime("%Y-%m-%d %H:%M"), "files": keep + new, "cars": cars,
           "previous": sch["revisions"][-1]["label"] if sch["revisions"] else None,
           "changes": ch, "discarded": gone}
    sch["revisions"] = (sch["revisions"] + [rev])[-2:]           # the current one and the previous one (SCH-008)
    sch["corrections"] = kept
    return sch


def dataset(project: dict) -> dict | None:
    """The joined dataset of the current revision, as read (no corrections); None when there are no lists yet."""
    sch = settings(project)
    if not sch["revisions"]:
        return None
    files = sch["revisions"][-1]["files"]
    letters = _letters(project)
    key = (tuple((f["hash"], f["car"]) for f in files), tuple(letters))
    if key not in _DS:
        ds = _load(files, letters)
        _DS.clear()
        _DS[key] = ds
    return _DS[key]


def user_cable_types() -> list[dict]:
    from ..vehicle.cables import library
    return library()


def current(project: dict) -> dict | None:
    """The dataset with the corrections and the cable type library applied: what every view and calculation uses."""
    ds = dataset(project)
    if ds is None:
        return None
    st = settings(project)
    return effective(ds, st, cable_lookup(st, user_cable_types()))


def coverage(project: dict, ds: dict | None) -> dict:
    """Project phase and coverage (REQ-SCH-002)."""
    letters = [c.get("letter") for c in ((project.get("vehicle") or {}).get("layout") or {}).get("cars") or []]
    sch = settings(project)
    if ds is None:
        return {"phase": "early phase (no schematics)", "cars": [], "cars_total": len(letters), "revision": None}
    cars = ds["cars"]
    rev = sch["revisions"][-1]
    return {"phase": "final (all cars)" if set(letters) <= set(cars) else "design (partial)", "cars": cars,
            "cars_total": len(letters), "revision": rev["label"], "date": rev["date"],
            "devices": len(ds["devices"]), "wires": len(ds["wires"])}


def acknowledged(st: dict, validation: list[dict]) -> list[dict]:
    """Marks the acknowledged items (REQ-SCH-034): by item (kind + car + ref + signature of its data) or by kind."""
    acks = st.get("acknowledged") or []
    by_item = {(a.get("kind"), a.get("car", ""), a.get("ref", ""), a.get("sig")): a for a in acks if a.get("ref") is not None}
    by_kind = {a.get("kind"): a for a in acks if a.get("all")}
    for v in validation:
        a = by_kind.get(v["kind"]) or by_item.get((v["kind"], v.get("car", ""), v.get("ref", ""), v["sig"]))
        v["ack"] = {"note": a.get("note", ""), "date": a.get("date", ""), "all": bool(a.get("all"))} if a else None
    return validation


def scenario(project: dict, sid: str | None) -> dict:
    sc = settings(project)["scenarios"]
    return next((s for s in sc if s.get("id") == sid), sc[0] if sc else {"id": "nom", "name": "Nominal"})
