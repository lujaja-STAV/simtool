"""Revisions of the simulation report (REQ-PERF-048): codes, snapshots, changes between revisions and the files of
every revision (report PDF, motor cycles and results Excel) in a folder next to the project file."""
from __future__ import annotations

import datetime as _dt
import json
from pathlib import Path

FIRST = "--"


# ------------------------------------------------------------------ codes
def _letters(n: int) -> str:
    """0 → A, 25 → Z, 26 → AA, 27 → AB …"""
    s = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def code_index(code: str) -> int:
    """Order of a code: «--» = 0, «A0» = 1, «B0» = 2, …, «Z0» = 26, «AA0» = 27 …"""
    if code == FIRST:
        return 0
    letters = code[:-1] if code.endswith("0") else code
    n = 0
    for ch in letters:
        n = n * 26 + (ord(ch.upper()) - 64)
    return n


def code_of(index: int) -> str:
    return FIRST if index == 0 else _letters(index - 1) + "0"


def next_code(existing: list[str]) -> str:
    """The code after the highest existing one (a deleted latest revision frees its code)."""
    return code_of(max((code_index(c) for c in existing), default=-1) + 1)


# ------------------------------------------------------------------ snapshot and changes
KEY_RESULTS = {"time_running_s": ("Running time", "s"), "time_total_s": ("Total time", "s"),
               "E_line_net_kWh": ("Net line energy", "kWh"), "I_line_max_A": ("Maximum line current", "A"),
               "v_max_kmh": ("Maximum speed", "km/h"), "late_sections": ("Late sections", "")}


def snapshot(project: dict, results: list[dict], thermal_max: dict | None = None) -> dict:
    """Inputs and key results of a revision: enough to list what changed against another revision."""
    perf = project.get("performance") or {}
    ids = [r["case"]["id"] for r in results]
    cases = {c.get("id"): {k: v for k, v in c.items() if k != "id"} for c in perf.get("cases") or [] if c.get("id") in ids}
    veh = dict(project.get("vehicle") or {})
    modes = veh.pop("modes", None)
    veh.pop("livery", None)                               # REQ-VEH-090: the colours of the 3D view are not an input
    arch = {n.get("name") or n.get("id"): n.get("params") or {} for n in (project.get("architecture") or {}).get("nodes") or []}
    routes = {}
    for t in perf.get("tracks") or []:
        routes[t.get("name") or t.get("id")] = {
            "stations": [[s[1], s[2], s[0], s[3], s[4]] for s in t.get("stops") or []],
            "speed limits": t.get("speed_limits"), "gradients": t.get("gradients")}
    res = {}
    for r in results:
        if "error" in r:
            res[r["case"]["id"]] = {"error": r["error"]}
            continue
        s = r.get("summary") or {}
        res[r["case"]["id"]] = {k: (round(float(s[k]), 3) if isinstance(s.get(k), (int, float)) else s.get(k)) for k in KEY_RESULTS}
        if thermal_max and r["case"]["id"] in thermal_max:
            res[r["case"]["id"]].update(thermal_max[r["case"]["id"]])
    snap = {"cases": cases, "order": ids, "vehicle": veh, "modes": modes, "architecture": arch, "routes": routes,
            "static requirements": perf.get("requirements") or [], "results": res}
    return json.loads(json.dumps(snap, ensure_ascii=False, default=str))      # as stored: comparable with a loaded one


def _flat(d, prefix="") -> dict:
    out = {}
    if isinstance(d, dict):
        for k, v in d.items():
            out.update(_flat(v, f"{prefix}.{k}" if prefix else str(k)))
    elif isinstance(d, list) and d and all(isinstance(x, dict) for x in d):
        for i, v in enumerate(d):
            key = v.get("id") or v.get("name") or str(i + 1)
            out.update(_flat({kk: vv for kk, vv in v.items() if kk not in ("id",)}, f"{prefix}[{key}]"))
    else:
        out[prefix] = json.dumps(d, ensure_ascii=False, sort_keys=True) if isinstance(d, (list, dict)) else d
    return out


def _v(x) -> str:
    if x is None or x == "":
        return "—"
    if isinstance(x, float):
        return f"{x:g}"
    s = str(x)
    return s if len(s) <= 60 else s[:57] + "…"


def _diff(a: dict, b: dict, max_lines: int = 40) -> list[str]:
    fa, fb = _flat(a), _flat(b)
    out = []
    for k in sorted(set(fa) | set(fb)):
        if fa.get(k) != fb.get(k):
            out.append(f"{k}: {_v(fa.get(k))} → {_v(fb.get(k))}")
    if len(out) > max_lines:
        out = out[:max_lines] + [f"… and {len(out) - max_lines} more"]
    return out


def changes(prev: dict | None, cur: dict) -> list[dict]:
    """What changed from the previous revision to this one, grouped: [{group, items: [text]}]."""
    if prev is None:
        return [{"group": "First issue", "items": []}]
    out = []
    pc, cc = prev.get("cases") or {}, cur.get("cases") or {}
    added, removed = [c for c in cc if c not in pc], [c for c in pc if c not in cc]
    if added:
        out.append({"group": "Cases added", "items": [f"{c} · {cc[c].get('name') or ''}".strip(" ·") for c in added]})
    if removed:
        out.append({"group": "Cases removed", "items": [f"{c} · {pc[c].get('name') or ''}".strip(" ·") for c in removed]})
    for c in cc:
        if c in pc:
            d = _diff(pc[c], cc[c])
            if d:
                out.append({"group": f"Case {c} modified", "items": d})
    for key, label in (("vehicle", "Vehicle"), ("modes", "Modes"), ("architecture", "Components of the power architecture"),
                       ("routes", "Routes"), ("static requirements", "Static requirements")):
        d = _diff(prev.get(key), cur.get(key))
        if d:
            out.append({"group": label, "items": d})
    pr, cr = prev.get("results") or {}, cur.get("results") or {}
    for c in cr:
        if c in pr:
            items = []
            for k in sorted(set(pr[c]) | set(cr[c])):
                a, b = pr[c].get(k), cr[c].get(k)
                if a != b:
                    lab, unit = KEY_RESULTS.get(k, (k, ""))
                    delta = f" (Δ {b - a:+g}{(' ' + unit) if unit else ''})" if isinstance(a, (int, float)) and isinstance(b, (int, float)) else ""
                    items.append(f"{lab}: {_v(a)} → {_v(b)}{delta}")
            if items:
                out.append({"group": f"Results of {c}", "items": items})
    return out or [{"group": "No change", "items": ["Same inputs and results as the previous revision."]}]


def summary(ch: list[dict]) -> str:
    """One line of a revision's changes, e.g. «2 cases added; case C-03 modified (1); results of C-01 changed»."""
    parts = []
    for g in ch:
        grp = g["group"]
        if grp in ("First issue", "No change"):
            return grp
        if grp in ("Cases added", "Cases removed"):
            parts.append(f"{len(g['items'])} {grp.lower()}")
        elif grp.startswith("Case "):
            parts.append(f"{grp.replace(' modified', '')}: " + "; ".join(i.split(":")[0] for i in g["items"][:2])
                         + (" …" if len(g["items"]) > 2 else ""))
        elif grp.startswith("Results of"):
            parts.append(grp.replace("Results of", "results of") + " changed")
        else:
            parts.append(f"{grp.lower()} changed ({len(g['items'])})")
    s = "; ".join(parts)
    return s if len(s) <= 160 else s[:157] + "…"


# ------------------------------------------------------------------ folder of the revisions
def folder(project_path: str | None) -> Path:
    """Folder of the revisions: next to the project file when its path is known; otherwise (``project_path`` is
    ``"user:<file name>"``, the browser gives no path, REQ-PERF-050) in the user folder."""
    if not project_path:
        raise ValueError("Save the project first: the revisions of the report are kept with the project file")
    if str(project_path).startswith("user:"):
        from ..app.branding import user_dir
        name = Path(str(project_path)[5:] or "project").stem
        safe = "".join(ch if ch.isalnum() or ch in "-_ ." else "_" for ch in name).strip() or "project"
        return user_dir() / "report_revisions" / safe
    p = Path(project_path)
    return p.with_name(f"{p.stem}_revisions")


FILES = {"pdf": "SimulationReport_{}.pdf", "cycles": "MotorCycles_{}.xlsx", "results": "SimulationResults_{}.xlsx",
         "snapshot": "Revision_{}.json"}


def file_name(kind: str, code: str) -> str:
    return FILES[kind].format(code)


def rev_dir(project_path: str, code: str) -> Path:
    """Folder of one revision: «Rev <code>» inside the folder of the revisions (REQ-PERF-054)."""
    return folder(project_path) / f"Rev {code}"


def file_path(project_path: str, code: str, kind: str) -> Path:
    """Where a file of a revision is: its own folder, or the folder of the revisions for older revisions."""
    new = rev_dir(project_path, code) / file_name(kind, code)
    old = folder(project_path) / file_name(kind, code)
    return old if (not new.exists() and old.exists()) else new


def now() -> str:
    return _dt.datetime.now().strftime("%Y-%m-%d %H:%M")


def load_snapshot(project_path: str, code: str) -> dict | None:
    f = file_path(project_path, code, "snapshot")
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write(project_path: str, code: str, files: dict[str, bytes], snap: dict) -> dict:
    d = rev_dir(project_path, code)
    d.mkdir(parents=True, exist_ok=True)
    out = {}
    for kind, data in files.items():
        (d / file_name(kind, code)).write_bytes(data)
        out[kind] = file_name(kind, code)
    (d / file_name("snapshot", code)).write_text(json.dumps(snap, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    return out


def delete(project: dict, project_path: str, code: str) -> list[dict]:
    """Deletes a revision and its files; the revision that followed it is compared again with the previous remaining
    one (its changes are recomputed from the snapshots). Returns the new list of revisions."""
    revs = list((project.get("performance") or {}).get("revisions") or [])
    i = next((k for k, r in enumerate(revs) if r["code"] == code), None)
    if i is None:
        raise ValueError(f"Revision {code} not found")
    import shutil
    d = folder(project_path)
    shutil.rmtree(rev_dir(project_path, code), ignore_errors=True)          # its folder (REQ-PERF-054)
    for kind in FILES:                                                    # older revisions: files in the folder
        for suffix in ("", ".part", ".error"):
            try:
                (d / (file_name(kind, code) + suffix)).unlink()
            except OSError:
                pass
    revs.pop(i)
    if i < len(revs):                       # the next one is now compared with the previous remaining revision
        nxt = revs[i]
        cur = load_snapshot(project_path, nxt["code"])
        prev = load_snapshot(project_path, revs[i - 1]["code"]) if i > 0 else None
        if cur is not None:
            ch = changes(prev, cur)
            nxt["changes"], nxt["summary"] = ch, summary(ch)
            nxt["compared_with"] = revs[i - 1]["code"] if i > 0 else None
    return revs


def same_results(a: dict | None, b: dict | None) -> bool:
    """Same inputs and key results (a MotorCycles file may take the code of the latest revision only then)."""
    if a is None or b is None:
        return False
    return changes(a, b)[0]["group"] == "No change"


def write_later(project_path: str, code: str, kind: str, make) -> str:
    """Writes one file of a revision in the background (REQ-PERF-051): ``make()`` returns its bytes; the file
    appears only when complete (written as ``.part`` and renamed); a failure leaves ``.error`` with the message."""
    import threading
    d = rev_dir(project_path, code)
    d.mkdir(parents=True, exist_ok=True)
    name = file_name(kind, code)
    part, err = d / (name + ".part"), d / (name + ".error")
    part.write_bytes(b"")
    err.unlink(missing_ok=True)

    def run():
        try:
            data = make()
            part.write_bytes(data)
            part.replace(d / name)
        except Exception as exc:  # noqa: BLE001 - reported next to the file, the revision stays usable
            err.write_text(str(exc), encoding="utf-8")
            part.unlink(missing_ok=True)
    threading.Thread(target=run, daemon=True, name=f"revision-{code}-{kind}").start()
    return name


def file_state(project_path: str, code: str, kind: str) -> str:
    """ready · writing · error · missing"""
    d = file_path(project_path, code, kind).parent
    name = file_name(kind, code)
    if (d / name).is_file():
        return "ready"
    if (d / (name + ".part")).exists():
        return "writing"
    if (d / (name + ".error")).exists():
        return "error"
    return "missing"
