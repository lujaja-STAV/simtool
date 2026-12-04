"""Power cables of the vehicle model (REQ-VEH-028…031, REQ-VEH-033).

A connection of the power architecture can be a cable::

    links:
      - {id: ..., from: ..., to: ..., cable: {name: W1, type: "Single-core 1.8/3 kV 70 mm²", length_m: 25,
                                              parallel: 2, poles: 1, return: true}}

``poles``: phases or poles of the connection (3 for a three-phase motor cable); ``parallel``: conductors in parallel
per pole; ``return``: a return conductor of the same type and number (DC). A connection without ``cable`` is ideal.

Cable types (library): the generic examples of ``cable_types.yaml`` plus the user's own types, kept in the user
folder (``cables.yaml``; they may hold supplier data). Per type: cross-section, material, rated voltage, shielded,
R' at 20 °C, and C' (conductor to shield) for shielded cables; optionally L'.

Project settings (``architecture.cable_settings``): operating temperature (R' corrected with +0.39 %/K for copper,
+0.403 %/K for aluminium) and the average L' assumed for every cable (default 1 µH/m), since L depends on the
routing, which is not known. Per pole::

    R = R'(T) · l / n        L = L' · l / n        C = C' · l · n          (n conductors in parallel)

and for the loop with the return conductor R_loop = 2 R, L_loop = 2 L.
"""
from __future__ import annotations

from pathlib import Path

import yaml

ALPHA = {"Cu": 0.00393, "Al": 0.00403}
DEFAULT_SETTINGS = {"temperature_C": 20.0, "L_uH_per_m": 1.0}
_EXAMPLES = Path(__file__).with_name("cable_types.yaml")


def _num(v, default=0.0) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def user_file() -> Path:
    from ..app.branding import user_dir
    return user_dir() / "cables.yaml"


def library() -> list[dict]:
    """Cable types: the examples, then the user's types (a user type with the name of an example replaces it)."""
    ex = [{**t, "source": "example"} for t in yaml.safe_load(_EXAMPLES.read_text(encoding="utf-8")) or []]
    try:
        own = yaml.safe_load(user_file().read_text(encoding="utf-8")) or [] if user_file().is_file() else []
    except (OSError, yaml.YAMLError):
        own = []
    out = {t["name"]: t for t in ex}
    for t in own:
        if isinstance(t, dict) and t.get("name"):
            out[t["name"]] = {**t, "source": "user"}
    return list(out.values())


def save_user_types(types: list[dict]) -> list[dict]:
    clean = []
    names = set()
    for t in types or []:
        name = str(t.get("name") or "").strip()
        if not name:
            continue
        if name in names:
            raise ValueError(f"Cable type «{name}» is repeated")
        names.add(name)
        if _num(t.get("section_mm2")) <= 0 or _num(t.get("R20_ohm_per_km")) <= 0:
            raise ValueError(f"Cable type «{name}»: the cross-section and R' at 20 °C must be positive")
        d = {"name": name, "section_mm2": _num(t["section_mm2"]), "material": t.get("material") or "Cu",
             "U_rated": str(t.get("U_rated") or ""), "shielded": bool(t.get("shielded")),
             "R20_ohm_per_km": _num(t["R20_ohm_per_km"])}
        for k in ("C_nF_per_km", "L_uH_per_m"):
            if t.get(k) not in (None, ""):
                d[k] = _num(t[k])
        clean.append(d)
    f = user_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(yaml.safe_dump(clean, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return library()


def settings(arch: dict | None) -> dict:
    return {**DEFAULT_SETTINGS, **{k: _num(v, DEFAULT_SETTINGS[k]) for k, v in
                                   ((arch or {}).get("cable_settings") or {}).items() if k in DEFAULT_SETTINGS}}


def equivalent(cable: dict, arch: dict | None = None, lib: list[dict] | None = None) -> dict:
    """Equivalent R (Ω), L (µH), C (nF) per pole and of the loop, with the data used and any warning."""
    lib = library() if lib is None else lib
    st = settings(arch)
    t = next((x for x in lib if x["name"] == cable.get("type")), None)
    length = max(_num(cable.get("length_m")), 0.0)
    n = max(int(_num(cable.get("parallel"), 1)), 1)
    warn = []
    if t is None:
        warn.append(f"cable type «{cable.get('type') or '—'}» is not in the library")
        t = {}
    alpha = ALPHA.get(t.get("material", "Cu"), ALPHA["Cu"])
    T = st["temperature_C"]
    r_km = _num(t.get("R20_ohm_per_km")) * (1 + alpha * (T - 20.0))
    l_m = _num(cable.get("L_uH_per_m"), 0) or _num(t.get("L_uH_per_m"), 0) or st["L_uH_per_m"]
    c_km = _num(t.get("C_nF_per_km"), 0)
    R = r_km * length / 1000 / n
    L = l_m * length / n
    C = c_km * length / 1000 * n
    loop = 2 if cable.get("return") else 1
    return {"R_ohm": R, "L_uH": L, "C_nF": C, "R_loop_ohm": loop * R, "L_loop_uH": loop * L,
            "poles": max(int(_num(cable.get("poles"), 1)), 1), "parallel": n, "length_m": length,
            "section_mm2": _num(t.get("section_mm2")) or None, "shielded": bool(t.get("shielded")),
            "R_per_km_at_T": r_km, "L_uH_per_m": l_m, "C_nF_per_km": c_km, "temperature_C": T,
            "origin": cable.get("origin") or "manual", "warnings": warn}


def cables(arch: dict | None, lib: list[dict] | None = None) -> list[dict]:
    """Every cable of the architecture with its equivalent values and the kind of connection."""
    from ..core.library import port_kind
    arch = arch or {}
    nodes = {n["id"]: n for n in arch.get("nodes") or []}
    lib = library() if lib is None else lib
    out = []
    for l in arch.get("links") or []:
        c = l.get("cable")
        if not c:
            continue
        a = nodes.get(l["from"]["node"]) or {}
        b = nodes.get(l["to"]["node"]) or {}
        try:
            kind = port_kind(a.get("type"), l["from"]["port"])
        except Exception:  # noqa: BLE001 - an unknown component type
            kind = None
        out.append({"link": l.get("id"), "name": c.get("name") or "", "from": a.get("name"), "to": b.get("name"),
                    "kind": kind, **equivalent(c, arch, lib)})
    return out
