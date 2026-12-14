"""History of the changes of the project (REQ-GEN-063): every save adds, or updates for the saves of one working
session, an entry with the date, who made it and what changed, grouped by part of the project. The history is kept in
the project file (``history``), newest last."""
from __future__ import annotations

import datetime as _dt
import getpass
import json
import uuid

#: a working session: the saves of one user within this time of the start of its entry update that entry
SESSION_H = 4.0
#: entries kept in the file (the oldest go first)
MAX_ENTRIES = 400
#: lines kept for each group of an entry
MAX_LINES = 30

#: keys that never make a change worth listing: drawing positions, identifiers of the file, results
IGNORED = {"x", "y", "rot", "rotation", "w", "h", "label_dx", "label_dy", "points", "waypoints", "tags", "flip"}
SKIP_TOP = {"format", "format_version", "simtool_version", "history", "_migration_notes"}


def now() -> str:
    return _dt.datetime.now().isoformat(timespec="seconds")


def default_author() -> str:
    """The user name of Settings, otherwise the user of the computer."""
    try:
        from ..app.branding import user_name
        name = user_name()
        if name:
            return name
    except (OSError, ValueError):            # settings unreadable: the user of the computer
        pass
    try:
        return getpass.getuser()
    except Exception:
        return ""


# ------------------------------------------------------------------ what changed
def _key(item: dict, i: int) -> str:
    return str(item.get("name") or item.get("id") or i + 1)


def _flat(d, prefix: str = "") -> dict:
    out = {}
    if isinstance(d, dict):
        for k, v in d.items():
            if k in IGNORED:
                continue
            out.update(_flat(v, f"{prefix}.{k}" if prefix else str(k)))
    elif isinstance(d, list) and d and all(isinstance(x, dict) for x in d):
        for i, v in enumerate(d):
            out.update(_flat({kk: vv for kk, vv in v.items() if kk != "id"}, f"{prefix}[{_key(v, i)}]"))
    else:
        out[prefix] = json.dumps(d, ensure_ascii=False, sort_keys=True) if isinstance(d, (list, dict)) else d
    return out


def _v(x) -> str:
    if x is None or x == "":
        return "—"
    if isinstance(x, float):
        return f"{x:g}"
    s = str(x)
    return s if len(s) <= 48 else s[:45] + "…"


def _diff(a, b) -> list[str]:
    fa, fb = _flat(a), _flat(b)
    out = []
    for k in sorted(set(fa) | set(fb)):
        if fa.get(k) != fb.get(k):
            out.append(f"{k or 'value'}: {_v(fa.get(k))} → {_v(fb.get(k))}")
    return out


def _labelled(lines: list[str], labels: dict) -> list[str]:
    """«P_kW: 400 → 450» → «Rated power (kW): 400 → 450» with the labels of the fields."""
    out = []
    for x in lines:
        k, sep, rest = x.partition(": ")
        out.append(f"{labels[k]}: {rest}" if sep and k in labels else x)
    return out


def _labels(kind: str, item: dict | None = None) -> dict:
    try:
        if kind == "component":
            from .library import ARCHITECTURE
            t = next((t for t in ARCHITECTURE if t.get("type") == (item or {}).get("type")), None)
            return {p["key"]: p["label"] + (f" ({p['unit']})" if p.get("unit") else "") for p in (t or {}).get("params") or []}
        if kind == "case":
            from ..performance.run import CASE_FIELDS
            return dict(CASE_FIELDS)
        if kind == "requirement":
            from ..performance.static import FIELD_LABELS
            return {**FIELD_LABELS, "limit": "Required value"}
    except (ImportError, KeyError, TypeError):
        pass
    return {}


_VEHICLE = {"name": "Vehicle name", "davis.A_kN": "Running resistance A (kN)", "davis.B_kN_per_kmh": "Running resistance B (kN/(km/h))",
            "davis.C_kN_per_kmh2": "Running resistance C (kN/(km/h)²)",
            "running_resistance.formula": "Running resistance formula", "running_resistance.extended.C_kN": "Running resistance (extended) C (kN)",
            "running_resistance.extended.C0": "Running resistance (extended) C0", "running_resistance.extended.C1_per_kmh": "Running resistance (extended) C1 (1/(km/h))",
            "running_resistance.extended.C2_kN_per_kmh2": "Running resistance (extended) C2 (kN/(km/h)²)",
            "running_resistance.extended.C3_per_kmh2": "Running resistance (extended) C3 (1/(km/h)²)",
            "running_resistance.extended.vo_kmh": "Running resistance (extended) head wind v0 (km/h)",
            "running_resistance.extended.Kb_m": "Running resistance (extended) Kb (m)", "running_resistance.extended.curve": "Running resistance (extended) curve term", "adhesion.traction": "Traction adhesion",
            "adhesion.brake": "Braking adhesion", "adhesion.mass": "Adhesion calculated on", "towed_davis.A_N_per_kN": "Towed load: resistance A (N/kN)",
            "towed_davis.B_N_per_kN_per_kmh": "Towed load: resistance B (N/kN per km/h)",
            "towed_davis.C_N_per_kN_per_kmh2": "Towed load: resistance C (N/kN per (km/h)²)", "load_cases": "Load cases"}


def _vehicle_lines(lines: list[str]) -> list[str]:
    out = []
    for x in _labelled(lines, _VEHICLE):
        k, sep, rest = x.partition(": ")
        parts = k.split(".")
        if sep and parts[0] == "axles" and len(parts) == 4 and parts[2] == "mass_t":
            x = f"Mass of axle {parts[1]} in {parts[3]} (t): {rest}"
        elif sep and parts[0] == "axles" and len(parts) == 3 and parts[2] == "rotating_mass_t":
            x = f"Dynamic mass of axle {parts[1]} (t): {rest}"
        out.append(x)
    return out


def _by_item(old: list, new: list, label: str, what: str, show_id: bool = True, kind: str = "") -> list[dict]:
    """Groups for a list of named items (components, cases, requirements…): added, removed and changed ones."""
    old = [x for x in old or [] if isinstance(x, dict)]
    new = [x for x in new or [] if isinstance(x, dict)]
    ko = {str(x.get("id") or _key(x, i)): x for i, x in enumerate(old)}
    kn = {str(x.get("id") or _key(x, i)): x for i, x in enumerate(new)}
    name = lambda x, k: str(x.get("name") or k) if not show_id or not x.get("id") or x.get("name") in (None, "", x.get("id")) \
        else f"{x.get('id')} · {x.get('name')}"
    out = []
    added = [name(kn[k], k) for k in kn if k not in ko]
    removed = [name(ko[k], k) for k in ko if k not in kn]
    if added:
        out.append({"group": f"{label}: added", "items": added})
    if removed:
        out.append({"group": f"{label}: removed", "items": removed})
    for k in kn:
        if k in ko:
            d = _labelled([x[7:] if x.startswith("params.") else x for x in _diff(ko[k], kn[k])], _labels(kind, kn[k]))
            if d:
                out.append({"group": f"{what} {name(kn[k], k)}", "items": d})
    return out


def changes(base: dict | None, cur: dict) -> list[dict]:
    """What changed from ``base`` to ``cur``, grouped by part of the project: [{group, items: [text]}]."""
    if base is None:
        return [{"group": "Project created", "items": []}]
    out = []
    g = lambda grp, items: out.append({"group": grp, "items": items}) if items else None
    g("Project", _diff(base.get("project"), cur.get("project")))
    bv, cv = dict(base.get("vehicle") or {}), dict(cur.get("vehicle") or {})
    bm, cm = bv.pop("modes", None), cv.pop("modes", None)
    bs, cs = bv.pop("energy_strategies", None), cv.pop("energy_strategies", None)
    g("Vehicle", _vehicle_lines(_diff(bv, cv)))
    out += _by_item(bm, cm, "Modes", "Mode")
    out += _by_item(bs, cs, "Energy strategies", "Energy strategy")
    ba, ca = base.get("architecture") or {}, cur.get("architecture") or {}
    out += _by_item(ba.get("nodes"), ca.get("nodes"), "Components", "Component", show_id=False, kind="component")
    bl = {l.get("id"): l for l in ba.get("links") or [] if isinstance(l, dict)}
    cl = {l.get("id"): l for l in ca.get("links") or [] if isinstance(l, dict)}
    ends = lambda l: f"{(l.get('from') or {}).get('node')} → {(l.get('to') or {}).get('node')}"
    links = [f"added: {ends(cl[k])}" for k in cl if k not in bl] + [f"removed: {ends(bl[k])}" for k in bl if k not in cl]
    links += [f"{ends(cl[k])}: {x}" for k in cl if k in bl for x in _diff(bl[k], cl[k])]
    g("Connections and cables", links)
    rest = lambda d: {k: v for k, v in (d or {}).items() if k not in ("nodes", "links")}
    g("Power architecture settings", _diff(rest(ba), rest(ca)))
    bp, cp = base.get("performance") or {}, cur.get("performance") or {}
    out += _by_item(bp.get("requirements"), cp.get("requirements"), "Static requirements", "Static requirement", kind="requirement")
    out += _by_item(bp.get("cases"), cp.get("cases"), "Simulation cases", "Case", kind="case")
    bt = {t.get("id"): t for t in bp.get("tracks") or [] if isinstance(t, dict)}
    ct = {t.get("id"): t for t in cp.get("tracks") or [] if isinstance(t, dict)}
    tr = [f"added: {ct[k].get('name') or k}" for k in ct if k not in bt] + \
         [f"removed: {bt[k].get('name') or k}" for k in bt if k not in ct]
    for k in ct:
        if k in bt and json.dumps(bt[k], sort_keys=True, default=str) != json.dumps(ct[k], sort_keys=True, default=str):
            parts = [p for p in ("stops", "speed_limits", "gradients", "curves", "no_catenary", "settings", "name")
                     if json.dumps(bt[k].get(p), sort_keys=True, default=str) != json.dumps(ct[k].get(p), sort_keys=True, default=str)]
            tr.append(f"{ct[k].get('name') or k}: {', '.join(p.replace('_', ' ') for p in parts) or 'data'} changed")
    g("Routes", tr)
    other = lambda d: {k: v for k, v in (d or {}).items() if k not in ("requirements", "cases", "tracks", "revisions")}
    g("Performance settings", _diff(other(bp), other(cp)))
    for key, label in (("thermal", "Thermal"), ("auxiliaries", "Auxiliaries"), ("harmonics", "Harmonics"), ("emc", "EMC"),
                       ("battery", "Battery balance"), ("schematics", "Schematics")):
        d = _diff(base.get(key), cur.get(key))
        if d:
            g(label, d)
    known = {"project", "vehicle", "architecture", "performance", "thermal", "auxiliaries", "harmonics", "emc", "battery", "schematics"}
    for key in sorted((set(base) | set(cur)) - known - SKIP_TOP):
        g(key.replace("_", " ").capitalize(), _diff(base.get(key), cur.get(key)))
    for x in out:
        if len(x["items"]) > MAX_LINES:
            x["items"] = x["items"][:MAX_LINES] + [f"… and {len(x['items']) - MAX_LINES} more"]
    return out


def summary(ch: list[dict]) -> str:
    """One line, e.g. «Component Motor 1 (2); Simulation cases: added (1); Routes»."""
    parts = []
    for x in ch:
        n = len([i for i in x["items"] if not i.startswith("… and")])
        parts.append(f"{x['group']}" + (f" ({n})" if n > 1 else ""))
    s = "; ".join(parts)
    return s if len(s) <= 180 else s[:177] + "…"


# ------------------------------------------------------------------ entries
def _age_h(entry: dict, t: str) -> float:
    try:
        return (_dt.datetime.fromisoformat(t) - _dt.datetime.fromisoformat(entry.get("started") or entry["date"])).total_seconds() / 3600
    except (KeyError, ValueError, TypeError):
        return 1e9


def record(project: dict, base: dict | None, session: str | None = None, author: str | None = None,
           when: str | None = None, saved: dict | None | bool = False) -> tuple[list[dict], str | None]:
    """The history of ``project`` after a save, and the id of the entry this save belongs to.

    ``base`` is the project as it was when the entry of this working ``session`` started (the file before the first
    save of the session); the entry lists every change from ``base`` to ``project``. A save of the same session
    within ``SESSION_H`` hours updates that entry; otherwise a new entry starts, listing the changes from ``saved``
    (the project as last saved; ``False`` = the same as ``base``). Nothing changed → no entry."""
    hist = [dict(e) for e in project.get("history") or [] if isinstance(e, dict)]
    when = when or now()
    author = default_author() if author is None else author
    last = hist[-1] if hist else None
    same = bool(session and last and last.get("id") == session and last.get("author") == author and _age_h(last, when) < SESSION_H)
    ch = changes(base if same or saved is False else saved, project)
    if not ch:
        if same:                                     # back to how it was: the entry of this session goes
            hist.pop()
        return hist[-MAX_ENTRIES:], (session if same else None)
    entry = {"id": session if same else uuid.uuid4().hex[:12], "date": when, "started": (last or {}).get("started") if same else when,
             "author": author, "summary": summary(ch), "changes": ch}
    if same and last.get("note"):
        entry["note"] = last["note"]
    if same:
        hist[-1] = entry
    else:
        hist.append(entry)
    return hist[-MAX_ENTRIES:], entry["id"]


def timeline(project: dict) -> list[dict]:
    """Entries of the history and revisions of the simulation report together, newest first (REQ-GEN-063)."""
    out = [{"kind": "change", **e} for e in project.get("history") or [] if isinstance(e, dict)]
    for r in (project.get("performance") or {}).get("revisions") or []:
        out.append({"kind": "revision", "date": str(r.get("date") or ""), "code": r.get("code"),
                    "description": r.get("description") or "", "summary": r.get("summary") or ""})
    return sorted(out, key=lambda e: _sortable(e.get("date")), reverse=True)


def _sortable(d) -> str:
    """Dates as ISO text; revisions may be stored as «2026-12-08 11:32»."""
    s = str(d or "")
    return s.replace(" ", "T")
