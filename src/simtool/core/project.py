"""Project file: one YAML file, one section per module (REQ-GEN-003), versioned (REQ-GEN-008).

    format_version  version of the file format (integer); files are migrated on opening
    project         general data
    vehicle         the single vehicle: layout, axle masses, load cases, resistance, adhesion, modes
    architecture    power architecture (nodes, links) — visual editor, single source of components
    performance     static requirements, routes (track data) and simulation cases
    thermal         settings of the thermal validation (the motor data are in the motor components)
    harmonics       network: line, substations, track circuits, other vehicles
    emc             EMC requirements (with the requirement set they come from)
    auxiliaries     auxiliary balance: buses, couplers, loads, modes, cases, utilisation factors
    battery         reserved

Every format change adds a ``_migrate_N`` function that turns format N into
N+1, so a file saved by any earlier version opens in any later one.
"""
from __future__ import annotations

import copy

from .. import __version__

FORMAT_VERSION = 14
#: identifier of a project file (REQ-GEN-044), the first key of the file
PROJECT_FORMAT = "simtool-project"
SECTIONS = ("project", "vehicle", "architecture", "performance", "thermal", "harmonics", "emc", "auxiliaries", "battery",
            "schematics")


def default_vehicle(vtype: str | None = None) -> dict:
    """A new vehicle; with a type (REQ-VEH-087) it starts with the typical layout of that type."""
    from ..vehicle.layout import sync_axles
    from ..vehicle import types as vtypes
    v = {
        "name": "Vehicle",
        "type": vtype if vtype in vtypes.TYPES else None,   # REQ-VEH-087: family and variant (None = not set)
        "livery": {},                                       # REQ-VEH-090: colours of the 3D view (empty = company colours)
        "layout": vtypes.layout(vtype) if vtype in vtypes.TYPES else
        {"cars": [{"name": "Car A", "letter": "A", "bogies": [2]}, {"name": "Car B", "letter": "B", "bogies": [2]},
                  {"name": "Car C", "letter": "C", "bogies": [2]}]},
        "load_cases": ["AW0", "AW1", "AW2", "AW3"],
        "axles": {},
        "davis": {"A_kN": 1.2, "B_kN_per_kmh": 0.01, "C_kN_per_kmh2": 0.00045},
        "adhesion": {"traction": 0.30, "brake": 0.25, "mass": "static"},   # mass: REQ-VEH-096
        "modes": [{"id": "normal", "name": "Normal", "failed": [], "traction_boost": False, "brake_boost": False,
                   "v_max_kmh": None}],
        "energy_strategies": [],          # REQ-VEH-053: state machines of the energy management, chosen per case
    }
    return sync_axles(v)


def example_tracks() -> list[dict]:
    """Example line A in both directions (REQ-PERF-020), included in every new project."""
    from ..performance.track import EXAMPLE_LINE_A, from_rows, reverse_rows
    return [from_rows("Line A outbound", EXAMPLE_LINE_A), from_rows("Line A inbound", reverse_rows(EXAMPLE_LINE_A))]


def empty_project(name: str = "New project", tracks: bool = False, vtype: str | None = None) -> dict:
    return {
        "format": PROJECT_FORMAT,
        "format_version": FORMAT_VERSION,
        "simtool_version": __version__,
        "project": {"name": name, "author": "", "description": ""},
        "vehicle": default_vehicle(vtype),
        "architecture": {"nodes": [], "links": [], "orientation": "vertical",
                         "cable_settings": {"temperature_C": 20.0, "L_uH_per_m": 1.0}},
        "performance": {"requirements": [], "tracks": example_tracks() if tracks else [], "cases": [],
                        "external_cycles": []},
        "thermal": {},
        "harmonics": None,
        "emc": {"requirements": []},
        "auxiliaries": {"buses": [], "couplers": [], "systems": [], "loads": [], "modes": [], "cases": [], "factors": {}},
        "battery": {},
        "schematics": {},
        "history": [],
    }


# ---------------------------------------------------------------- migrations
def _migrate_1(d: dict, notes: list) -> dict:
    """Format 1 (simtool 0.1–0.2) → 2: one vehicle from the architecture, several routes, cases."""
    from ..performance.track import validate
    from ..vehicle.layout import axles_of, sync_axles
    if "conductors" in d and "harmonics" not in d:       # standalone network file (0.1)
        d = {"project": {"name": (d.get("network") or {}).get("name", "Network")}, "harmonics": d}
        notes.append("Network file from simtool 0.1 opened as a project.")
    out = copy.deepcopy(d)
    perf = out.get("performance") or {}
    old = perf.pop("vehicle", None) or {}
    veh = default_vehicle()
    if old:
        loads = old.get("loads_t") or {"AW0": 0}
        veh["name"] = old.get("name", veh["name"])
        veh["load_cases"] = list(loads)
        veh["davis"] = old.get("davis") or veh["davis"]
        mu = (old.get("traction") or {}).get("adhesion_mu")
        if mu:
            veh["adhesion"] = {"traction": float(mu), "brake": float(mu)}
        ids = [a.id for a in axles_of(veh["layout"])]
        tare = float(old.get("tare_t") or 40)
        rot = tare * float(old.get("rotating_mass_pct") or 0) / 100
        veh["axles"] = {i: {"mass_t": {L: round((tare + float(p)) / len(ids), 3) for L, p in loads.items()},
                            "rotating_mass_t": round(rot / len(ids), 3)} for i in ids}
        notes.append("Vehicle data moved from Performance to the vehicle layout: the mass is spread equally over "
                     "6 axles; review the axle masses and the motor data in the architecture.")
    out["vehicle"] = sync_axles(veh)
    arch = out.setdefault("architecture", {"nodes": [], "links": []})
    drop = {n["id"] for n in arch.get("nodes") or [] if n.get("type") in ("aux_bus", "lv_bus")}
    if drop:
        arch["nodes"] = [n for n in arch["nodes"] if n["id"] not in drop]
        arch["links"] = [l for l in arch.get("links") or [] if l["from"]["node"] not in drop and l["to"]["node"] not in drop]
        notes.append("Auxiliary and battery load blocks removed from the architecture: loads now belong to the "
                     "auxiliary and battery balances.")
    ax_ids = iter(a.id for a in axles_of(out["vehicle"]["layout"]))
    for n in arch.get("nodes") or []:
        p = n.setdefault("params", {})
        if n.get("type") == "traction_motor" and "P_kW" in p:
            p["P_max_kW"] = p.pop("P_kW")
        if n.get("type") == "traction_inverter":
            p.pop("n_motors", None)
        if n.get("type") == "wheelset" and not p.get("axle"):
            p["axle"] = next(ax_ids, "")
    track = perf.pop("track", None)
    perf["tracks"] = [validate(track)] if track else []
    run = perf.pop("run", None) or {}
    perf.setdefault("cases", [])
    if perf["tracks"] and not perf["cases"]:
        perf["cases"].append({"id": "C-01", "name": "Migrated run", "track": perf["tracks"][0]["id"],
                              "load": run.get("load", out["vehicle"]["load_cases"][-1]), "mode": "normal",
                              "dx_m": run.get("dx_m", 2.0)})
    for r in perf.get("requirements") or []:
        r.setdefault("mode", "normal")
    out["performance"] = perf
    h = out.get("harmonics")
    if h and h.get("elements"):
        vehs = [e for e in h["elements"] if e.get("type") == "vehicle"]
        if vehs:
            from .impedance import q
            h["elements"] = [e for e in h["elements"] if e.get("type") != "vehicle"]
            h["vehicles"] = [{"name": e["name"], "x_m": q(e["x_m"]),
                              "P_kW": (q(e.get("P_W"), 0.0) + q(e.get("P_aux_W"), 0.0)) / 1e3} for e in vehs]
            notes.append("Vehicles in the network now share the architecture of the project vehicle; "
                         "only their position and power are kept.")
    return out


def _migrate_2(d: dict, notes: list) -> dict:
    """Format 2 (simtool 0.3) → 3: architecture drawn top to bottom by car; auxiliary balance section."""
    from .arrange import arrange
    out = copy.deepcopy(d)
    if (out.get("architecture") or {}).get("nodes"):
        arrange(out)
        notes.append("Power architecture rearranged top to bottom, by car (new layout of 0.4).")
    from ..auxiliaries import sync_buses
    if not (out.get("auxiliaries") or {}).get("buses"):
        out["auxiliaries"] = {}
    sync_buses(out)
    return out


def car_letters(layout: dict) -> None:
    """Every car gets a unique schematic car letter, proposed in order A, B, C… (REQ-VEH-034)."""
    cars = (layout or {}).get("cars") or []
    used = set()
    for car in cars:
        let = str(car.get("letter") or "").strip().upper()
        if let and let not in used:
            car["letter"] = let
            used.add(let)
        else:
            car.pop("letter", None)
    pool = (chr(c) for c in range(ord("A"), ord("Z") + 1))
    for car in cars:
        if not car.get("letter"):
            let = next((x for x in pool if x not in used), None) or f"X{len(used) + 1}"
            car["letter"] = let
            used.add(let)


def _migrate_3(d: dict, notes: list) -> dict:
    """Format 3 (simtool 0.1) → 4: schematic car letter of every car; settings of the power cables."""
    out = copy.deepcopy(d)
    car_letters(((out.get("vehicle") or {}).get("layout")) or {})
    arch = out.setdefault("architecture", {})
    arch.setdefault("cable_settings", {"temperature_C": 20.0, "L_uH_per_m": 1.0})
    return out


def _migrate_4(d: dict, notes: list) -> dict:
    """Format 4 (simtool 0.2) → 5: settings of the thermal validation; loss data and thermal-network overrides of
    every traction motor (REQ-VEH-035); in Schematics every contact is closed (no states per scenario, REQ-SCH-041)
    and there is no ampacity check (REQ-SCH-042)."""
    from ..thermal.run import DEFAULT_SETTINGS
    out = copy.deepcopy(d)
    th = out.get("thermal") if isinstance(out.get("thermal"), dict) else {}
    out["thermal"] = {**copy.deepcopy(DEFAULT_SETTINGS), **th}
    for n in (out.get("architecture") or {}).get("nodes") or []:
        if n.get("type") == "traction_motor":
            p = n.setdefault("params", {})
            p.setdefault("loss_data", {})
            p.setdefault("thermal_network", {})
    sch = out.get("schematics")
    if isinstance(sch, dict):
        had = any((sc or {}).get("contacts") for sc in sch.get("scenarios") or [])
        for sc in sch.get("scenarios") or []:
            if isinstance(sc, dict):
                sc.pop("contacts", None)
        if sch.pop("ampacity_A", None) or had:
            notes.append("Schematics: every contact is now closed and the ampacity check was removed.")
        for k, v in (("corrections", []), ("cable_types", {}), ("acknowledged", [])):
            sch.setdefault(k, v)
    return out


def _migrate_5(d: dict, notes: list) -> dict:
    """Format 5 (simtool 0.3.0) → 6: the scheduled time of a stop is the timetable arrival from the start of the
    route, not the running time from the previous stop (REQ-PERF-032)."""
    from ..performance.track import CONVERSION_NOTICE, convert_run_times, validate
    out = copy.deepcopy(d)
    perf = out.get("performance") if isinstance(out.get("performance"), dict) else {}
    done = False
    for t in perf.get("tracks") or []:
        if any(len(s) > 4 and s[4] is not None for s in t.get("stops") or []):
            t = validate(t)
            dropped = convert_run_times(t)
            done = True
            if dropped:
                notes.append(f"Route «{t.get('name')}»: {dropped} timetable target(s) could not be converted and were dropped.")
    if done:
        notes.append(CONVERSION_NOTICE)
    # thermal model of the traction motor: now exactly the earlier MATLAB v5 model (Appendix A of the thermal
    # requirements); the loss data and network parameters of 0.3.0 belong to another model and cannot be converted
    th = out.get("thermal") if isinstance(out.get("thermal"), dict) else {}
    ic = th.get("initial_C") if isinstance(th.get("initial_C"), dict) else {}
    th["initial_C"] = {"winding": ic.get("winding", 80.0), "yoke": 60.0, "rotor": ic.get("rotor", 90.0)}
    if th.get("step_s") in (None, 1, 1.0):
        th["step_s"] = 2.0
    out["thermal"] = th
    reset = False
    for n in (out.get("architecture") or {}).get("nodes") or []:
        if n.get("type") == "traction_motor":
            p = n.setdefault("params", {})
            if p.get("loss_data") or p.get("thermal_network"):
                reset = True
            p["loss_data"] = {}
            p["thermal_network"] = {}
    if reset:
        notes.append("The thermal model of the traction motor changed: the loss data and network parameters of the "
                     "previous version were removed (import the motor loss data again with the new template).")
    return out


def _migrate_6(d: dict, notes: list) -> dict:
    """Format 6 (simtool 0.3.2) → 7: every component of the architecture carries a list of schematic device tags,
    empty by default (REQ-VEH-025)."""
    out = copy.deepcopy(d)
    arch = out.get("architecture") if isinstance(out.get("architecture"), dict) else {}
    for n in arch.get("nodes") or []:
        if isinstance(n, dict) and not isinstance(n.get("tags"), list):
            n["tags"] = []
    return out


def _migrate_7(d: dict, notes: list) -> dict:
    """Format 7 (simtool 0.1.0 before the diesel) → 8:
    - components can be rotated (``rotation`` 0/90/180/270, REQ-VEH-059) and the ports are inputs and outputs in the
      direction of the power in traction (REQ-VEH-060): the ESC has ``bat`` as input and ``dc`` as output and the
      traction battery ``dc`` as output, the opposite sides of before, so both are rotated 180° and are drawn as before;
    - every simulation case has its power source condition (REQ-PERF-065): Hybrid, what the earlier versions did;
    - every static requirement has its power source condition (REQ-PERF-066): Electric, what they did."""
    out = copy.deepcopy(d)
    arch = out.get("architecture") if isinstance(out.get("architecture"), dict) else {}
    for n in arch.get("nodes") or []:
        if isinstance(n, dict) and n.get("type") in ("esc", "traction_battery"):
            n["rotation"] = (int(n.get("rotation") or 0) + 180) % 360
    perf = out.get("performance") if isinstance(out.get("performance"), dict) else {}
    for c in perf.get("cases") or []:
        if isinstance(c, dict) and not c.get("power_source"):
            c["power_source"] = "hybrid"
    for q in perf.get("requirements") or []:
        if isinstance(q, dict) and not q.get("power_source"):
            q["power_source"] = "electric"
    return out


def _migrate_8(d: dict, notes: list) -> dict:
    """Format 8 → 9: the project file starts with its identifier, ``format: simtool-project`` (REQ-GEN-044), so that a
    renamed file or a file of another type is recognised from its content."""
    out = {"format": PROJECT_FORMAT}
    out.update({k: copy.deepcopy(v) for k, v in d.items() if k != "format"})
    return out


def _migrate_9(d: dict, notes: list) -> dict:
    """Format 9 → 10: the project keeps the history of its changes (REQ-GEN-063), empty for a file of an earlier
    version: its first save starts it."""
    out = copy.deepcopy(d)
    if not isinstance(out.get("history"), list):
        out["history"] = []
    return out


def _migrate_10(d: dict, notes: list) -> dict:
    """Format 10 → 11: the pulse pattern and the braking voltage are data of the traction motor, set in its form
    (REQ-THERM-047, REQ-VEH-076). Those set in Thermal go into every traction motor that has none; the values set per
    simulation are dropped, with a note."""
    out = copy.deepcopy(d)
    th = out.get("thermal") if isinstance(out.get("thermal"), dict) else None
    if th is None:
        return out
    pat, ub = th.pop("pulse_pattern", None), th.pop("u_brake_V", None)
    arch = out.get("architecture") if isinstance(out.get("architecture"), dict) else {}
    moved = []
    for n in arch.get("nodes") or []:
        if not (isinstance(n, dict) and n.get("type") == "traction_motor"):
            continue
        p = n.setdefault("params", {}) if isinstance(n.get("params", {}), dict) else {}
        took = False
        if pat not in (None, "") and not p.get("pulse_pattern"):
            p["pulse_pattern"] = pat
            took = True
        if ub not in (None, "", 0, 0.0) and not p.get("u_brake_V"):
            p["u_brake_V"] = ub
            took = True
        if took:
            moved.append(n.get("name") or n.get("id"))
    if moved:
        notes.append("The pulse pattern and the braking voltage of Thermal are now data of the traction motor: they were "
                     "copied into " + ", ".join(map(str, moved)) + " (Vehicle → Power architecture, form of the motor).")
    dropped = []
    for cid, o in (th.get("cases") or {}).items():
        if isinstance(o, dict) and any(o.get(k) not in (None, "", 0, 0.0) for k in ("pulse_pattern", "u_brake_V")):
            dropped.append(str(cid))
        if isinstance(o, dict):
            o.pop("pulse_pattern", None)
            o.pop("u_brake_V", None)
    if isinstance(th.get("cases"), dict):
        th["cases"] = {k: v for k, v in th["cases"].items() if v}
    if dropped:
        notes.append("The pulse pattern and braking voltage set per simulation in Thermal (" + ", ".join(dropped) + ") were "
                     "removed: they are set once in the form of the motor.")
    return out


def _migrate_11(d: dict, notes: list) -> dict:
    """Format 11 → 12: the repetition of the load cycle is set only per simulation case (REQ-THERM-049). The
    project-wide setting of Thermal goes into every case that had none; a case without one now runs one time."""
    out = copy.deepcopy(d)
    th = out.get("thermal") if isinstance(out.get("thermal"), dict) else None
    if th is None:
        return out
    rep, cyc, dur = th.pop("repeat", None), th.pop("cycles", None), th.pop("duration_h", None)
    rep = str(rep or "cycles")
    try:
        n = int(float(cyc)) if cyc not in (None, "") else 1
    except (TypeError, ValueError):
        n = 1
    if rep == "cycles" and n <= 1:
        return out                                     # one time: what a case without a repetition does now
    olds = th.get("cases") if isinstance(th.get("cases"), dict) else {}
    perf = out.get("performance") if isinstance(out.get("performance"), dict) else {}
    moved = []
    for c in perf.get("cases") or []:
        if not isinstance(c, dict) or c.get("thermal_repeat") or (olds.get(c.get("id")) or {}).get("repeat"):
            continue
        c["thermal_repeat"] = rep if rep in ("cycles", "duration", "steady") else "cycles"
        if c["thermal_repeat"] == "cycles":
            c["thermal_cycles"] = n
        elif c["thermal_repeat"] == "duration":
            c["thermal_duration_h"] = dur if dur not in (None, "") else 2.0
        moved.append(str(c.get("id")))
    if moved:
        notes.append("The repetition of the load cycle is now set per simulation case (Performance → Simulation cases, "
                     "group «Thermal»): the setting of Thermal was copied into " + ", ".join(moved) + ".")
    return out


def _migrate_12(d: dict, notes: list) -> dict:
    """Format 12 → 13: the vehicle has a type (REQ-VEH-087) and a livery (REQ-VEH-090). An older project has no type:
    the Vehicle pages ask for it once; nothing else changes."""
    out = copy.deepcopy(d)
    veh = out.get("vehicle")
    if isinstance(veh, dict):
        veh.setdefault("type", None)
        veh.setdefault("livery", {})
    return out


def _migrate_13(d: dict, notes: list) -> dict:
    """Format 13 → 14: the table «Traction against line voltage» (REQ-VEH-100, [[U, power factor, effort factor]])
    becomes the traction curve of the line voltage diagram (REQ-VEH-101, [[U, %, effort factor]]); same results."""
    out = copy.deepcopy(d)
    veh = out.get("vehicle")
    lv = veh.get("line_voltage") if isinstance(veh, dict) else None
    if isinstance(lv, dict) and "points" in lv:
        pts = lv.pop("points") or []
        tr = []
        for p in pts:
            if isinstance(p, (list, tuple)) and len(p) >= 2:
                try:
                    q = [p[0], round(float(p[1]) * 100, 6)]
                except (TypeError, ValueError):
                    q = [p[0], p[1]]
                if len(p) > 2 and p[2] not in (None, ""):
                    q.append(p[2])
                tr.append(q)
        lv.setdefault("curves", {})["traction"] = tr
        if tr:
            notes.append("The table «Traction against line voltage» is now the traction curve of Vehicle → Line voltage "
                         "(power factor shown in % of the peak traction power); the results do not change.")
    return out


MIGRATIONS = {1: _migrate_1, 2: _migrate_2, 3: _migrate_3, 4: _migrate_4, 5: _migrate_5, 6: _migrate_6, 7: _migrate_7,
              8: _migrate_8, 9: _migrate_9, 10: _migrate_10, 11: _migrate_11, 12: _migrate_12, 13: _migrate_13}


def migrate(d: dict) -> tuple[dict, list[str]]:
    if not isinstance(d, dict):
        raise ValueError("The file does not contain a project")
    from .filetypes import detect, expect
    found = detect(d)                          # REQ-GEN-044: a motor, battery or strategy file is named as such;
    if found not in (None, "project") or (found is None and d.get("format")):   # old files without keys are accepted
        expect(d, "project")
    v = int(d.get("format_version") or 1)
    if v > FORMAT_VERSION:
        raise ValueError(f"The project was saved with a newer simtool (format {v}); this version reads up to "
                         f"format {FORMAT_VERSION}. Update simtool.")
    notes = []
    while v < FORMAT_VERSION:
        d = MIGRATIONS[v](d, notes)
        v += 1
        d["format_version"] = v
    return d, notes


#: component types removed from the architecture library (REQ-VEH-051)
REMOVED_COMPONENTS = {"main_breaker": "Main circuit breaker (HSCB)", "fuse": "Fuse", "disconnector": "Disconnector / switch",
                      "main_contactor": "Main contactor", "precharge_contactor": "Pre-charge contactor",
                      "precharge_resistor": "Pre-charge block (resistor)", "control_unit": "Control unit",
                      "energy_storage": "Energy storage (supercapacitors)"}


def drop_removed_components(d: dict) -> list[str]:
    """Remove from the architecture of ``d`` (in place) the components of the types in ``REMOVED_COMPONENTS`` and
    return the notes for the user (REQ-VEH-051). A component with something on its input and on its output is replaced
    by direct connections between both sides; a component connected on one side only goes with its connections.
    When both connections that merge carry a power cable, the cable of the input side is kept and the loss is noted."""
    arch = d.get("architecture")
    if not isinstance(arch, dict):
        return []
    nodes = [n for n in arch.get("nodes") or [] if isinstance(n, dict)]
    gone = {n.get("id"): n for n in nodes if n.get("type") in REMOVED_COMPONENTS}
    if not gone:
        return []
    links = [l for l in arch.get("links") or [] if isinstance(l, dict)]
    notes = []
    used = {l.get("id") for l in links}
    seq = [0]

    def new_id():
        while True:
            seq[0] += 1
            if f"l_rm{seq[0]}" not in used:
                used.add(f"l_rm{seq[0]}")
                return f"l_rm{seq[0]}"

    for nid, n in gone.items():
        name = n.get("name") or nid
        label = f"{name} ({REMOVED_COMPONENTS[n['type']]})"
        mine = [l for l in links if (l.get("from") or {}).get("node") == nid or (l.get("to") or {}).get("node") == nid]
        side = {"in": [], "out": []}                      # the other end of each connection, by port of the removed one
        for l in mine:
            a, b = l.get("from") or {}, l.get("to") or {}
            here, other = (a, b) if a.get("node") == nid else (b, a)
            if here.get("node") == other.get("node"):
                continue
            side.setdefault(here.get("port"), []).append((other, l))
        ins, outs = side.get("in", []), side.get("out", [])
        links = [l for l in links if l not in mine]
        if ins and outs:
            for o1, l1 in ins:
                for o2, l2 in outs:
                    if o1.get("node") == o2.get("node") and o1.get("port") == o2.get("port"):
                        continue
                    link = {"id": new_id(), "from": {"node": o1["node"], "port": o1["port"]},
                            "to": {"node": o2["node"], "port": o2["port"]}}
                    keep = l1.get("cable") or l2.get("cable")
                    if l1.get("cable") and l2.get("cable"):
                        notes.append(f"{label}: both of its connections had a power cable; only the cable of the input "
                                     f"side ({l1['cable'].get('name') or l1['cable'].get('type') or 'cable'}) was kept")
                    if keep:
                        link["cable"] = keep
                    links.append(link)
            notes.append(f"Removed component {label}: its connections were replaced by direct connections")
        else:
            notes.append(f"Removed component {label}" + (" and its connections" if mine else ""))
    arch["nodes"] = [n for n in arch.get("nodes") or [] if not (isinstance(n, dict) and n.get("id") in gone)]
    arch["links"] = links
    return notes


def normalize(d: dict) -> dict:
    """Migrate to the current format and fill in missing sections without touching existing ones."""
    from ..performance.track import validate
    from ..vehicle.layout import sync_axles
    d, notes = migrate(d)
    base = empty_project()
    out = copy.deepcopy(d)
    notes = list(notes) + drop_removed_components(out)         # REQ-VEH-051
    for k in SECTIONS:
        if k not in out or (out[k] is None and k != "harmonics"):
            out[k] = base[k]
    for k, v in base["vehicle"].items():
        out["vehicle"].setdefault(k, copy.deepcopy(v))
    if not out["vehicle"].get("modes"):
        out["vehicle"]["modes"] = copy.deepcopy(base["vehicle"]["modes"])
    sync_axles(out["vehicle"])
    car_letters(out["vehicle"].get("layout") or {})
    for k, v in base["performance"].items():
        out["performance"].setdefault(k, copy.deepcopy(v))
    out["performance"]["tracks"] = [validate(t) for t in out["performance"]["tracks"] or []]
    out["architecture"].setdefault("nodes", [])
    out["architecture"].setdefault("links", [])
    # Top to bottom is the only drawing mode (REQ-VEH-021); older files without the field open in it too.
    out["architecture"]["orientation"] = "vertical"
    out["architecture"].setdefault("cable_settings", {"temperature_C": 20.0, "L_uH_per_m": 1.0})
    out["emc"].setdefault("requirements", [])
    if not isinstance(out.get("history"), list):
        out["history"] = []
    from ..thermal.run import DEFAULT_SETTINGS as _TH
    for k, v in _TH.items():
        out["thermal"].setdefault(k, copy.deepcopy(v))
    for n in out["architecture"]["nodes"]:
        if n.get("type") == "traction_motor":
            n.setdefault("params", {}).setdefault("loss_data", {})
            n["params"].setdefault("thermal_network", {})
            # REQ-VEH-072: no datasheet curves any more; the envelope of three regions is the only torque curve
            used = [k for k in ("curve_traction", "curve_brake") if n["params"].get(k)]
            for k in ("curve_traction", "curve_brake"):
                n["params"].pop(k, None)
            if used:
                notes.append(f"Motor «{n.get('name')}»: its datasheet curve was removed; the torque envelope "
                             f"(maximum torque, power and start of the breakdown region) is used instead")
    from ..auxiliaries import sync_buses
    sync_buses(out)
    from .identical import sync as sync_identical             # REQ-VEH-036: groups consistent at opening
    notes = list(notes) + sync_identical(out)
    out["format_version"] = FORMAT_VERSION
    out["simtool_version"] = __version__
    out = {"format": PROJECT_FORMAT, **{k: v for k, v in out.items() if k != "format"}}     # identifier first (REQ-GEN-044)
    if notes:
        out["_migration_notes"] = notes
    return out
