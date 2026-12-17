"""Batch of simulation cases (REQ-PERF-011) and the simulation report (REQ-PERF-021)."""
from __future__ import annotations

import hashlib
import json
from collections import OrderedDict

import numpy as np

from .. import i18n
from ..vehicle.model import KMH, capability
from ..vehicle.motor import WHEELS
from . import plots
from .run import case_settings, simulate
from .track import default_dwell, route_part

def find_track(project: dict, track_id: str | None) -> dict:
    tracks = (project.get("performance") or {}).get("tracks") or []
    if not tracks:
        raise ValueError("No route loaded: upload the track data (Excel) first")
    if not track_id:
        return tracks[0]
    for t in tracks:
        if t.get("id") == track_id:
            return t
    raise ValueError(f"Route {track_id} not found (loaded: {', '.join(t.get('id', '?') for t in tracks)})")


def run_case(project: dict, case: dict) -> dict:
    c = case_settings(case)
    cap = capability(project, str(c["load"]), c.get("mode"), c["adhesion_traction"], c["adhesion_brake"],
                     c["vehicles"], c["towed_static_t"], c["towed_dynamic_t"],          # REQ-PERF-064
                     source=c["power_source"], wheels=c["wheels"])                      # REQ-PERF-065, 095
    track = find_track(project, c.get("track"))
    track, part = route_part(track, c.get("from_station"), c.get("to_station"))     # REQ-PERF-044
    from ..battery.run import precheck
    precheck(project, c)                                                             # strategy errors first
    res = simulate(cap, track, c)
    res["case"] = {"id": case.get("id"), "name": case.get("name"), "track": track["id"],
                   "track_name": track["name"] + (f" ({part})" if part else ""), "range": part,
                   "load": c["load"], "mode": cap.mode.get("name", c.get("mode")), "vehicles": c["vehicles"],
                   "towed_static_t": c["towed_static_t"], "towed_dynamic_t": c["towed_dynamic_t"],
                   "power_source": c["power_source"], "power_source_label": res["summary"]["power_source_label"],
                   "wheels": c["wheels"], "wheels_label": WHEELS[c["wheels"]][0]}
    # motors that pull and brake in this mode, for the thermal load profile (REQ-THERM-010)
    ds = [d for d, _ in cap.drives_tr] or [d for d, _ in cap.drives_all]
    brake = {d.id for d, _ in cap.drives_rg + cap.drives_rh}
    if ds:
        d0 = ds[0]
        n = c["vehicles"]                       # motors of the whole train (REQ-PERF-056)
        res["drive"] = {"motor_id": d0.id, "n_traction": len(cap.drives_tr) * n, "n_brake": len(brake) * n, "ratio": d0.ratio,
                        "eta_gear": d0.eta_gear, "D": d0.D, "traction_ids": [d.id for d, _ in cap.drives_tr],
                        "brake_ids": sorted(brake)}
    # traction batteries of the architecture, calculated after the run (REQ-VEH-044); wrong inputs stop the case
    from ..battery.run import of_case
    res["batteries"], res["gensets"] = of_case(project, res, c, cap)     # strategy and condition of the case
    return res


# ------------------------------------------------------------------ results of the cases kept in this session (REQ-PERF-072)
#: case key → result; the most recent last. Results of this session only, never stored in the project file.
_KEPT: "OrderedDict[str, dict]" = OrderedDict()
KEEP_MAX = 64
#: fields of a case that do not change its result
_NOT_INPUTS = ("id", "name", "notes", "enabled")


def case_key(project: dict, case: dict) -> str:
    """Everything the result of ``case`` depends on: the vehicle and its power architecture, the case itself (not its
    name or notes) and its route. The same key ⇒ the same result."""
    perf = project.get("performance") or {}
    tracks = perf.get("tracks") or []
    tid = case.get("track")
    track = next((t for t in tracks if t.get("id") == tid), None) if tid else (tracks[0] if tracks else None)
    arch = dict(project.get("architecture") or {})
    arch["nodes"] = [{k: v for k, v in n.items() if k not in ("x", "y", "rot", "tags")} for n in arch.get("nodes") or []
                     if isinstance(n, dict)]
    veh = {k: v for k, v in (project.get("vehicle") or {}).items() if k not in ("livery", "type")}   # REQ-VEH-090: looks only
    sub = {"vehicle": veh, "architecture": arch, "track": track,
           "case": {k: v for k, v in case.items() if k not in _NOT_INPUTS}}
    return hashlib.sha1(json.dumps(sub, sort_keys=True, default=str).encode()).hexdigest()


def forget() -> None:
    """Drop the kept results: the next run simulates every case again (Run → «Run all cases again»)."""
    _KEPT.clear()


def _kept(key: str, case: dict) -> dict | None:
    r = _KEPT.get(key)
    if r is None:
        return None
    _KEPT.move_to_end(key)
    out = dict(r)                                     # same result, the id and name of this case
    out["case"] = {**r["case"], "id": case.get("id"), "name": case.get("name")}
    return out


def enabled(case: dict) -> bool:
    """A case is simulated unless the user switched it off in Simulation cases (REQ-PERF-082)."""
    return case.get("enabled", True) is not False


def active_cases(project: dict) -> list[dict]:
    """The simulation cases that are simulated (REQ-PERF-082): every run of «all the cases» takes only these."""
    return [c for c in (project.get("performance") or {}).get("cases") or [] if enabled(c)]


def run_cases(project: dict, ids: list[str] | None = None, reuse: bool = True, stats: dict | None = None) -> list[dict]:
    """All cases (or the selected ones); a failing case returns its error instead of stopping the batch. In a job of
    the application it reports its progress and, when cancelled, returns the cases already run (REQ-GEN-049).
    ``reuse``: a case whose inputs did not change since it was last run in this session is not simulated again
    (REQ-PERF-072); ``stats`` gets the number of cases ``run`` and ``reused``."""
    from ..core import progress
    out = []
    st = stats if stats is not None else {}
    st.update(run=0, reused=0)
    todo = [c for c in active_cases(project) if not ids or c.get("id") in ids]       # REQ-PERF-082
    for i, case in enumerate(todo):
        if progress.cancelled():
            break
        key = case_key(project, case) if reuse else None
        got = _kept(key, case) if key else None
        if got is not None:
            progress.step(i, len(todo), f"Case {i + 1} of {len(todo)} · {case.get('id')} (unchanged, reused)")
            out.append(got)
            st["reused"] += 1
            continue
        progress.step(i, len(todo), f"Case {i + 1} of {len(todo)} · {case.get('id')}")
        try:
            r = run_case(project, case)
        except (ValueError, KeyError, TypeError) as exc:
            out.append({"case": {"id": case.get("id"), "name": case.get("name")}, "error": str(exc)})
            continue
        st["run"] += 1
        out.append(r)
        k = key or case_key(project, case)
        _KEPT[k] = r
        _KEPT.move_to_end(k)
        while len(_KEPT) > KEEP_MAX:
            _KEPT.popitem(last=False)
    return out


SUMMARY_COLUMNS = [
    ("id", "Case"), ("name", "Name"), ("track_name", "Route"), ("load", "Load"), ("mode", "Mode"),
    ("power_source_label", "Power source"), ("vehicles", "Vehicles"),
    ("time_running_s", "Running time (hh:mm:ss)"), ("time_total_s", "Total time (hh:mm:ss)"), ("v_commercial_kmh", "Commercial speed (km/h)"),
    ("late_sections", "Late sections"), ("max_delay_s", "Max delay (hh:mm:ss)"), ("E_line_net_kWh", "Net line energy (kWh)"),
    ("kWh_per_km", "kWh/km"), ("E_regenerated_kWh", "Regenerated (kWh)"), ("E_rheostatic_kWh", "Rheostatic (kWh)"),
    ("E_friction_kWh", "Friction (kWh)"), ("I_line_max_A", "Max line current (A)"), ("I_pantograph_max_A", "Max pantograph current (A)"),
    ("P_line_max_kW", "Max line power (kW)"), ("F_rms_kN", "RMS effort (kN)"),
]


def summary_rows(results: list) -> list[list]:
    rows = []
    for r in results:
        c, s = r["case"], r.get("summary") or {}
        row = [c.get(k) if k in c else (r.get("error") if k == "time_running_s" and "error" in r else s.get(k))
               for k, _ in SUMMARY_COLUMNS]
        for n, (k, _) in enumerate(SUMMARY_COLUMNS):          # times as hh:mm:ss (REQ-PERF-036)
            if k in ("time_running_s", "time_total_s", "max_delay_s") and isinstance(row[n], (int, float)):
                row[n] = _clock(row[n], signed=k == "max_delay_s")
        rows.append(row)
    return rows


def _label(r):
    c = r["case"]
    lab = f"{c['id']} · {c.get('name') or ''}".strip(" ·")
    return f"{lab} · {c['range']}" if c.get("range") else lab          # part of the route (REQ-PERF-044)


def _mmss(s):
    return _clock(s) if s is not None else "—"


def _same_decimals(vals: list) -> list:
    """Numbers of one row with the same decimals (at most 3); texts unchanged (REQ-PERF-028)."""
    nums = [v for v in vals if isinstance(v, (int, float)) and not isinstance(v, bool)]
    if not nums:
        return vals
    d = max(next((k for k in range(4) if abs(round(float(v), k) - float(v)) < 1e-9), 3) for v in nums)
    return [f"{float(v):.{d}f}" if isinstance(v, (int, float)) and not isinstance(v, bool) else v for v in vals]


def _choice(key, val):
    from .run import CHOICES
    return dict(CHOICES.get(key, [])).get(val, val)


def pdf_report(project: dict, results: list, content=None, theme: dict | None = None,
               diagram_png: bytes | None = None, revision: str | None = None, history: list | None = None,
               draft: bool = False) -> bytes:
    """Simulation report (REQ-PERF-021) on the common template (REQ-GEN-022). The contents are fixed, always in
    this order: overview, vehicle, vehicle performance, track data, simulation overview and the results of every
    case. The user chooses the cases and whether the power architecture diagram goes in (``content={"diagram":
    False}`` leaves it out); ``diagram_png`` is the diagram drawn by the application (REQ-PERF-030): without it
    (command line) the figure is replaced by a note."""
    from ..core.pdfreport import PdfReport
    from ..vehicle import axles_of, drives, masses
    from ..vehicle.powertrain import Graph
    from .run import CASE_FIELDS
    ok = [r for r in results if "error" not in r]
    bad = [r for r in results if "error" in r]
    veh = project.get("vehicle") or {}
    loads = list(veh.get("load_cases") or [])
    modes = list(veh.get("modes") or [])
    tracks, seen = [], set()
    for r in ok:
        if r["case"]["track"] not in seen:
            seen.add(r["case"]["track"])
            tracks.append(find_track(project, r["case"]["track"]))
    rep = PdfReport("Simulation report", project, theme, revision=revision, draft=draft,
                    description="Running-time and energy simulation of the vehicle on its routes.")
    k0 = 0
    if revision and history:                 # REQ-PERF-048: revision table and the history of every revision
        from .revisions import code_index
        k0 = 2
        hist = sorted(history, key=lambda h: code_index(h["code"]))
        rep.section("Revisions")
        rep.table(["Rev", "Date", "Description", "Summary of changes"],
                  [[h["code"], h.get("date") or "", h.get("description") or "", h.get("summary") or ""] for h in hist],
                  "Revisions of this report")
        rep.section("Revision history")
        rep.text(["Changes of every revision with respect to the revision before it, newest first."])
        for h in reversed(hist):
            rep.subsection(f"Revision {h['code']} · {h.get('date') or ''}"
                           + (f" · compared with {h['compared_with']}" if h.get("compared_with") else ""))
            rep.text([f"{g['group']}" + (": " + "; ".join(g["items"]) if g.get("items") else ".")
                      for g in h.get("changes") or []] or ["No change."])

    # 1 ------------------------------------------------------------------ overview
    rep.section("Overview")
    p = project.get("project") or {}
    lst = lambda xs: ", ".join(xs) or "—"  # noqa: E731
    rep.text([f"Project: {p.get('name') or '—'}. Vehicle: {veh.get('name') or '—'}.",
              f"This report covers {len(ok)} {'simulation case' if len(ok) == 1 else 'simulation cases'} on "
              f"{len(tracks)} {'route' if len(tracks) == 1 else 'routes'} ({lst([t['name'] for t in tracks])}), with the load cases "
              f"{lst(sorted({str(r['case']['load']) for r in ok}))} and the modes "
              f"{lst(sorted({r['case']['mode'] for r in ok}))}.",
              f"Section {k0 + 2} describes the vehicle, section {k0 + 3} its performance in every traction mode, section "
              f"{k0 + 4} the evaluation of the static requirements, section {k0 + 5} the track data, section {k0 + 6} the "
              f"settings of every case and section {k0 + 7} the results of each case."]
             + ([p["description"]] if p.get("description") else []))
    want_diagram = not (isinstance(content, dict) and content.get("diagram") is False)
    if want_diagram and diagram_png:
        rep.image(diagram_png, f"Power architecture of {veh.get('name') or 'the vehicle'}, as defined in the vehicle "
                               f"model (top to bottom, one column per car)")
    elif want_diagram and (project.get("architecture") or {}).get("nodes"):
        rep.text("The power architecture diagram is added when the report is generated from the application.")
    cset = {c.get("id"): case_settings(c) for c in (project.get("performance") or {}).get("cases") or []}
    from .run import CHOICES
    ch = lambda k, v: dict(CHOICES.get(k, [])).get(v, v)            # noqa: E731
    rep.table(["Case", "Name", "Route", "Load", "Mode", "Power source", "Vehicles", "Driving", "Electric brake"],   # REQ-PERF-060/056/065
              [[r["case"]["id"], r["case"].get("name") or "", r["case"]["track_name"], r["case"]["load"], r["case"]["mode"],
                r["case"].get("power_source_label") or "", str(r["case"].get("vehicles") or 1),
                ch("driving", cset.get(r["case"]["id"], {}).get("driving", "")) + (
                    f" ({ch('scheduled_strategy', cset[r['case']['id']].get('scheduled_strategy'))})"
                    if cset.get(r["case"]["id"], {}).get("driving") == "scheduled" else
                    f" (to {cset[r['case']['id']]['coast_to_kmh']:g} km/h)"
                    if cset.get(r["case"]["id"], {}).get("driving") == "all_out_coast" else ""),      # REQ-PERF-091
                ch("braking", cset.get(r["case"]["id"], {}).get("braking", ""))] for r in ok],
              "Cases in this report")
    notes = [[c.get("id"), str(c.get("notes")).strip()] for c in (project.get("performance") or {}).get("cases") or []
             if str(c.get("notes") or "").strip() and c.get("id") in {r["case"]["id"] for r in ok}]
    if notes:                                                   # REQ-PERF-070
        rep.table(["Case", "Notes"], notes, "Notes of the cases")
    if bad:
        rep.text(["Cases that could not be simulated: " + "; ".join(f"{_label(r)}: {r['error']}" for r in bad) + "."])

    # 2 ------------------------------------------------------------------ vehicle
    rep.section("Vehicle")
    lay = veh.get("layout") or {}
    cars = lay.get("cars") or []
    g = Graph.from_architecture(project.get("architecture"))
    ds = drives(g)
    ax = axles_of(lay)
    from ..vehicle.resistance import describe as describe_resistance      # REQ-VEH-098
    adh = veh.get("adhesion") or {}
    from ..vehicle.layout import ADHESION_BASES
    rows = [["Name", veh.get("name") or "—"], ["Cars", f"{len(cars)} ({', '.join(c.get('name', '') for c in cars)})"],
            ["Axles", len(ax)], ["Motored axles", len({d.axle for d in ds})], ["Traction motors", len(ds)],
            ["Propulsion inverters", len(g.of_type("traction_inverter"))],
            ["Running resistance", describe_resistance(veh)],
            ["Adhesion (traction / braking)", f"{adh.get('traction', '—')} / {adh.get('brake', '—')}"],
            ["Adhesion calculated on", ADHESION_BASES.get(str(adh.get("mass") or "static"), "Static mass").lower()],
            ["Traction modes", len(modes)]]
    rep.table(["Characteristic", "Value"], rows, "Main characteristics of the vehicle")
    mrows = []
    for L in loads:
        try:
            m, meq = masses(veh, L)
            mrows.append([L, round(m / 1e3, 2), round(meq / 1e3, 2)])
        except ValueError as exc:
            mrows.append([L, str(exc), ""])
    rep.table(["Load case", "Mass (t)", "Equivalent mass with rotating inertia (t)"], mrows, "Mass per load case")
    try:                                          # mass of each axle per load case (REQ-PERF-059)
        from ..vehicle.layout import axle_mass, axles_of
        ids = [a.id for a in axles_of(veh.get("layout"))]
        arows = [[i] + [round(axle_mass(veh, i, L) / 1e3, 2) for L in loads]
                 + [round(float((veh["axles"][i].get("rotating_mass_t") or 0)), 3)] for i in ids]
        if arows:
            arows.append(["Total"] + [round(sum(r[1 + k] for r in arows), 2) for k in range(len(loads))]
                         + [round(sum(r[-1] for r in arows), 3)])
            rep.table(["Axle (car.bogie.axle)"] + [f"{L} (t)" for L in loads] + ["Rotating mass (t)"], arows, "Axle masses")
    except (ValueError, KeyError):
        pass
    if ds:
        rep.table(["Motor", "Axle", "Gear ratio", "Wheel diameter (mm)", "Maximum speed (km/h)"],
                  [[d.name, d.axle, d.ratio, round(d.D * 1e3), round(d.v_max * KMH, 1)] for d in ds], "Traction motors")
        seen_m = set()
        for d in ds:
            key = (d.env["traction"].T_max, d.env["traction"].P_max, d.env["brake"].T_max, d.env["brake"].P_max)
            if key not in seen_m:
                seen_m.add(key)
                rep.figure(plots.plot_motor(d, ""), f"Torque envelope of {d.name}")

    # 3 ------------------------------------------------------------------ vehicle performance
    rep.section("Vehicle performance")
    rep.text(["Effort at the wheel and acceleration on level track in every traction mode of the architecture, "
              "with the adhesion of the vehicle; acceleration for every load case."])
    heavy = loads[-1] if loads else None
    for md in modes:
        rep.subsection(md.get("name") or md.get("id"))
        try:
            prow, ser = [], []
            for L in loads:
                cap = capability(project, L, md.get("id"))
                v = np.linspace(0, cap.v_max, 200)
                ser.append((L, v * KMH, cap.acceleration(v)))
                prow.append([L, round(cap.m / 1e3, 1), round(float(cap.traction(0.01)) / 1e3, 1),
                             round(float(cap.acceleration(0.01)), 2), round(cap.v_max * KMH, 1),
                             f"{len(cap.drives_tr)} of {len(cap.drives_all)}"])
            rep.table(["Load case", "Mass (t)", "Starting effort (kN)", "Starting acceleration (m/s²)",
                       "Maximum speed (km/h)", "Motors in traction"], prow, f"Performance in mode {md.get('name')}")
            cap = capability(project, heavy, md.get("id"))
            rep.figure(plots.plot_effort(vehicle_curves(cap), ""),
                       f"Effort and power at the wheel, mode {md.get('name')}, load {heavy}")
            rep.figure(plots.plot_acceleration(ser, ""), f"Acceleration on level track per load case, mode {md.get('name')}")
        except (ValueError, KeyError) as exc:
            rep.text([f"This mode cannot be evaluated: {exc}"])

    # 4 ------------------------------------------------------------------ static requirements (REQ-PERF-035)
    _static_section(rep, project)

    # 5 ------------------------------------------------------------------ track data
    rep.section("Track data")
    # REQ-PERF-041/042: per route only the plots, the stations and, if any case of the report stops at them, the
    # traffic lights and the crossings; no point-by-point tables of the track data.
    case_set = {c.get("id"): c for c in project["performance"].get("cases") or []}
    stops_at = {"traffic_light": set(), "crossing": set()}
    for r in ok:
        cs_ = case_settings(case_set.get(r["case"]["id"], {}))
        tid = r["case"]["track"]
        if cs_.get("stop_traffic_lights"):
            stops_at["traffic_light"].add(tid)
        if cs_.get("stop_crossings"):
            stops_at["crossing"].add(tid)
    for t in tracks:
        rep.subsection(t["name"])
        st = t.get("stops") or []
        sets = t.get("settings") or {}
        rep.figure(plots.plot_track(t), f"Line profile, gradients, curves and speed limits of {t['name']}")
        stations = [s_ for s_ in st if (s_[2] or "station") == "station"]
        srows = []
        for k, s_ in enumerate(stations):
            dw = ("—" if k == 0 else f"{sets.get('terminal_dwell_s', 0):.0f} (end)" if k == len(stations) - 1
                  else f"{s_[3]:.0f}" if s_[3] is not None else f"{default_dwell(sets, s_[2]):.0f} (default)")
            srows.append([round(s_[0]), s_[1], _clock(s_[4]) if s_[4] else "—", dw])
        rep.table(["Distance (m)", "Station", "Scheduled time from the start (hh:mm:ss)", "Dwell (s)"], srows,
                  f"Stations and timetable of {t['name']}")
        for kind, title in (("traffic_light", "Traffic lights"), ("crossing", "Crossings")):
            if t["id"] not in stops_at[kind]:
                continue
            rows_k = [[round(s_[0]), s_[1], f"{s_[3]:.0f}" if s_[3] is not None else f"{default_dwell(sets, kind):.0f}"]
                      for s_ in st if s_[2] == kind]
            if rows_k:
                rep.table(["Distance (m)", "Stop", "Dwell (s)"], rows_k, f"{title} of {t['name']}")

    # 6 ------------------------------------------------------------------ simulation overview
    rep.section("Simulation overview")
    rep.text(["Settings of every simulation case, one column per case. The units are given with each setting."])
    keys = ["track", "load", "mode", "power_source", "energy_strategy", "no_catenary_km", "line_voltage_km", "vehicles", "towed_static_t", "towed_dynamic_t", "adhesion_traction", "adhesion_brake", "driving", "scheduled_strategy", "coast_to_kmh", "braking",
            "regen_fraction", "blending", "U_traction_V", "U_regen_V", "U_rheostatic_V", "I_catenary_max_A",
            "I_pantograph_max_A", "a_max_mps2", "decel_mps2", "jerk_mps3", "aux_mode", "aux_P_kW", "aux_k", "dx_m",
            "stop_traffic_lights", "stop_crossings"]
    per = 5
    for k0 in range(0, len(ok), per):
        grp = ok[k0:k0 + per]
        cs = [case_settings(next((c for c in project["performance"]["cases"] if c.get("id") == r["case"]["id"]), {}))
              for r in grp]
        body = []
        for k in keys:
            vals = []
            for r, c in zip(grp, cs):
                v = r["case"]["track_name"] if k == "track" else r["case"]["mode"] if k == "mode" else c.get(k)
                vals.append(("Yes" if v else "No") if isinstance(v, bool) else _choice(k, v) if isinstance(v, str) else v)
            body.append([CASE_FIELDS.get(k, k)] + _same_decimals(vals))
        rep.table(["Setting"] + [r["case"]["id"] for r in grp], body,
                  i18n.fmt("Settings of the cases {}", ", ".join(r["case"]["id"] for r in grp)), transposed=True)

    # 7 ------------------------------------------------------------------ results
    rep.section("Results")
    from ..core import progress
    for k, r in enumerate(ok):
        progress.check()                                   # a cancelled report writes nothing (REQ-GEN-049)
        progress.step(k, len(ok), f"Report: results of {r['case']['id']} ({k + 1} of {len(ok)})")
        lab = _label(r)
        s = r["summary"]
        rep.subsection(lab, new_page=True)                # REQ-PERF-099: each case on a new page
        rep.text([f"{r['case']['track_name']}, load {r['case']['load']}, mode {r['case']['mode']}, power source "
                  f"{r['case'].get('power_source_label', '')}. The table gives the key results; the parts that follow "
                  "give the timetable, the energy calculation and the plots of the run against time."])
        loss = s["E_line_in_kWh"] - s["E_aux_kWh"] - s["E_wheel_traction_kWh"]
        rep.table(["Result", "Value"], [
            ["Running time / total time", f"{_mmss(s['time_running_s'])} / {_mmss(s['time_total_s'])}"],
            ["Commercial speed", f"{s['v_commercial_kmh']:.1f} km/h"], ["Maximum speed", f"{s['v_max_kmh']:.1f} km/h"],
            ["Energy at the wheel in traction", f"{s['E_wheel_traction_kWh']:.1f} kWh"],
            ["Energy from the line", f"{s['E_line_in_kWh']:.1f} kWh"],
            ["Energy returned to the line (regenerated)", f"{s['E_regenerated_kWh']:.1f} kWh"],
            ["Energy in the brake resistors (rheostatic)", f"{s['E_rheostatic_kWh']:.1f} kWh"],
            ["Energy in the friction brake", f"{s['E_friction_kWh']:.1f} kWh"],
            ["Auxiliaries", f"{s['E_aux_kWh']:.1f} kWh"],
            ["Losses of the drive in traction (line − auxiliaries − wheel)", f"{loss:.1f} kWh"],
            ["Net energy from the line", f"{s['E_line_net_kWh']:.1f} kWh ({s['kWh_per_km']:.2f} kWh/km)"],
            ["Maximum catenary current / pantograph current",
             f"{s['I_line_max_A']:.0f} A / {s['I_pantograph_max_A']:.0f} A" + (f" (limit {s['I_limit_A']:.0f} A)" if s.get("I_limit_A") else "")],
            ["Maximum line power", f"{s['P_line_max_kW']:.0f} kW"], ["RMS effort", f"{s['F_rms_kN']:.1f} kN"],
            ["Power source condition", s.get("power_source_label", "")],
            ["Energy from the sources (line, batteries, diesel) / returned to them",
             f"{s.get('E_sources_in_kWh', 0):.1f} / {s.get('E_sources_out_kWh', 0):.1f} kWh"]]
            + ([["Power the sources can give at the DC link", f"{s['P_sources_kW']:.0f} kW"]] if s.get("P_sources_kW") is not None else [])
            + ([["Sections without catenary", ", ".join(f"{a / 1e3:.2f}–{b / 1e3:.2f} km" for a, b in r["no_catenary_m"])]]
               if r.get("no_catenary_m") else [])
            + ([["All-out, coasting before braking", f"coasts down to {s['coast_to_kmh']:g} km/h before braking; "
                 f"{100 * s['coast_share']:.0f} % of the distance coasted; running time {s['time_running_s'] - s['time_all_out_s']:+.0f} s "
                 f"and about {s['E_coast_saved_kWh']:.1f} kWh saved against all-out"]]
               if s.get("coast_to_kmh") is not None else []),                                   # REQ-PERF-091
            f"Key results of {r['case']['id']}")
        if r.get("notes"):
            rep.text(["Notes: " + "; ".join(r["notes"]) + "."])
        # REQ-PERF-100: Timetable, Energy calculation and Simulation plots, as in a reference report
        rep.subsubsection("Timetable")
        rep.table(ARRIVAL_HEAD, arrival_rows(r), f"Arrival at each stop, {r['case']['id']}", sign_col=3)
        rep.table(SECTION_HEAD, section_rows(r), f"Running time between stops: target, actual and difference, {r['case']['id']}", sign_col=5)
        rep.text([f"Average speed of the train (commercial speed): {s['v_commercial_kmh']:.1f} km/h."])
        rep.subsubsection("Energy calculation")
        if s.get("energy_balance"):                # REQ-PERF-080
            from . import energy
            rep.table(ENERGY_HEAD, energy_rows(s), f"Energy calculation of {r['case']['id']}: where the net energy from "
                      "the sources goes (losses of the traction chain from the efficiencies of its components)")
            rep.figure(energy.fig_sankey(s["energy_balance"]), f"{lab}: energy flow from the sources to where it goes")
        else:
            rep.text(["No energy balance for this case."])
        rep.subsubsection("Simulation plots")
        full, titles = case_series(project, r)
        rp = thin_for_plot(full)                   # one point per second, peaks kept (REQ-PERF-058)
        figs = plots.case_panels(rp, titles)
        names = ["speed, tractive effort, travel distance and adhesion coefficient used",
                 "power at the wheel, power of one motor, motor phase current and power from the line",
                 "line current and voltage"]
        if "I_phase_A" not in full:
            names = ["speed, tractive effort, travel distance and adhesion coefficient used",
                     "power at the wheel, power of one motor, power from the line and line current", "line voltage"]
        for k, f in enumerate(figs):
            rep.figure(f, f"{lab}: {names[min(k, len(names) - 1)]}, against time")
        if "I_phase_A" not in full:
            rep.text(["The motor phase current is not plotted: the traction motor has no loss data (thermal model)."])
        for b in r.get("batteries") or []:         # REQ-VEH-044: the battery is calculated after the run
            _battery_report(rep, r, b, lab, thin_for_plot)
        if r.get("gensets"):                       # REQ-VEH-058, REQ-PERF-065
            _genset_report(rep, r, r["gensets"], lab)
    sp = (project.get("performance") or {}).get("service_profile") or {}
    if sp.get("weights") and ok:                    # REQ-PERF-081
        from . import energy
        from .exports import profile_rows
        rep.section("Energy of the service profile")
        rep.text(["Weighted energy of the cases of the service profile (approach of EN 50591: energy of a defined "
                  "service, auxiliaries included, stabling apart). The weights, the stabling and the yearly kilometres "
                  "are those entered by the user."])
        rep.table(["Quantity", "Value"], profile_rows(energy.profile(ok, sp), sp), "Energy of the service profile")
    # 8 ------------------------------------------------------------------ thermal validation (REQ-THERM-015)
    want_thermal = not (isinstance(content, dict) and content.get("thermal") is False)
    want_battery = not (isinstance(content, dict) and content.get("thermal_battery") is False)   # REQ-PERF-098
    if want_thermal and ok:
        from ..thermal import defaults as tdef
        from ..thermal import report as trep
        from ..thermal import run as trun
        from ..thermal.losses import check
        try:
            node = trun.motor_node(project, trun.settings(project).get("motor") or None)
            has = not check(trun.loss_data(node)[0])
        except ValueError:
            has = False
        if has:
            runs, errors = trun.run_results(project, ok)
            trep.pdf_section(rep, project, runs, trun.settings(project), tdef.load()[2], trun.limits(node))
            if errors:
                rep.text(["Thermal simulations not run: " + "; ".join(errors)])
    if want_battery and ok:
        # traction battery, the second family of the thermal validation (REQ-THERM-037, REQ-THERM-042)
        from ..battery.run import nodes as battery_nodes
        if any((n.get("params") or {}).get("model") for n in battery_nodes(project)):
            from ..thermal import battery as tbat
            bruns, berrors = tbat.run_results(project, ok)
            tbat.pdf_section(rep, bruns, berrors)
    return rep.build()


def _battery_report(rep, r: dict, b: dict, lab: str, thin) -> None:
    """Traction battery of one case in the PDF: inputs used, key results, warnings and the plot (REQ-VEH-044)."""
    if "error" in b:
        rep.text([f"Traction battery {b['name']}: {b['error']}."])
        return
    s, z = b["summary"], b["size"]
    rep.table(["Quantity", "Value"], [
        ["Model / ageing state", f"{b['model']} / {b['state']}"],
        ["Size", f"{z['n_packs']} in parallel × {z.get('n_series', 1)} in series: {z['ns']} cells in series × "
                 f"{z['np']} strings in parallel, {z['E_total_kWh']:.1f} kWh total"],
        ["Converter (ESC)", b.get("esc") or "—"],
        ["Share of the train power", f"{b['share'] * 100:.0f} %"], ["Cooling used", b["cooling"]],
        ["SOC start / end / minimum", f"{s['soc_start'] * 100:.1f} / {s['soc_end'] * 100:.1f} / {s['soc_min'] * 100:.1f} %"],
        ["Voltage (minimum to maximum)", f"{s['U_min_V']:.0f} to {s['U_max_V']:.0f} V"],
        ["Current (discharge positive)", f"{s['I_min_A']:.0f} to {s['I_max_A']:.0f} A, RMS {s['I_rms_A']:.0f} A"],
        ["Energy given / taken by the battery", f"{s['E_discharged_kWh']:.2f} / {s['E_charged_kWh']:.2f} kWh"],
        ["Losses", f"{s['E_loss_kWh']:.2f} kWh"],
        ["Cell temperature end / maximum", f"{s['T_end_C']:.1f} / {s['T_max_C']:.1f} °C"],
        ["Rate 30 s peak / RMS", f"{s['C_peak_30s']:.2f} C / {s['C_rms']:.2f} C"],
        ["Power not served / not taken", f"{s['E_unserved_kWh']:.3f} / {s['E_rejected_kWh']:.3f} kWh"]],
        f"Traction battery {b['name']}, {r['case']['id']}")
    from .. import battery as _b
    rep.text([_b.run.NOT_LIMITING + " Warnings: " + ("; ".join(b["notes"]) + "." if b["notes"] else "none.")])
    keep = thin({"t": b["t"], "soc": b["soc"], "U": b["U"], "I": b["I"], "T": b["T"], "T_coolant": b["T_coolant"],
                 "v_kmh": np.ones(len(b["t"]))})
    rep.figure(plots.plot_battery(keep, ""), f"{lab}: traction battery {b['name']}, SOC, voltage, current and temperature")
    if b.get("strategy") is not None:
        _strategy_report(rep, r, b["strategy"])


def _strategy_report(rep, r: dict, st: dict) -> None:
    """States, energies and transitions with the SysFD references of the energy strategy of a case (REQ-VEH-052)."""
    doc = st.get("sysfd") or {}
    ref = f" (references to {doc['document']}{', version ' + doc['version'] if doc.get('version') else ''})" if doc.get("document") else ""
    diesel = any(p.get("E_diesel_kWh") for p in st["per_state"])
    rep.table(["State", "SysFD", "Time (s)", "Line (kWh)"] + (["Diesel (kWh) / fuel (L)"] if diesel else [])
              + ["Battery out / in (kWh)", "Not supplied (kWh)", "Rheostat (kWh)"],
              [[p["state"], p["sysfd"], f"{p['time_s']:.0f}", f"{p['E_line_kWh']:.2f}"]
               + ([f"{p.get('E_diesel_kWh', 0):.2f} / {p.get('fuel_L', 0):.2f}"] if diesel else [])
               + [f"{p['E_battery_out_kWh']:.2f} / {p['E_battery_in_kWh']:.2f}", f"{p['E_not_supplied_kWh']:.2f}",
                  f"{p['E_rheostat_kWh']:.2f}"] for p in st["per_state"]],
              f"Energy strategy «{st['name']}», {r['case']['id']}: time and energy per state{ref}")
    tr = st["transitions"]
    if tr:
        keep_tr = tr[:60]
        rep.table(["Time (s)", "km", "Transition", "From → to", "SysFD", "SOC (%)"],
                  [[f"{x['t_s']:.1f}", f"{x['x_km']:.2f}", x["id"], f"{x['from']} → {x['to']}", x["sysfd"],
                    "—" if x.get("soc_pct") is None else f"{x['soc_pct']:.1f}"] for x in keep_tr],
                  f"Energy strategy «{st['name']}», {r['case']['id']}: transitions"
                  + (f" (first {len(keep_tr)} of {len(tr)})" if len(tr) > len(keep_tr) else ""))
    else:
        rep.text([f"Energy strategy «{st['name']}»: no transition, the run stays in state {st['initial']}."])


def _genset_report(rep, r: dict, g: dict, lab: str) -> None:
    """Diesel gensets of one case in the PDF: how they run, key results, fuel per notch and the plot (REQ-VEH-058)."""
    if "error" in g:
        rep.text([f"Diesel gensets: {g['error']}."])
        return
    s = g["summary"]
    rows = [["Gensets", ", ".join(g["names"])], ["How they run", g["how"]],
            ["Fuel used" + (" (one vehicle / train)" if g["vehicles"] > 1 else ""),
             f"{s['fuel_L']:.1f} L" + (f" / {s['fuel_train_L']:.1f} L" if g["vehicles"] > 1 else "")],
            ["Energy at the DC link", f"{s['E_dc_kWh']:.1f} kWh"],
            ["Specific fuel", "—" if s.get("L_per_kWh") is None else f"{s['L_per_kWh']:.3f} L/kWh"],
            ["Highest notch used / maximum power", f"{s['notch_max']} / {s['P_max_kW']:.0f} kW (rated {s['P_rated_kW']:.0f} kW)"],
            ["Traction energy not supplied", f"{s['E_not_supplied_kWh']:.2f} kWh"]]
    rep.table(["Result", "Value"], rows, f"Diesel gensets, {r['case']['id']}")
    rep.table(["Notch", "Time (s)", "Fuel (L)"], [[str(x["notch"]), f"{x['time_s']:.0f}", f"{x['fuel_L']:.2f}"] for x in g["per_notch"]],
              f"Diesel gensets, {r['case']['id']}: time and fuel per notch")
    if g.get("notes"):
        rep.text(["Diesel gensets: " + "; ".join(g["notes"]) + "."])
    rep.figure(plots.plot_genset(g, ""), f"{lab}: diesel gensets, notch, power at the DC link and fuel used")
    if g.get("strategy") is not None:
        _strategy_report(rep, r, g["strategy"])


def _conditions(req: dict, meta: dict) -> str:
    """Conditions of a static requirement as one text: load case, mode, gradient, traction, speeds, distance."""
    f = meta["fields"]
    out = [f"load {req.get('load')}"] if "load" in f else []
    if "mode" in f and req.get("mode"):
        out.append(f"mode {req['mode']}")
    if "power_source" in f:                                                                           # REQ-PERF-066
        from .static import SOURCES
        src = str(req.get("power_source") or "electric").lower()
        out.append(f"source {dict(SOURCES).get(src, src)}")
    if "gradient_permil" in f:
        out.append(f"gradient {req.get('gradient_permil') or 0:g} ‰")
    if "line_voltage_V" in f and req.get("line_voltage_V") not in (None, ""):                         # REQ-PERF-105
        out.append(f"line {req['line_voltage_V']} V")
    if "traction_fraction" in f and float(req.get("traction_fraction") if req.get("traction_fraction") not in (None, "") else 1.0) != 1.0:
        out.append(f"traction {float(req['traction_fraction']):g} p.u.")
    if "vehicles" in f and str(req.get("vehicles") or 1) not in ("1", "1.0"):
        out.append(f"{req['vehicles']} vehicles")
    if "towed_static_t" in f and req.get("towed_static_t") not in (None, "", 0, "0", 0.0):             # REQ-PERF-064
        dyn = req.get("towed_dynamic_t")
        out.append(f"towed {req['towed_static_t']} t" + (f" (dynamic {dyn} t)" if dyn not in (None, "") else ""))
    if "brake" in f:                                                                                   # REQ-PERF-076
        out.append(f"{req.get('brake') or 'emergency'} brake from {req.get('v_kmh')} km/h, t_a {req.get('t_a_s') or 0} s, "
                   f"t_b {req.get('t_b_s') or 0} s" + (f", service {req.get('decel_mps2')} m/s²"
                                                        if (req.get('brake') == 'service') else ""))
    elif "v_kmh" in f:
        out.append(f"at {req.get('v_kmh')} km/h")
    if "v2_kmh" in f:
        out.append(f"{req.get('v1_kmh') or 0} to {req.get('v2_kmh')} km/h")
    elif "distance_m" in f:
        out.append(f"{req.get('distance_m')} m from {req.get('v1_kmh') or 0} km/h")
    return ", ".join(out)


def _static_section(rep, project: dict) -> None:
    """Evaluation of every static requirement of the project (REQ-PERF-035): always included, independent of the
    cases chosen for the report."""
    from .static import REQUIREMENT_TYPES, evaluate
    reqs = (project.get("performance") or {}).get("requirements") or []
    rep.section("Static requirements")
    if not reqs:
        rep.text(["The project has no static requirements (Performance → Static requirements)."])
        return
    res = [evaluate(project, q) for q in reqs]
    n_ok = sum(1 for r in res if r.get("pass"))
    rep.text([f"{n_ok} of {len(res)} static requirements are met. The achieved value is calculated without a route, "
              "from the capability of the vehicle in the load case, mode and gradient of each requirement; the margin "
              "is relative to the required value (positive = better than required)."])
    rows = []
    for q, r in zip(reqs, res):
        meta = REQUIREMENT_TYPES.get(q.get("type"), {"label": q.get("type"), "unit": "", "op": "", "fields": []})
        got = r.get("value")
        rows.append([q.get("id"), q.get("name") or "", meta["label"], _conditions(q, meta),
                     f"{'≥' if meta['op'] == '>=' else '≤'} {q.get('limit')} {meta['unit']}".strip(),
                     "—" if got is None else f"{got:.2f} {meta['unit']}".strip(),
                     "—" if r.get("margin_pct") is None else f"{r['margin_pct']:+.1f} %",
                     "Error" if r.get("error") else "Pass" if r.get("pass") else "Fail"])
    rep.table(["Id", "Requirement", "Type", "Conditions", "Required", "Achieved", "Margin", "Result"], rows,
              "Evaluation of the static requirements", status_col=7)
    notes = [[q.get("id"), str(q.get("notes")).strip()] for q in reqs if str(q.get("notes") or "").strip()]
    if notes:                                                   # REQ-PERF-070
        rep.table(["Id", "Notes"], notes, "Notes of the static requirements")
    bad = [r for r in res if r.get("error")]
    if bad:
        rep.text(["Requirements that could not be evaluated: " + "; ".join(f"{r['id']}: {r['error']}" for r in bad) + "."])
    _stopping_section(rep, project)
    # acceleration curves with the required point marked, one figure per mode, load case, gradient and traction
    groups: dict = {}
    for q in reqs:
        if q.get("type") in ("acc_initial", "acc_at_speed"):
            key = (q.get("load"), q.get("mode") or None, float(q.get("gradient_permil") or 0),
                   float(q.get("traction_fraction") if q.get("traction_fraction") not in (None, "") else 1.0),
                   int(float(q.get("vehicles") or 1)), q.get("towed_static_t") or 0, q.get("towed_dynamic_t") or "",
                   str(q.get("power_source") or "electric").lower(), str(q.get("wheels") or "half").lower())
            groups.setdefault(key, []).append(q)
    for (load, mode, g, k, nv, ts, td, src, wh), qs in list(groups.items())[:6]:
        try:
            cap = capability(project, str(load), mode, vehicles=nv, towed_static_t=ts, towed_dynamic_t=td, source=src,
                             wheels=wh)
        except (ValueError, KeyError):
            continue
        v = np.linspace(0, cap.v_max, 200)
        pts = [(float(q.get("v_kmh") or 0.0) if q["type"] == "acc_at_speed" else 0.0, float(q["limit"]), q.get("id"))
               for q in qs]
        rep.figure(plots.plot_requirement_acceleration(v * KMH, cap.acceleration(v, g, k), pts),
                   i18n.fmt("Acceleration of load {}, mode {}, gradient {} ‰, traction {} p.u.", str(load),
                            mode or "default", f"{g:g}", f"{k:g}")
                   + (i18n.fmt(", source {}", src) if src != "electric" else "")
                   + (i18n.fmt(", {} wheels", WHEELS[wh][0].lower()) if wh in WHEELS and wh != "half" else "")
                   + i18n.tr(", with the required values marked"))


def vehicle_curves(cap, v_max_kmh: float | None = None) -> dict:
    v = np.linspace(0, (v_max_kmh or cap.v_max * KMH) / KMH, 300)
    E = cap.electric_brake(v)
    return {"v_kmh": v * KMH, "traction": cap.traction(v), "brake": E, "friction": cap.friction_capacity(E),
            "resistance": cap.resistance(v)}


# ----------------------------------------------------------------------------- timetables (REQ-PERF-022)
def _clock(s: float | None, signed: bool = False) -> str:
    """Seconds as hh:mm:ss, always two digits for hours, minutes and seconds (REQ-PERF-036); differences keep
    their sign (+00:14:50, -00:00:03)."""
    if s is None:
        return "—"
    r_ = round(float(s))
    sign = ("+" if r_ > 0 else "-" if r_ < 0 else "±") if signed else ("-" if r_ < 0 else "")
    h, rem = divmod(abs(r_), 3600)
    m, sec = divmod(rem, 60)
    return f"{sign}{h:02d}:{m:02d}:{sec:02d}"


clock = _clock


def _station_points(r: dict) -> list[dict]:
    """The stations of the run (the first and the last stop always count) with the actual arrival and departure
    and the timetable arrival; traffic lights and crossings are not listed (REQ-PERF-034). Times from the departure
    at the first stop (REQ-PERF-032); ``x`` is the distance from the first stop."""
    secs = r["sections"]
    if not secs:
        return []
    pts = [{"stop": secs[0]["from"], "x": 0.0, "arr": None, "dep": secs[0]["departure_s"], "dwell": None, "sched": None}]
    x = 0.0
    for k, s in enumerate(secs):
        x += s["distance_m"]
        last = k == len(secs) - 1
        if last or (s.get("to_type") or "station") == "station":
            pts.append({"stop": s["to"], "x": x, "arr": s["arrival_s"], "dep": None if last else s["arrival_s"] + s["dwell_s"],
                        "dwell": None if last else s["dwell_s"], "sched": s.get("scheduled_arrival_s")})
    return pts


def arrivals(r: dict) -> list[dict]:
    """Scheduled and actual arrival, difference and departure at every station (REQ-PERF-034)."""
    return [{"stop": p["stop"], "type": "station", "arrival_s": p["arr"], "departure_s": p["dep"], "dwell_s": p["dwell"],
             "scheduled_s": p["sched"], "diff_s": (p["arr"] - p["sched"]) if p["sched"] is not None and p["arr"] is not None else None}
            for p in _station_points(r)]


def section_times(r: dict) -> list[dict]:
    """Running time from station to station: target, actual and difference (REQ-PERF-034). The actual time goes from
    the departure of the first station to the arrival at the next one, so it includes any standstill at traffic
    lights or crossings in between. The target comes from the timetable whatever the driving strategy: scheduled
    arrival at the destination minus scheduled departure from the origin (its scheduled arrival plus its dwell; 0 for
    the first station). A station without a scheduled time does not end a row: the row goes on to the next station
    that has one. Without any timetable every station is the end of a row and the target is empty."""
    pts = _station_points(r)
    if len(pts) < 2:
        return []
    timed = [i for i, p in enumerate(pts) if i > 0 and p["sched"] is not None]
    cuts = sorted({0, len(pts) - 1, *timed}) if timed else list(range(len(pts)))
    out = []
    for a, b in zip(cuts, cuts[1:]):
        o, d = pts[a], pts[b]
        dep = 0.0 if a == 0 else (o["sched"] + o["dwell"]) if o["sched"] is not None and o["dwell"] is not None else None
        target = (d["sched"] - dep) if d["sched"] is not None and dep is not None else None
        actual = d["arr"] - o["dep"]
        out.append({"from": o["stop"], "to": d["stop"], "distance_m": d["x"] - o["x"], "target_s": target,
                    "actual_s": actual, "diff_s": (actual - target) if target is not None else None})
    return out


ARRIVAL_HEAD = ["Stop", "Scheduled", "Arrival", "Difference", "Departure", "Dwell (s)"]
SECTION_HEAD = ["From", "To", "Distance (m)", "Target", "Actual", "Difference"]


def arrival_rows(r: dict) -> list[list]:
    return [[a["stop"], _clock(a["scheduled_s"]), _clock(a["arrival_s"]),
             _clock(a["diff_s"], signed=True) if a["diff_s"] is not None else "—", _clock(a["departure_s"]),
             None if a["dwell_s"] is None else round(a["dwell_s"])] for a in arrivals(r)]


def section_rows(r: dict) -> list[list]:
    return [[s["from"], s["to"], round(s["distance_m"]), _clock(s["target_s"]), _clock(s["actual_s"]),
             _clock(s["diff_s"], signed=True) if s["diff_s"] is not None else "—"] for s in section_times(r)]


#: quantities of the interactive plot of a case (key → label, unit)
SERIES = {"t": ("Time", "s"), "x": ("Distance", "km"), "v": ("Speed", "km/h"), "vlim": ("Speed limit", "km/h"),
          "a": ("Acceleration", "m/s²"), "F_trac": ("Traction effort", "kN"), "F_el": ("Electric brake effort", "kN"),
          "F_fric": ("Friction brake effort", "kN"), "F": ("Total effort", "kN"), "P_line": ("Line power", "kW"),
          "I_line": ("Line current", "A"), "E": ("Net energy from the line", "kWh"), "grad": ("Gradient", "‰"),
          "P_sources": ("Power asked from the sources", "kW")}


PLOT_STEP_S = 1.0                 # REQ-PERF-058: the PDF plots of the cases, one point per second
PLOT_KEYS = ("v_kmh", "vlim", "F", "F_trac", "F_el", "F_regen", "F_rheo", "F_fric", "P_line", "I_line", "U_dc", "grad",
             "F_net_kN", "adh", "P_wheel_kW", "P_wheel_el_kW", "P_motor_kW", "I_phase_A")      # REQ-PERF-100


def thin_for_plot(r: dict, step: float = PLOT_STEP_S) -> dict:
    """The run of one case with one point every ``step`` seconds for the PDF plots: in each interval the first point
    and the points of the maximum and minimum of every plotted quantity are kept (no peak is lost), with the last
    point and every standstill point. The other values of the run are untouched."""
    t = np.asarray(r["t"], float)
    n = len(t)
    if n < 3:
        return r
    order = np.argsort(t, kind="stable")
    ts = t[order]
    b = np.floor((ts - ts[0]) / step).astype(np.int64)
    starts = np.flatnonzero(np.r_[True, b[1:] != b[:-1]])          # first point of each interval
    keep = np.zeros(n, bool)
    keep[starts] = True
    keep[-1] = True
    ends = np.r_[starts[1:], n]
    for k in PLOT_KEYS:
        if k not in r or np.ndim(r[k]) != 1 or len(r[k]) != n:
            continue
        y = np.asarray(r[k], float)[order]
        if not np.all(np.isfinite(y)):
            continue
        keep[starts + np.array([np.argmax(y[a:e]) for a, e in zip(starts, ends)])] = True
        keep[starts + np.array([np.argmin(y[a:e]) for a, e in zip(starts, ends)])] = True
    v = np.asarray(r.get("v_kmh", np.ones(n)), float)[order]
    keep |= v < 0.05
    idx = order[np.flatnonzero(keep)]
    return {k: (np.asarray(val)[idx] if isinstance(val, (list, np.ndarray)) and np.ndim(val) == 1 and len(val) == n else val)
            for k, val in r.items()}


def series(r: dict, max_points: int = 4000) -> dict:
    """Time series of one case for the interactive plot, thinned to at most ``max_points`` (stop points kept)."""
    t = np.asarray(r["t"], float)
    v = np.asarray(r["v_kmh"], float)
    dt = np.diff(t)
    a = np.zeros_like(v)
    ok = dt > 1e-6
    a[1:][ok] = np.diff(v)[ok] / 3.6 / dt[ok]
    P = np.asarray(r["P_line"], float)
    E = np.concatenate([[0.0], np.cumsum((P[1:] + P[:-1]) / 2 * np.where(dt > 0, dt, 0))]) / 3.6e6
    d = {"t": t, "x": np.asarray(r["x"], float) / 1e3, "v": v, "vlim": np.asarray(r["vlim"], float) * KMH, "a": a,
         "F_trac": r["F_trac"] / 1e3, "F_el": -np.asarray(r["F_el"]) / 1e3, "F_fric": -np.asarray(r["F_fric"]) / 1e3,
         "F": r["F"] / 1e3, "P_line": P / 1e3, "I_line": r["I_line"], "E": E, "grad": r["grad"],
         "P_sources": np.asarray(r.get("P_sources", P), float) / 1e3}
    n = len(t)
    idx = np.arange(n)
    if n > max_points:
        keep = np.zeros(n, bool)
        keep[:: max(1, n // max_points)] = True
        keep[v < 0.05] = True
        keep[-1] = True
        idx = idx[keep]
    return {k: [round(float(x), 4) for x in np.asarray(val, float)[idx]] for k, val in d.items()}


# ----------------------------------------------------------------------------- summary in PowerPoint (REQ-PERF-073)
def pptx_summary(project: dict, results: list, theme: dict | None = None, logo_png: bytes | None = None) -> bytes:
    """A short deck for a meeting: title, key results of every case, static requirements, speed along each route,
    energy per case and the effort curves; tables are editable, plots are pictures in the common style."""
    import datetime as _dt

    from .. import __version__
    from ..core import progress
    from ..core.pdfreport import _png
    from ..core.pptx import Deck
    from ..core.pdfreport import render_bytes
    from .static import REQUIREMENT_TYPES, evaluate
    ok = [r for r in results if "error" not in r]
    if not ok:
        raise ValueError("No case could be run: there is nothing to summarise")
    p = project.get("project") or {}
    veh = project.get("vehicle") or {}
    today = _dt.date.today().strftime("%d %b %Y")
    deck = Deck(theme, title=f"{p.get('name') or 'Project'}: performance summary",
                footer=f"{p.get('name') or 'Project'} · performance summary · {today}")
    routes = sorted({r["case"]["track_name"] for r in ok})
    deck.title_slide(p.get("name") or "Project", f"Performance summary · {veh.get('name') or 'Vehicle'}",
                     [f"{len(ok)} simulation case{'s' if len(ok) != 1 else ''} on {len(routes)} route{'s' if len(routes) != 1 else ''}",
                      f"{today} · simtool {__version__}"] + ([(theme or {}).get("company")] if (theme or {}).get("company") else []),
                     logo_png, picture_png=render_bytes(project))          # REQ-GEN-079
    progress.step(1, 6, "PowerPoint: key results")

    def f(x, nd=1):
        return "—" if not isinstance(x, (int, float)) or x != x else f"{x:,.{nd}f}"

    rows = []
    for r in results:
        c = r["case"]
        if "error" in r:
            rows.append([c.get("id"), c.get("name") or "", "", "", "", "Error", "", "", "", ""])
            continue
        s = r["summary"]
        rows.append([c["id"], c.get("name") or "", c["track_name"], c["load"], c["mode"], _clock(s.get("time_running_s")),
                     f(s.get("E_line_net_kWh")), f(s.get("kWh_per_km"), 2), f(s.get("I_line_max_A"), 0),
                     str(int(s.get("late_sections") or 0))])
    deck.table_slides("Key results of the cases",
                      ["Case", "Name", "Route", "Load", "Mode", "Running time", "Net line energy (kWh)", "kWh/km",
                       "Max line current (A)", "Late sections"], rows,
                      widths=[0.8, 2.2, 2.0, 0.7, 1.3, 1.1, 1.3, 0.8, 1.2, 0.9],
                      align=["l", "l", "l", "l", "l", "r", "r", "r", "r", "r"])
    reqs = (project.get("performance") or {}).get("requirements") or []
    if reqs:
        progress.step(2, 6, "PowerPoint: static requirements")
        rrows = []
        n_ok = 0
        for q in reqs:
            meta = REQUIREMENT_TYPES.get(q.get("type"), {"label": q.get("type"), "unit": "", "op": "", "fields": []})
            try:
                e = evaluate(project, q)
            except (ValueError, KeyError, TypeError) as exc:
                e = {"error": str(exc)}
            n_ok += bool(e.get("pass"))
            got = e.get("value")
            rrows.append([q.get("id"), q.get("name") or meta["label"], _conditions(q, meta),
                          f"{'≥' if meta['op'] == '>=' else '≤'} {q.get('limit')} {meta['unit']}".strip(),
                          "—" if got is None else f"{got:.2f} {meta['unit']}".strip(),
                          "—" if e.get("margin_pct") is None else f"{e['margin_pct']:+.1f} %",
                          "Error" if e.get("error") else "Pass" if e.get("pass") else "Fail"])
        deck.table_slides("Static requirements", ["Id", "Requirement", "Conditions", "Required", "Achieved", "Margin", "Result"],
                          rrows, widths=[0.7, 3.0, 2.8, 1.2, 1.2, 0.9, 0.8], status_col=6,
                          subtitle=f"{n_ok} of {len(reqs)} met", align=["l", "l", "l", "r", "r", "r", "ctr"])
    progress.step(3, 6, "PowerPoint: speed along the routes")
    by_route: dict = {}
    for r in ok:
        by_route.setdefault(r["case"]["track"], []).append(r)
    for tid, rs in list(by_route.items())[:6]:
        progress.check()
        track = find_track(project, tid)
        rs = rs[:6]
        series = [(f"{r['case']['id']} · {r['case']['load']} · {r['case']['mode']}", thin_for_plot(r)) for r in rs]
        try:
            png = _png(plots.plot_speed_distance(series, track, ""))
        except (ValueError, KeyError, IndexError):
            continue
        deck.picture_slide(f"Speed along {rs[0]['case']['track_name']}", png,
                           f"{len(rs)} case{'s' if len(rs) != 1 else ''} on this route; the grey line is the speed limit.")
    progress.step(4, 6, "PowerPoint: energy per case")
    progress.check()
    deck.picture_slide("Energy per case", _png(plots.plot_energy([(r["case"]["id"], r["summary"]) for r in ok[:16]], "")),
                       "Energy taken from the line, returned to it, burnt in the brake resistors and in the friction brakes.")
    progress.step(5, 6, "PowerPoint: effort curves")
    loads = list(veh.get("load_cases") or [])
    modes = list(veh.get("modes") or [])
    if loads and modes:
        try:
            cap = capability(project, loads[-1], modes[0].get("id"))
            deck.picture_slide("Tractive and braking effort", _png(plots.plot_effort(vehicle_curves(cap), "")),
                               f"Effort and power at the wheel, mode {modes[0].get('name') or modes[0].get('id')}, load {loads[-1]}.")
        except (ValueError, KeyError):
            pass
    progress.step(6, 6, "PowerPoint: writing the file")
    return deck.save()


def _stopping_section(rep, project: dict) -> None:
    """Stopping distances of every mode (REQ-PERF-077), when the card has been filled."""
    from .static import stopping_table
    cfg = (project.get("performance") or {}).get("stopping") or {}
    if not cfg.get("speeds"):
        return
    try:
        tb = stopping_table(project, **stopping_args(project, cfg))
    except (ValueError, KeyError) as exc:
        rep.text([f"Stopping distances by mode not calculated: {exc}."])
        return
    head = ["Mode"] + [f"{v:g} km/h (m)" for v in tb["speeds"]]
    rows, red = [], set()
    if any(x is not None for x in tb["limits"]):
        rows.append(["Limit"] + ["—" if x is None else f"{x:g}" for x in tb["limits"]])
    for r in tb["rows"]:
        if r.get("error"):
            rows.append([r["name"]] + [r["error"]] + [""] * (len(tb["speeds"]) - 1))
            continue
        row = [r["name"]]
        for j, c in enumerate(r["cells"]):
            row.append("—" if c.get("error") else f"{c['distance_m']:.0f}")
            if c.get("over"):
                red.add((len(rows), j + 1))
        rows.append(row)
    rep.table(head, rows, f"Stopping distances by mode: {tb['brake_label']}, load {tb['load']}, gradient "
              f"{tb['gradient_permil']:g} ‰, t_a {tb['t_a_s']:g} s, t_b {tb['t_b_s']:g} s (EN 14531-1 equivalent response "
              "time)" + (" (above the limit in red)" if red else ""), red_cells=red)


def stopping_args(project: dict, cfg: dict) -> dict:
    """Arguments of ``stopping_table`` from the settings of the card (REQ-PERF-077)."""
    def nums(text):
        return [x.strip() for x in str(text or "").replace(";", ",").split(",") if x.strip() != ""] if not isinstance(text, list) else text
    loads = ((project.get("vehicle") or {}).get("load_cases")) or ["AW0"]
    load = cfg.get("load") or loads[-1]
    return {"load": load, "permil": float(cfg.get("gradient_permil") or 0), "brake": cfg.get("brake") or "emergency",
            "t_a": float(cfg.get("t_a_s") or 0), "t_b": float(cfg.get("t_b_s") or 0), "decel": cfg.get("decel_mps2"),
            "speeds": [float(x) for x in nums(cfg.get("speeds"))],
            "limits": [None if x in ("", "-", "—") else float(x) for x in nums(cfg.get("limits"))],
            "power_source": cfg.get("power_source") or "electric"}


# ------------------------------------------------------------------ parts of each case in the PDF (REQ-PERF-100)
G_ACC = 9.80665


def _time_mean(t, y, rms: bool = False) -> float:
    """Mean (or RMS) of y over time, weighted by the time steps."""
    t, y = np.asarray(t, float), np.asarray(y, float)
    o = np.argsort(t, kind="stable")
    t, y = t[o], y[o]
    if len(t) < 2 or t[-1] <= t[0]:
        return float(np.sqrt(np.mean(y ** 2)) if rms else np.mean(y)) if len(y) else 0.0
    yy = y ** 2 if rms else y
    m = float(np.sum((yy[1:] + yy[:-1]) / 2 * np.diff(t)) / (t[-1] - t[0]))
    return float(np.sqrt(max(m, 0.0))) if rms else m


def case_series(project: dict, r: dict) -> tuple[dict, dict]:
    """The run of one case with the series of the ten plots of REQ-PERF-100 added, and the titles that carry a
    mean or RMS value. The motor phase current needs the loss data of the motor (REQ-THERM-016)."""
    from ..vehicle import drives
    from ..vehicle.layout import adhesion_mass
    from ..vehicle.powertrain import Graph
    out = dict(r)
    v = np.asarray(r["v_kmh"], float) / 3.6
    F_trac, F_el = np.asarray(r["F_trac"], float), np.asarray(r["F_el"], float)
    F_fric = np.asarray(r.get("F_fric", np.zeros_like(v)), float)
    F_net = F_trac - F_el - F_fric
    out["F_net_kN"] = F_net / 1e3
    out["x_km"] = np.asarray(r["x"], float) / 1e3
    out["P_wheel_kW"] = F_net * v / 1e3
    out["P_wheel_el_kW"] = (F_trac - F_el) * v / 1e3
    out["P_line_kW"] = np.asarray(r["P_line"], float) / 1e3
    out["I_line_A"] = np.asarray(r["I_line"], float)
    out["U_line_V"] = np.asarray(r["U_dc"], float)
    titles = {}
    d = r.get("drive") or {}
    try:                                                    # adhesion of the motored axles
        veh = project.get("vehicle") or {}
        ids = set(d.get("traction_ids") or []) | set(d.get("brake_ids") or [])
        axles = {x.axle for x in drives(Graph.from_architecture(project.get("architecture"))) if x.id in ids}
        m_adh = sum(adhesion_mass(veh, a, r["case"]["load"]) for a in axles)
        if m_adh > 0:
            out["adh"] = (F_trac - F_el) / (m_adh * G_ACC)
    except (ValueError, KeyError, TypeError):
        pass
    if d:
        from ..thermal.run import profile_from_run, RPM
        prof = profile_from_run(r)                          # per motor, ordered by time
        o = np.argsort(np.asarray(r["t"], float), kind="stable")
        P_m = np.empty(len(v))
        P_m[o] = prof["T"] * prof["n"] * RPM / 1e3
        out["P_motor_kW"] = P_m
        titles["P_motor_kW"] = (f"Mechanical power of one motor, {_time_mean(r['t'], np.abs(P_m)):.0f} kW "
                                "(mean of the absolute value)")
        try:
            from ..thermal import run as trun
            from ..thermal.losses import check
            node = trun.motor_node(project, d.get("motor_id"))
            if not check(trun.loss_data(node)[0]):
                motor, _, par = trun.model_of(node)
                pattern, ub = trun.operation(node, motor)
                pts = trun._points(motor, prof["T"], prof["n"], ub, pattern, par["KSAT"])
                I = np.empty(len(v))
                I[o] = np.sqrt(np.maximum(pts["Is2"], 0))
                out["I_phase_A"] = I
                titles["I_phase_A"] = f"Motor phase current, {_time_mean(r['t'], I, rms=True):.0f} A RMS"
        except Exception:                                   # noqa: BLE001 - no loss data or a model error: no plot
            pass
    titles["I_line_A"] = f"Line current, {_time_mean(r['t'], out['I_line_A'], rms=True):.0f} A RMS"
    return out, titles


ENERGY_HEAD = ["", "Energy (kWh)", "Share of the net energy"]


def energy_rows(s: dict) -> list[list]:
    """Table «Energy calculation» of a case (REQ-PERF-100): where the net energy from the sources goes, then the
    net and gross energy per source, the energy regenerated to the line and the specific energy."""
    b = s.get("energy_balance") or {}
    g = lambda k: float(b.get(k) or 0.0)                    # noqa: E731
    net_line, net_other = g("line_in") - g("line_out"), g("other_in") - g("other_out")
    net = net_line + net_other
    pct = lambda x: "—" if abs(net) < 1e-9 else f"{100 * x / net:.1f} %"   # noqa: E731
    wheel = g("wheel_traction") - g("wheel_brake") - g("friction")
    rows = [["Wheel (net: traction − braking)", wheel], ["Mechanical (friction) brake", g("friction")],
            ["Gearboxes", g("loss_gearbox")], ["Motors", g("loss_motor")], ["Converters", g("loss_converter")],
            ["Brake resistors", g("rheostat")], ["Auxiliaries", g("aux")],
            ["Net energy from the line", net_line], ["Net energy from batteries and diesel", net_other],
            ["Net energy, all sources", net], ["Gross energy from the line", g("line_in")],
            ["Gross energy from batteries and diesel", g("other_in")], ["Gross energy, all sources", g("line_in") + g("other_in")],
            ["Regenerated to the line", g("line_out")]]
    if abs(g("other_in")) < 5e-4 and abs(g("other_out")) < 5e-4:     # line only: no rows of other sources
        rows = [x for x in rows if "batteries" not in x[0] and "all sources" not in x[0]]
    out = [[a, f"{x:.1f}", pct(x)] for a, x in rows]
    km, m_t = float(s.get("distance_m") or 0) / 1e3, float(s.get("mass_t") or 0)
    if km > 0 and m_t > 0:
        out.append(["Specific energy", f"{net * 1e3 / (m_t * km):.2f} Wh/(t·km)", ""])
    return out
