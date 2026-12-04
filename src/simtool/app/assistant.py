"""Tools of the Claude bridge, run inside the application on the project it has open (REQ-AST-003…005).

Each tool reads the shared project (``live.LIVE``), calls the same functions as the pages of the application and
returns plain JSON: no figures, and long numeric series reduced to a short summary so that the answers stay small.
The bridge (``simtool.mcp``) only forwards Claude's calls to the routes ``/api/bridge/<tool>``.
"""
from __future__ import annotations

import json
import re

from . import api
from .live import LIVE, Conflict

MAX_CHARS = 60_000      # larger answers are refused with a hint to ask for a smaller part
MAX_SERIES = 40         # numeric lists longer than this are summarised
_DROP = re.compile(r"(svg|png|figure|figures|figs)$", re.I)


def _lean(obj):
    """Copy without figures and with long numeric series summarised."""
    if isinstance(obj, dict):
        return {k: _lean(v) for k, v in obj.items() if not _DROP.search(str(k))}
    if isinstance(obj, list):
        if len(obj) > MAX_SERIES and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in obj):
            return {"series_length": len(obj), "min": min(obj), "max": max(obj), "first": obj[0], "last": obj[-1]}
        return [_lean(x) for x in obj]
    return obj


def _sized(out: dict, what: str) -> dict:
    n = len(json.dumps(out, default=str))
    if n > MAX_CHARS:
        raise api.UserError(f"The {what} is too large to return at once ({n} characters). Ask for a smaller part "
                            "(a deeper path, a single case, a single mode and load case).")
    return out


_TOKEN = re.compile(r"""\["([^"]*)"\]|\['([^']*)'\]|\[(-?\d+)\]|([^.\[\]]+)""")


def _steps(path: str) -> list:
    """'a.b[0]["1.1.1"].c' → ['a', 'b', 0, '1.1.1', 'c']; keys with dots go in quotes and brackets."""
    steps = []
    for dq, sq, idx, bare in _TOKEN.findall((path or "").strip()):
        steps.append(int(idx) if idx else (dq or sq or bare.strip()))
    return steps


def _key(obj, s):
    """The key or index that step ``s`` means in ``obj`` (a bare number indexes a list; dict keys are text)."""
    if isinstance(obj, list) and isinstance(s, str) and re.fullmatch(r"-?\d+", s):
        return int(s)
    if isinstance(obj, dict) and isinstance(s, int) and s not in obj and str(s) in obj:
        return str(s)
    return s


def _walk(obj, steps, path):
    for s in steps:
        try:
            obj = obj[_key(obj, s)]
        except (KeyError, IndexError, TypeError):
            raise api.UserError(f"«{path}» does not exist in the project") from None
    return obj


def _assign(obj, steps, value, path):
    if not steps:
        raise api.UserError("A path is needed to change a value")
    parent = obj
    for s in steps[:-1]:
        k = _key(parent, s)
        if isinstance(parent, dict) and k not in parent:
            parent[k] = {}
        try:
            parent = parent[k]
        except (KeyError, IndexError, TypeError):
            raise api.UserError(f"«{path}» does not exist in the project") from None
    last = _key(parent, steps[-1])
    if isinstance(parent, list):
        if not isinstance(last, int) or not -len(parent) <= last <= len(parent):
            raise api.UserError(f"«{path}»: index out of range (the list has {len(parent)} items)")
        if last == len(parent):
            parent.append(value)            # one past the end appends
            return None
        old, parent[last] = parent[last], value
        return old
    if not isinstance(parent, dict):
        raise api.UserError(f"«{path}»: the parent is not an object")
    old = parent.get(last)
    parent[last] = value
    return old


def _build_errors(p: dict) -> list[str]:
    """Why the vehicle would not build: architecture errors and the capability of every load case."""
    errors = list(api.vehicle_info(api.json_copy(p))["errors"])
    for load in (p.get("vehicle") or {}).get("load_cases") or []:
        try:
            api.capability(api.json_copy(p), load)
        except (ValueError, KeyError, TypeError) as exc:
            errors.append(f"{load}: {exc}")
    return errors


# ------------------------------------------------------------------ tools
def project_summary() -> dict:
    rev, p = LIVE.get()
    perf = p.get("performance") or {}
    aux = p.get("auxiliaries") or {}
    veh = api.vehicle_info(p)
    return {
        "revision": rev,
        "project": p.get("project"),
        "format_version": p.get("format_version"),
        "sections": [k for k in p if not str(k).startswith("_") and k not in ("format_version", "simtool_version")],
        "vehicle": {"cars": veh["car_names"], "axles": len(veh["axles"]), "masses": veh["masses"],
                    "motors": [{"name": m["name"], "axle": m["axle"], "inverter": m["inverter"]} for m in veh["motors"]],
                    "load_cases": (p.get("vehicle") or {}).get("load_cases"), "errors": veh["errors"]},
        "performance": {"cases": [{"id": c.get("id"), "name": c.get("name"), "track": c.get("track"),
                                   "load": c.get("load"), "mode": c.get("mode")} for c in perf.get("cases") or []],
                        "tracks": [t.get("id") for t in perf.get("tracks") or [] if isinstance(t, dict)]},
        "auxiliaries": {"modes": [m.get("id") for m in aux.get("modes") or []],
                        "cases": [c.get("id") for c in aux.get("cases") or []]},
        "hint": "Paths use dots, [index] for lists and [\"key\"] for keys with dots, e.g. "
                "'performance.cases[0].load' or 'vehicle.axles[\"1.1.1\"].mass_t'.",
    }


def get_value(path: str = "") -> dict:
    rev, p = LIVE.get()
    value = _walk(p, _steps(path), path)
    return _sized({"revision": rev, "path": path, "value": _lean(value)}, f"value at «{path or 'project'}»")


def set_values(changes: list, summary: str, base_revision: int) -> dict:
    if not changes:
        raise api.UserError("No changes given")
    for ch in changes:
        steps = _steps(ch.get("path", "")) if isinstance(ch, dict) else []
        if len(steps) == 1 and not isinstance(ch.get("value"), dict) and steps[0] not in ("format_version",):
            raise api.UserError(f"«{ch['path']}» is a whole section of the project: change values inside it")
    if not str(summary or "").strip():
        raise api.UserError("A short description of the change is needed; the user sees it in simtool")
    rev, p = LIVE.get()
    if base_revision != rev:
        raise Conflict(f"The project changed in simtool since revision {base_revision} (now {rev}). "
                       "Read it again and repeat the change on the current project.")
    before_errors = set(_build_errors(p))
    done = []
    for ch in changes:
        if not isinstance(ch, dict) or "path" not in ch or "value" not in ch:
            raise api.UserError("Each change needs «path» and «value»")
        old = _assign(p, _steps(ch["path"]), ch["value"], ch["path"])
        done.append({"path": ch["path"], "old": _lean(old), "new": _lean(ch["value"])})
    # the same loading and migration as a project file (REQ-AST-005)
    checked = api.open_project(api.dump_yaml(p))["project"]
    new_errors = [e for e in _build_errors(checked) if e not in before_errors]
    if new_errors:
        raise api.UserError("Change refused, the vehicle would not build: " + "; ".join(new_errors))
    new_rev = LIVE.set_from_claude(checked, base_revision, str(summary).strip())
    return {"revision": new_rev, "changes": done,
            "note": "Applied in simtool. The user sees the change and can undo it."}


def vehicle() -> dict:
    rev, p = LIVE.get()
    out = api.vehicle_info(p)
    out.pop("components", None)
    return {"revision": rev, **_lean(out)}


def performance_run(case_ids: list | None = None) -> dict:
    rev, p = LIVE.get()
    out = api.perf_run(p, case_ids or None)
    cases = []
    for c in out.get("cases") or []:
        c = dict(c)
        sections = c.pop("sections", None) or []
        c["sections"] = len(sections)
        cases.append(c)
    return _sized({"revision": rev, "cases": _lean(cases),
                   "units": "Names end with their unit (_s, _m, _kmh, _kWh, _kW, _A, _kN, _t).",
                   "hint": "performance_case gives the stops, sections and series of one case."}, "result")


def performance_case(case_id: str) -> dict:
    rev, p = LIVE.get()
    d = api.perf_case(p, case_id)["detail"]
    d.pop("stops", None)
    return _sized({"revision": rev, **_lean(d)}, "case detail")


def auxiliary_balance(mode: str | None = None, case: str | None = None) -> dict:
    rev, p = LIVE.get()
    out = api.aux_info(p, mode, case)
    keep = {k: out[k] for k in ("mode", "case", "evaluation", "summary", "warnings")}
    return _sized({"revision": rev, **_lean(keep)}, "auxiliary balance")


TOOLS = {
    "project_summary": project_summary,
    "get_value": get_value,
    "set_values": set_values,
    "vehicle": vehicle,
    "performance_run": performance_run,
    "performance_case": performance_case,
    "auxiliary_balance": auxiliary_balance,
}


def call(name: str, args: dict) -> dict:
    fn = TOOLS.get(name)
    if fn is None:
        raise api.UserError(f"Unknown tool {name}")
    try:
        return fn(**(args or {}))
    except TypeError as exc:
        raise api.UserError(f"Wrong arguments for {name}: {exc}") from None
