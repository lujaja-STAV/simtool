"""Application operations, independent of the HTTP server.

They all take and return JSON structures. The project is the same dictionary
as the YAML file (see `core/project.py`).
"""
from __future__ import annotations

import base64
import io
import json
import math
import tempfile
import zipfile
from pathlib import Path

import matplotlib
import numpy as np
import yaml

from .. import __version__
from ..auxiliaries import model as aux_model
from ..auxiliaries import report as aux_report
from ..auxiliaries import sync_buses
from ..core import figstyle, xlsx
from ..core.arrange import arrange
from ..core.filetypes import KINDS, accept, files_in, with_ext
from . import branding
from ..core.library import library as _library
from ..core.project import FORMAT_VERSION, empty_project, normalize
from ..harmonics import emc as emc_mod
from ..harmonics import emc_xlsx, linereport, measurement, plotting
from ..harmonics.analysis import run_case as run_network
from ..harmonics.analysis import write_outputs
from ..harmonics.components import Substation, TrackCircuitReceiver, Vehicle
from ..harmonics.io_yaml import build_network
from ..harmonics.project_net import network_case, vehicle_input
from ..harmonics.solver import HarmonicSolver
from ..performance import batch
from ..performance import plots as pplots
from ..performance.run import CASE_FIELDS, CHOICES, DEFAULT_CASE
from ..performance import curves as pcurves
from ..performance.static import BRAKES, FIELD_LABELS, REQUIREMENT_TYPES, evaluate
from ..performance.track import read_xlsx as read_track_xlsx
from ..performance.track import template_xlsx
from ..vehicle import axles_of, bogies_of, capability, car_names, component_choices, drives, masses, sync_axles
from ..vehicle.model import KMH
from ..vehicle.powertrain import Graph

matplotlib.rcParams["svg.fonttype"] = "path"          # text as outlines: the same look in the app, SVG and PNG
EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class UserError(ValueError):
    """Error in the data: shown to the user as it is."""


def _user(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except (ValueError, KeyError, TypeError) as exc:
        raise UserError(str(exc)) from None


def _svg(fig) -> str:
    figstyle.finish(fig)
    buf = io.StringIO()
    fig.savefig(buf, format="svg", facecolor="white", bbox_inches="tight", pad_inches=0.08)
    plotting.plt.close(fig)
    s = buf.getvalue()
    return s[s.find("<svg"):]


def _num(v, nd: int = 3):
    if v is None or isinstance(v, bool):
        return v
    try:
        v = float(v)
    except (TypeError, ValueError):
        return v
    return round(v, nd) if math.isfinite(v) else None


def _clean(d: dict, nd: int = 3) -> dict:
    return {k: (_num(v, nd) if isinstance(v, (int, float)) else v) for k, v in d.items()}


def _themed(fn):
    """Endpoints that draw figures use the theme colours (REQ-GEN-012)."""
    def wrap(*a, **kw):
        figstyle.apply_palette()
        return fn(*a, **kw)
    wrap.__name__, wrap.__doc__ = fn.__name__, fn.__doc__
    return wrap


def _fig(fid, group, title, fig):
    return {"id": fid, "group": group, "title": title, "svg": _svg(fig)}


# =================================================================== general
MODULES = [
    {"id": "vehicle", "name": "Vehicle and power architecture", "status": "available"},
    {"id": "performance", "name": "Performance and route simulation", "status": "available"},
    {"id": "thermal", "name": "Thermal validation (part of Performance)", "status": "available"},
    {"id": "harmonics", "name": "Harmonics, network and EMC", "status": "available"},
    {"id": "auxiliaries", "name": "Auxiliary balance", "status": "available"},
    {"id": "battery", "name": "Battery balance", "status": "on hold"},
    {"id": "schematics", "name": "Schematics", "status": "available (low-voltage DC network)"},
]


def info() -> dict:
    return {"version": __version__, "format_version": FORMAT_VERSION, "modules": MODULES,
            "examples": [{"name": p.stem.replace("_", " "), "file": p.name} for p in files_in(EXAMPLES, "project")],
            "file_types": {k: {"ext": v[0], "accept": accept(k), "label": v[2]} for k, v in KINDS.items()}}


def library() -> dict:
    from ..vehicle.cables import library as cable_library
    from ..vehicle.resistance import catalogue as resistance_catalogue
    return {**_library(), "cables": cable_library(),
            "perf_requirement_types": REQUIREMENT_TYPES, "perf_field_labels": FIELD_LABELS, "perf_brakes": BRAKES,
            "perf_curves_default": pcurves.DEFAULTS, "perf_curves_labels": pcurves.LABELS,
            "case_fields": CASE_FIELDS, "case_choices": CHOICES, "case_default": DEFAULT_CASE,
            "resistance_formulas": resistance_catalogue(),                 # REQ-VEH-098
            "emc_quantities": emc_mod.QUANTITIES, "emc_units": list(emc_mod.UNITS), "emc_filters": emc_mod.FILTERS}


def vehicle_cables(project: dict) -> dict:
    """Power cables of the architecture with their equivalent R, L, C (REQ-VEH-031)."""
    from ..vehicle.cables import cables, settings
    return {"cables": _user(cables, project.get("architecture")), "settings": settings(project.get("architecture"))}


def cable_types_save(types: list) -> dict:
    """The user's own cable types, kept in the user folder (REQ-VEH-030)."""
    from ..vehicle.cables import save_user_types
    return {"cables": _user(save_user_types, types)}


def new_project(vtype: str | None = None) -> dict:
    """A new project; with a vehicle type (REQ-VEH-087) its vehicle starts with the typical layout of the type."""
    from ..vehicle import types as vtypes
    if vtype and vtype not in vtypes.TYPES:
        raise UserError(f"Unknown vehicle type «{vtype}»")
    return {"project": empty_project(tracks=True, vtype=vtype), "filename": "project.yaml", "notes": []}


def vehicle_types(project: dict | None = None) -> dict:
    """The vehicle types for «New project» and the Vehicle pages (REQ-VEH-087), with the one that best fits the
    layout of the project when it has no type yet."""
    from ..vehicle import types as vtypes
    lay = ((project or {}).get("vehicle") or {}).get("layout")
    return {"types": vtypes.listing(), "guess": vtypes.guess(lay) if lay else None}


def _opened(d) -> dict:
    p = _user(normalize, d)
    return {"project": p, "notes": p.pop("_migration_notes", [])}


def load_example(file: str) -> dict:
    p = EXAMPLES / Path(file).name
    if not p.is_file():
        raise UserError(f"Example {file} does not exist")
    return {**_opened(yaml.safe_load(p.read_text(encoding="utf-8"))), "filename": with_ext(p.name, "project")}


def parse_yaml(text: str) -> dict:
    try:
        d = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise UserError(f"Invalid YAML: {exc}") from None
    if not isinstance(d, (dict, list)):
        raise UserError("The text does not contain a YAML object")
    return d


def open_project(text: str) -> dict:
    return _opened(parse_yaml(text))


def dump_yaml(obj) -> str:
    if isinstance(obj, dict):
        obj = {k: v for k, v in obj.items() if not str(k).startswith("_")}
    return yaml.safe_dump(obj, allow_unicode=True, sort_keys=False, default_flow_style=None, width=110)


def _b64(s: str) -> bytes:
    try:
        return base64.b64decode(s.split(",", 1)[-1])
    except (ValueError, TypeError):
        raise UserError("Invalid file") from None


# =================================================================== vehicle
def vehicle_line_voltage(project: dict) -> dict:
    """Data of Vehicle → Line voltage (REQ-VEH-101): calculated reference (100 %), thresholds, EN 50163 systems, typical
    diagram for the thresholds and any error of the curves."""
    from ..vehicle import linevoltage as lv
    veh = project.get("vehicle") or {}
    out = {"systems": {k: dict(zip(lv.THRESHOLDS, v)) for k, v in lv.SYSTEMS.items()}, "curves": list(lv.CURVES),
           "labels": lv.CURVE_LABELS, "errors": []}
    U_pant = None
    try:
        lv_hand = (veh.get("line_voltage") or {}).get("reference_kW") if isinstance(veh.get("line_voltage"), dict) else None
        bare = {**project, "vehicle": {**veh, "line_voltage": {"reference_kW": lv_hand}}}   # even with a wrong curve
        cap = capability(bare, str((veh.get("load_cases") or ["AW0"])[0]), None)
        P_ref = cap.P_ref
        v = np.linspace(0.05, max(cap.v_max, 1.0), 1500)
        P_brake = float(np.max(cap.electric_brake(v, healthy=True) * v))           # peak electric brake at the wheel
        P_chop = min(cap.P_chopper, P_brake * cap.eta_brake)
        out.update(P_calc_kW=round(cap.P_ref_calc() / 1e3, 1), n_motors=len(cap.drives_all), U_pantograph=cap.U_line,
                   brake_pct=round(100 * P_brake / P_ref) if P_ref else 100,
                   chopper_pct=round(100 * P_chop / P_ref) if P_ref else 100)
        U_pant = cap.U_line
    except (ValueError, KeyError, TypeError) as exc:
        out.update(P_calc_kW=None, n_motors=0)
        out["errors"].append(str(exc))
    out["U"] = lv.thresholds(veh, U_pant)
    out["typical"] = lv.typical(out["U"], out.get("brake_pct") or 100, out.get("chopper_pct") or 100)
    for k in lv.CURVES:
        try:
            lv.curve(veh, k)
        except ValueError as exc:
            out["errors"].append(str(exc))
    return out


def vehicle_info(project: dict, load: str | None = None, mode: str | None = None) -> dict:
    """Layout drawing data, masses, motors, failure choices and any architecture error."""
    veh = project["vehicle"]
    sync_axles(veh)
    errors = []
    g = Graph.from_architecture(project.get("architecture"))
    try:
        ds = drives(g)
    except ValueError as exc:
        ds, errors = [], [str(exc)]
    from ..vehicle.genset import gensets
    errors += gensets(g)[1]                                  # REQ-VEH-057: incomplete diesel gensets
    motored = {d.axle: d.name for d in ds}
    braked = {}
    for b in g.of_type("friction_brake"):
        braked[str(b["params"].get("bogie") or "")] = b["name"]
    cars = []
    names = car_names(veh.get("layout"))
    n_cars = len(veh["layout"]["cars"])
    bat_car = {}                                             # REQ-PERF-101: traction batteries on their car (else the first)
    for n in g.of_type("traction_battery"):
        try:
            k = int(float(n["params"].get("car") or 1))
        except (TypeError, ValueError):
            k = 1
        bat_car.setdefault(k if 1 <= k <= n_cars else 1, []).append({"id": n["id"], "name": n["name"]})
    for c, car in enumerate(veh["layout"]["cars"], start=1):
        bog = []
        for b, n in enumerate(car.get("bogies") or [], start=1):
            bid = f"{c}.{b}"
            bog.append({"id": bid, "friction": braked.get(bid), "axles": [
                {"id": f"{bid}.{a}", "motor": motored.get(f"{bid}.{a}")} for a in range(1, int(n) + 1)]})
        cars.append({"index": c, "name": names[c - 1], "bogies": bog, "shared_next": bool(car.get("shared_next")),
                     "components": [n["name"] for n in g.nodes.values() if str(n["params"].get("car", "")) == str(c)
                                    and n["type"] in ("pantograph", "aux_converter")], "batteries": bat_car.get(c, [])})
    mass = []
    for L in veh.get("load_cases") or []:
        try:
            m, meq = masses(veh, L)
            mass.append({"load": L, "mass_t": _num(m / 1e3, 2), "mass_eq_t": _num(meq / 1e3, 2),
                         "motored_t": _num(sum(float(veh["axles"][a]["mass_t"][L]) for a in motored), 2)})
        except ValueError as exc:
            errors.append(str(exc))
    ax_ids = {a.id for a in axles_of(veh.get("layout"))}
    for d in ds:
        if d.axle not in ax_ids:
            errors.append(f"Motor «{d.name}» drives axle {d.axle}, which is not in the layout")
    from ..vehicle.resistance import equivalents                       # REQ-VEH-098 (2)
    try:
        res = equivalents(veh, {x["load"]: float(x["mass_t"] or 0) for x in mass})
    except ValueError as exc:
        res = {"error": str(exc)}
    # REQ-VEH-091: the axles whose motor is out of traction in each mode (motors shown isolated in the 3D view)
    from ..vehicle.powertrain import availability
    off = {}
    if ds:
        for m in veh.get("modes") or []:
            try:
                av = availability(g, set(m.get("failed") or []), {"line", "ess", "diesel"})
                off[str(m.get("id"))] = sorted(d.axle for d in ds if d.id not in av.traction)
            except Exception:                                   # noqa: BLE001  a broken architecture shows no mode
                pass
    return {"cars": cars, "masses": mass, "axles": [a.id for a in axles_of(veh.get("layout"))], "resistance": res,
            "type": veh.get("type"), "modes_off": off,
            "modes": [{"id": m.get("id"), "name": m.get("name")} for m in veh.get("modes") or []],
            "bogies": bogies_of(veh.get("layout")), "car_names": names,
            "motors": [{"id": d.id, "name": d.name, "axle": d.axle, "inverter": (g.nodes.get(d.inverter) or {}).get("name"),
                        "ratio": d.ratio, "D_mm": d.D * 1e3, "v_max_kmh": _num(d.v_max * KMH, 1)} for d in ds],
            "components": component_choices(g), "errors": errors}


@_themed
def perf_curves(project: dict, load: str, mode: str | None) -> dict:
    """Effort curves of the vehicle for Performance → Static requirements (REQ-PERF-061), limited by the catenary
    current for several line voltages (REQ-PERF-062), for n vehicles in multiple traction (REQ-PERF-056)."""
    cs = _user(pcurves.settings, project)
    cap = _user(capability, project, load, mode, vehicles=cs["vehicles"], towed_static_t=cs["towed_static_t"],
                towed_dynamic_t=cs["towed_dynamic_t"])           # REQ-PERF-064
    cv = _user(pcurves.compute, project, cap, load, mode)
    n, Us = cv["n"], cv["voltages"]
    who = f"{n} vehicles" if n > 1 else "vehicle"
    head = f"{cap.mode.get('name')} · {load} · μ {cap.mu_t:.2f} / {cap.mu_b:.2f}" + (f" · {n} vehicles" if n > 1 else "")
    figs = [_fig("effort", "Curves", f"Effort and power at the wheel of the {who}",
                 pplots.plot_effort({"v_kmh": cv["v_kmh"], **cv["train"]}, head, cv["limited"]))]
    figs.append(_fig("current", "Curves", f"Line current of the {who} against speed at full traction",   # REQ-PERF-103
                     pplots.plot_line_current(cv["v_kmh"], cv["current"], cv["I_lim_train_A"], head)))
    for i, g in enumerate(cv["acc"]):
        cond = f"gradient {g['gradient']:g} ‰" + (f", traction {g['k']:g} p.u." if g["k"] != 1 else "")
        figs.append(_fig(f"acc{i}", "Curves", f"Acceleration, {cond}" + (", with the required values" if g["points"] else ""),
                         pplots.plot_requirement_acceleration(cv["v_kmh"], g["a"], g["points"], "", g["limited"])))
    v0 = 0.01
    return {"summary": {"mode": cap.mode.get("name"), "load": load, "vehicles": n,
                        "mass_t": _num(cap.m * n / 1e3, 2), "F_start_kN": _num(cap.traction(v0) * n / 1e3, 1),
                        "a0": _num(cap.acceleration(v0), 2), "v_max_kmh": _num(cap.v_max * KMH, 1),
                        "n_traction": len(cap.drives_tr) * n, "n_motors": len(cap.drives_all) * n,
                        "n_regen": len(cap.drives_rg) * n, "n_rheo": len(cap.drives_rh) * n,
                        "friction_kN": _num(float(cap.friction_capacity(0.0)) * n / 1e3, 1),
                        "U_line_V": cap.U_line, "I_lim_vehicle_A": _num(cv["I_lim_vehicle_A"], 0),
                        "n_pant": cap.n_pant, "I_pant_A": _num(cap.I_pant, 0),
                        "line_voltage_table": bool(cap.line_voltage), "a_limit": cv["a_max"] is not None,
                        "a_max_mps2": cv["settings"]["a_max_mps2"]},
            "settings": cv["settings"], "voltages": Us, "speeds": cv["speeds"],
            "rows": [{**r, "limit_from_kmh": _num(r["limit_from_kmh"], 1), "P_wheel_max_kW": _num(r["P_wheel_max_kW"], 0),
                      "effort_kN": [_num(x, 1) for x in r["effort_kN"]], "acc": [_num(x, 2) for x in r["acc"]],
                      "I_line_A": [_num(x, 0) for x in r["I_line_A"]], "I_line_max_A": _num(r["I_line_max_A"], 0),
                      "k_power": _num(r["k_power"], 3), "k_effort": _num(r["k_effort"], 3)}
                     for r in cv["rows"]],
            "figures": figs}


# =================================================================== performance
def perf_stopping(project: dict, cfg: dict | None = None) -> dict:
    """Stopping distances of every mode at each speed (REQ-PERF-077, EN 14531-1)."""
    from ..performance import batch
    from ..performance.static import stopping_table
    cfg = cfg if cfg is not None else ((project.get("performance") or {}).get("stopping") or {})
    try:
        args = batch.stopping_args(project, cfg)
    except (TypeError, ValueError) as exc:
        raise UserError(f"Stopping distances: a value is not a number ({exc})") from None
    out = _user(stopping_table, project, **args)
    for r in out["rows"]:
        for c in r.get("cells", []):
            for k in ("distance_m", "time_s", "mean_decel_mps2"):
                if k in c:
                    c[k] = _num(c[k], 2)
    return out


def perf_static(project: dict, matrix: bool = False) -> dict:
    from ..core import progress
    reqs = project["performance"].get("requirements") or []
    if matrix:                                           # REQ-PERF-105: every requirement at every voltage
        from ..performance.static import evaluate_matrix, matrix_voltages
        Us = matrix_voltages(project)
        mx = evaluate_matrix(project, reqs, Us)
        for m in mx:
            for c in m["cells"]:
                c["value"] = _num(c.get("value"), 3)
        return {"matrix": mx, "voltages": Us, **({"cancelled": True} if progress.cancelled() else {})}
    res = []
    for i, r in enumerate(reqs):                         # REQ-GEN-049: progress, cancel keeps the ones evaluated
        if progress.cancelled():
            break
        progress.step(i, len(reqs), f"Requirement {i + 1} of {len(reqs)} · {r.get('id')}")
        res.append(evaluate(project, r))
    for r in res:
        r["value"] = _num(r.get("value"), 3)
        r["margin_pct"] = _num(r.get("margin_pct"), 1)
    return {"results": res, "n_pass": sum(1 for r in res if r.get("pass")), "n_total": len(res),
            **({"cancelled": True} if progress.cancelled() else {})}


def track_template() -> bytes:
    return template_xlsx(example=True)


def track_parse(b64: str) -> dict:
    tracks = _user(read_track_xlsx, _b64(b64))
    notes = list(dict.fromkeys(t.pop("notice") for t in tracks if t.get("notice")))
    return {"tracks": tracks, "notes": notes}


@_themed
def track_figure(project: dict, track_id: str, mode: str | None = None) -> dict:
    t = _user(batch.find_track, project, track_id)
    v_mode = None
    if mode:
        m = next((x for x in project["vehicle"].get("modes") or [] if x.get("id") == mode), None)
        v_mode = (m or {}).get("v_max_kmh") or None
    return {"figure": _fig(f"track_{t['id']}", "Route", t["name"], pplots.plot_track(t, v_mode))}


def _case_row(r):
    if "error" in r:
        return {**r["case"], "error": r["error"]}
    s = _clean(r["summary"], 3)
    if isinstance(s.get("energy_balance"), dict):                       # REQ-PERF-080
        s["energy_balance"] = _clean(s["energy_balance"], 3)
    return {**r["case"], **s, "sections": [_clean(x, 2) for x in r["sections"]]}


_PERF_LAST: dict = {"key": None, "res": []}


def _perf_key(project: dict) -> str:
    import hashlib
    import json
    sub = {k: project.get(k) for k in ("vehicle", "architecture", "performance")}
    if isinstance(sub.get("performance"), dict):        # REQ-PERF-095: pasted cycles are not an input of the runs
        sub["performance"] = {k: v for k, v in sub["performance"].items() if k != "external_cycles"}
    return hashlib.sha1(json.dumps(sub, sort_keys=True, default=str).encode()).hexdigest()


def _all_cases(project: dict, ids: list | None = None) -> list:
    """The cases for a result that needs all of them (report, export, revision): cancelled → nothing is written."""
    from ..core import progress
    res = batch.run_cases(project, ids)
    progress.check()
    return res


def perf_run(project: dict, ids: list | None = None, focus: str | None = None, fresh: bool = False) -> dict:
    """All cases: summary rows, and the detail of the selected case (REQ-PERF-022). Cancelled in the middle: the cases
    already run, marked ``cancelled`` and not kept as the last run (REQ-GEN-049). Cases that did not change since they
    were last run are reused (REQ-PERF-072); ``fresh`` simulates every case again."""
    from ..core import progress
    if fresh:
        batch.forget()
    stats: dict = {}
    res = batch.run_cases(project, ids, stats=stats)
    stopped = progress.cancelled()
    if not ids and not stopped:
        _PERF_LAST.update(key=_perf_key(project), res=res)
    ok = [r for r in res if "error" not in r]
    out = {"cases": [_case_row(r) for r in res], "run": stats.get("run", 0), "reused": stats.get("reused", 0)}
    if ok:
        sel = next((r for r in ok if r["case"]["id"] == focus), ok[0])
        out["focus"] = sel["case"]["id"]
        out["detail"] = _case_detail(sel)
    if stopped:
        out["cancelled"] = True
    return out


def perf_profile(project: dict) -> dict:
    """Energy of the service profile (REQ-PERF-081) from the cases of the last run (or run now)."""
    from ..performance import energy
    res = _PERF_LAST["res"] if _PERF_LAST["key"] == _perf_key(project) else batch.run_cases(project)
    cfg = (project.get("performance") or {}).get("service_profile") or {}
    try:
        out = energy.profile(res, cfg)
    except (TypeError, ValueError) as exc:
        raise UserError(f"Service profile: a value is not a number ({exc})") from None
    out["cases"] = [_clean(c, 3) for c in out["cases"]]
    return _clean(out, 3)


def perf_case(project: dict, case_id: str) -> dict:
    """Detail of one case of the last run (REQ-PERF-025): selecting a case never runs the batch again; the
    case is simulated on its own only if the data changed since the last run."""
    res = _PERF_LAST["res"] if _PERF_LAST["key"] == _perf_key(project) else []
    r = next((x for x in res if x["case"].get("id") == case_id), None)
    if r is None:
        got = batch.run_cases(project, [case_id])
        if not got:
            raise UserError(f"Case {case_id} not found")
        r = got[0]
    if "error" in r:
        raise UserError(f"{case_id}: {r['error']}")
    return {"focus": case_id, "detail": _case_detail(r)}


def perf_external_read(text: str, kind: str | None = None, roles: list | None = None, units: dict | None = None) -> dict:
    """Columns pasted from Excel (REQ-PERF-095): what each column is, its unit and the cycle in base units."""
    from ..performance import external
    try:
        return external.read(text, kind, roles, units)
    except ValueError as exc:
        raise UserError(str(exc)) from None


def perf_external_compare(project: dict, cycle: dict) -> dict:
    """A pasted cycle against the run of its SimTool case (REQ-PERF-095); the case is taken from the last run, or
    simulated on its own if the data changed."""
    from ..performance import external
    case_id = (cycle or {}).get("case") or ""
    res = _PERF_LAST["res"] if _PERF_LAST["key"] == _perf_key(project) else []
    r = next((x for x in res if x["case"].get("id") == case_id), None)
    if r is None:
        got = batch.run_cases(project, [case_id]) if case_id else []
        if not got:
            raise UserError(f"Case {case_id or '(none)'} not found: choose the SimTool case to compare with")
        r = got[0]
    if "error" in r:
        raise UserError(f"{case_id}: {r['error']}")
    try:
        out = external.compare_battery(project, r, cycle) if (cycle or {}).get("kind") == "battery" else external.compare(r, cycle)
    except (KeyError, TypeError, ValueError) as exc:
        raise UserError(str(exc)) from None
    out["case"] = {"id": case_id, "name": r["case"].get("name") or ""}
    return out


def _case_detail(r) -> dict:
    """Interactive series, timetables and summary of one case (REQ-PERF-022/024)."""
    return {"case": _case_row(r), "series": batch.series(r),
            "labels": {k: {"label": a, "unit": u} for k, (a, u) in batch.SERIES.items()},
            "arrivals": batch.arrival_rows(r), "sections": batch.section_rows(r),
            "stops": [[round(float(a["arrival_s"] if a["arrival_s"] is not None else 0), 2), a["stop"], a["type"]]
                      for a in batch.arrivals(r)],
            "batteries": [_battery_detail(b) for b in r.get("batteries") or []],
            "gensets": _genset_detail(r.get("gensets")), "notes": list(r.get("notes") or []),
            "no_catenary_km": [[round(a / 1e3, 3), round(b / 1e3, 3)] for a, b in r.get("no_catenary_m") or []]}


def _genset_detail(g: dict | None) -> dict | None:
    """The diesel gensets under the run of a case (REQ-VEH-058, REQ-PERF-065): summary, notes and series."""
    if not g:
        return None
    from ..battery import run as brun
    st = g.get("strategy")
    strat = brun.strategy_detail({"strategy": st}) if st else None
    if "error" in g:
        return {"error": g["error"], "strategy": strat}
    t = np.asarray(g["t"], float)
    idx = np.arange(len(t))
    if len(t) > 4000:
        idx = idx[:: int(np.ceil(len(t) / 4000))]
    ser = {"t": t, "notch": g["notch"], "P_dc": np.asarray(g["P_dc"], float) / 1e3, "fuel_L_h": g["fuel_L_h"], "fuel_L": g["fuel_L"]}
    if st is not None and len(st.get("state", [])) == len(t):           # state of the strategy along the run
        ser["state"] = st["state"]
    return {"names": g["names"], "how": g["how"], "vehicles": g["vehicles"], "summary": _clean(g["summary"], 4),
            "per_notch": [_clean(x, 3) for x in g["per_notch"]], "notes": g["notes"], "strategy": strat,
            "series": {k: [round(float(x), 4) for x in np.asarray(v, float)[idx]] for k, v in ser.items()}}


def _battery_detail(b: dict) -> dict:
    """One traction battery under the run of a case (REQ-VEH-044): summary, warnings and series for the plot."""
    from ..battery import run as brun
    if "error" in b:
        return {"node": b["node"], "name": b["name"], "error": b["error"]}
    return {"node": b["node"], "name": b["name"], "model": b["model"], "state": b["state"],
            "share_pct": round(b["share"] * 100, 3), "cooling": b["cooling"], "esc": b.get("esc"), "size": _clean(b["size"], 3),
            "summary": _clean(b["summary"], 4), "notes": b["notes"], "series": brun.series(b),
            "labels": {k: {"label": a, "unit": u} for k, (a, u) in brun.SERIES.items()},
            "limits_traction": b["limits_traction"],
            "limits_note": brun.LIMITING_ESS if b["limits_traction"] else brun.NOT_LIMITING,
            "strategy": brun.strategy_detail(b)}


@_themed
def perf_pdf(project: dict, ids: list | None, content=None, diagram_png: str | None = None, draft: bool = False) -> bytes:
    """``diagram_png``: the power architecture drawn by the application (data URL of a PNG, REQ-PERF-030).
    ``draft``: the preview of a revision (REQ-PERF-069): «DRAFT» on every page, nothing stored."""
    res = _all_cases(project, ids)
    if not res:
        raise UserError("There are no simulation cases to export")
    png = _b64(diagram_png) if diagram_png else None
    return _user(batch.pdf_report, project, res, content, branding.load_theme()[0], png, draft=bool(draft))


def perf_sweep_params(project: dict) -> dict:
    """Parameters that can be swept (REQ-PERF-074)."""
    from ..performance import sweep
    return {"params": sweep.parameters(project), "max": sweep.MAX_VALUES}


@_themed
def perf_sweep(project: dict, param: str, start, stop, n, ids: list | None = None, thermal: bool | None = None,
               battery: bool | None = None) -> dict:
    """A parameter sweep (REQ-PERF-074): the results of every chosen case at every value, and their figure."""
    from ..performance import sweep
    try:
        a, b, k = float(start), float(stop), int(n)
    except (TypeError, ValueError):
        raise UserError("Give numbers for the first value, the last value and how many values") from None
    info = next((x for x in sweep.parameters(project) if x["id"] == param), None)
    if info is None:
        raise UserError("Choose the parameter to sweep")
    out = _user(sweep.run, project, param, a, b, k, ids, thermal, battery)
    label = info["label"].split(": ", 1)[-1]
    out["param"] = {**info, "short": label}
    if out["values"]:
        out["figure"] = _fig("sweep", "Sweep", f"Results against {label}", sweep.figure(out, label, info.get("base")))
    return out


@_themed
def perf_pptx(project: dict, ids: list | None = None) -> bytes:
    """Summary of the cases in PowerPoint (REQ-PERF-073): the results of the last run are reused (REQ-PERF-072)."""
    res = _all_cases(project, ids)
    if not res:
        raise UserError("There are no simulation cases to summarise")
    theme, logo = branding.load_theme()
    png = None
    if theme.get("logo_png"):
        try:
            png = Path(theme["logo_png"]).read_bytes()
        except OSError:
            png = None
    return _user(batch.pptx_summary, project, res, theme, png)


# ------------------------------------------------------------------ report revisions and exports (REQ-PERF-047…049)
def _revs(project: dict) -> list[dict]:
    return list((project.get("performance") or {}).get("revisions") or [])


def perf_revision_preview(project: dict, path: str | None, ids: list | None = None) -> dict:
    """Code the next revision will get and its changes against the previous one, before confirming."""
    from ..performance import revisions as rv
    _user(rv.folder, path)
    res = _all_cases(project, ids)
    if not res:
        raise UserError("There are no simulation cases to export")
    revs = _revs(project)
    snap = rv.snapshot(project, res)
    prev = rv.load_snapshot(path, revs[-1]["code"]) if revs else None
    ch = rv.changes(prev, snap)
    return {"code": rv.next_code([r["code"] for r in revs]), "previous": revs[-1]["code"] if revs else None,
            "changes": ch, "summary": rv.summary(ch), "errors": [f"{r['case']['id']}: {r['error']}" for r in res if "error" in r]}


def perf_revision_create(project: dict, path: str | None, ids: list | None = None, content=None,
                         diagram_png: str | None = None, description: str = "", files: list | None = None) -> dict:
    """«Export report» = a new revision (REQ-PERF-048): the PDF, the motor cycles and every result of the same run,
    stored with their code in the folder next to the project file; returns the new list of revisions."""
    from ..performance import exports
    from ..performance import revisions as rv
    _user(rv.folder, path)
    res = _all_cases(project, ids)
    if not res or not [r for r in res if "error" not in r]:
        raise UserError("No case could be run: nothing to put in a revision")
    revs = _revs(project)
    code = rv.next_code([r["code"] for r in revs])
    snap = rv.snapshot(project, res)
    prev = rv.load_snapshot(path, revs[-1]["code"]) if revs else None
    ch = rv.changes(prev, snap)
    entry = {"code": code, "date": rv.now(), "description": (description or "").strip(), "summary": rv.summary(ch),
             "changes": ch, "compared_with": revs[-1]["code"] if revs else None,
             "cases": [r["case"]["id"] for r in res if "error" not in r]}
    theme = branding.load_theme()[0]
    png = _b64(diagram_png) if diagram_png else None
    pdf = _user(batch.pdf_report, project, res, content, theme, png, code, revs + [entry])
    want = set(files or [])                     # REQ-PERF-053: the PDF always; the Excel files only if chosen
    out = {"pdf": pdf}
    if "cycles" in want:
        out["cycles"] = _user(exports.motor_cycles, project, res, code, theme)
    entry["files"] = _user(rv.write, path, code, out, snap)
    if "results" in want:                        # written afterwards, in the background (REQ-PERF-051)
        entry["files"]["results"] = rv.write_later(path, code, "results",
                                                   lambda: exports.results_excel(project, res, code, theme))
    return {"code": code, "revisions": revs + [entry], "folder": str(rv.folder(path))}


def perf_compare_revision(project: dict, path: str | None, code: str) -> dict:
    """The results now against a stored revision (REQ-PERF-071): for every case in both, the key results then and now
    with the difference, and what changed in the data between them."""
    from ..performance import revisions as rv
    _user(rv.folder, path)
    prev = rv.load_snapshot(path, code)
    if prev is None:
        raise UserError(f"Revision {code}: its stored data could not be read (the revisions folder next to the project)")
    now_ids = [c.get("id") for c in (project.get("performance") or {}).get("cases") or []]
    ids = [i for i in prev.get("order") or [] if i in now_ids]
    res = _all_cases(project, ids) if ids else []
    snap = rv.snapshot(project, res)
    rows = []
    for cid in ids:
        a, b = (prev.get("results") or {}).get(cid) or {}, (snap.get("results") or {}).get(cid) or {}
        for k, (label, unit) in rv.KEY_RESULTS.items():
            x, y = a.get(k), b.get(k)
            d = (y - x) if isinstance(x, (int, float)) and isinstance(y, (int, float)) else None
            rows.append({"case": cid, "key": k, "label": label, "unit": unit, "then": x, "now": y, "diff": d,
                         "diff_pct": (100 * d / x) if d is not None and x else None,
                         "error": a.get("error") or b.get("error")})
    ch = rv.changes(prev, snap)
    return {"code": code, "cases": ids, "rows": rows, "changes": ch, "summary": rv.summary(ch),
            "only_then": [i for i in prev.get("order") or [] if i not in now_ids]}


def perf_revision_state(path: str | None, codes: list) -> dict:
    """State of the full results file of each revision: ready, writing, error or missing (REQ-PERF-051)."""
    from ..performance import revisions as rv
    out = {}
    for c in codes or []:
        try:
            out[c] = rv.file_state(path, c, "results")
        except ValueError:
            out[c] = "missing"
    return {"results": out}


def perf_revision_delete(project: dict, path: str | None, code: str) -> dict:
    from ..performance import revisions as rv
    return {"revisions": _user(rv.delete, project, path, code)}


def perf_revision_file(project: dict, path: str | None, code: str, kind: str) -> bytes:
    from ..performance import revisions as rv
    if kind not in ("pdf", "cycles", "results"):
        raise UserError("Unknown file of a revision")
    f = _user(rv.file_path, path, code, kind)
    if not f.exists() and rv.file_state(path, code, kind) == "writing":
        raise UserError(f"{f.name} is still being written: try again in a moment")
    if not f.exists():
        raise UserError(f"{f.name} is not in {f.parent} any more")
    return f.read_bytes()


def perf_export_check(project: dict, path: str | None) -> dict:
    """Code an export on its own may carry (REQ-PERF-047/049): the latest revision's, only if the results have not
    changed since it; otherwise None and the user is offered a new revision."""
    from ..performance import revisions as rv
    revs = _revs(project)
    if not revs or not path:
        return {"code": None, "latest": revs[-1]["code"] if revs else None, "same": False}
    ids = revs[-1].get("cases") or None
    snap = rv.snapshot(project, _all_cases(project, ids))
    same = rv.same_results(rv.load_snapshot(path, revs[-1]["code"]), snap)
    return {"code": revs[-1]["code"] if same else None, "latest": revs[-1]["code"], "same": same}


def perf_export_file(project: dict, path: str | None, kind: str) -> bytes:
    """Motor cycles (``cycles``) or every result (``results``) exported on their own, with the code of the latest
    revision when the results are the same, never with a code whose report was made from other results."""
    from ..performance import exports
    chk = perf_export_check(project, path)
    revs = _revs(project)
    ids = (revs[-1].get("cases") or None) if chk["code"] else None
    res = _all_cases(project, ids)
    fn = exports.motor_cycles if kind == "cycles" else exports.results_excel
    return _user(fn, project, res, chk["code"], branding.load_theme()[0])


def perf_export(project: dict) -> bytes:
    book = xlsx.Book("Performance results", project, branding.load_theme()[0])
    st = perf_static(project)
    note = {q.get("id"): str(q.get("notes") or "").strip() for q in project["performance"]["requirements"]}   # REQ-PERF-070
    qby = {q.get("id"): q for q in project["performance"]["requirements"]}
    book.table("Static requirements", ["Id", "Requirement", "Type", "Mode", "Power source", "Line voltage (V)", "Value", "Unit",
                                       "Criterion", "Limit", "Margin (%)", "Result", "Notes"],
               [[r["id"], r["name"], REQUIREMENT_TYPES.get(r["type"], {}).get("label", r["type"]),
                 (qby.get(r["id"]) or {}).get("mode", ""),
                 r.get("power_source_label", ""), (qby.get(r["id"]) or {}).get("line_voltage_V") or "nominal", r.get("value"), r.get("unit"), r.get("op"), r["limit"], r.get("margin_pct"),
                 r.get("error") or ("Pass" if r.get("pass") else "Fail"), note.get(r["id"], "")] for r in st["results"]],
               description="Static requirements of the vehicle (acceleration, braking, gradient start…) with their result "
                           "and the power source condition of each one (REQ-PERF-066).",
               kind="summary", widths={2: 44, 3: 34, 4: 22, 13: 50}, status_col=12)
    if (project.get("vehicle") or {}).get("line_voltage", {}).get("curves") and project["performance"]["requirements"]:
        from ..performance.static import evaluate_matrix, matrix_voltages       # REQ-PERF-105: at every voltage
        Us = matrix_voltages(project)
        mx = evaluate_matrix(project, project["performance"]["requirements"], Us)
        book.table("Requirements by voltage", ["Id", "Requirement", "Criterion"] + [f"{u:g} V" for u in Us],
                   [[m["id"], m["name"], f"{'≥' if REQUIREMENT_TYPES.get(m['type'], {}).get('op') == '>=' else '≤'} {m['limit']}"]
                    + [(_num(c["value"], 3) if not c.get("error") else "Error") for c in m["cells"]] for m in mx],
                   description="Every static requirement evaluated at each line voltage of the vehicle (REQ-PERF-105).",
                   kind="summary", widths={2: 44})
    res = _all_cases(project)
    if res:
        book.table("Simulation cases", [lab for _, lab in batch.SUMMARY_COLUMNS],
                   [[_num(v, 3) for v in row] for row in batch.summary_rows(res)],
                   description="One row per simulation case: running times, delays, energy, currents and RMS effort.",
                   kind="summary", widths={2: 34, 3: 22})
        cnotes = [[c.get("id"), c.get("name") or "", str(c.get("notes")).strip()] for c in project["performance"].get("cases") or []
                  if str(c.get("notes") or "").strip()]
        if cnotes:                                              # REQ-PERF-070
            book.table("Case notes", ["Case", "Name", "Notes"], cnotes, description="Notes written on the simulation cases.",
                       kind="summary", widths={2: 34, 3: 70})
        rows = []
        for r in res:
            for x in r.get("sections") or []:
                hms = batch.clock
                rows.append([r["case"]["id"], x["from"], x["to"], x["to_type"], _num(x["distance_m"], 0), hms(x["time_s"]),
                             hms(x["scheduled_s"]), hms(x["delay_s"], True), hms(x["scheduled_arrival_s"]),
                             hms(x["arrival_s"]), hms(x["arrival_diff_s"], True), hms(x["all_out_s"]),
                             _num(x["traction_fraction"], 2), _num(x["coast_from_m"], 0), _num(x["v_max_kmh"], 1),
                             _num(x["dwell_s"], 0)])
        book.table("Sections", ["Case", "From", "To", "Stop type", "Distance (m)", "Running time (hh:mm:ss)",
                                "Target run (hh:mm:ss)", "Run delay (hh:mm:ss)", "Scheduled arrival (hh:mm:ss)",
                                "Arrival (hh:mm:ss)", "Arrival difference (hh:mm:ss)", "All-out (hh:mm:ss)",
                                "Traction fraction", "Coasting from (m)", "v max (km/h)", "Dwell (s)"], rows,
                   description="Every section between two stops of every case, with the timetable (target) and all-out times.")
    return book.to_bytes()


# =================================================================== harmonics
def _build(project: dict):
    case = _user(network_case, project)
    if "conductors" not in case:
        raise UserError("The network needs at least 'conductors' and 'elements'")
    return _user(build_network, case), case.get("analysis") or {}


def harm_vehicle_input(project: dict) -> dict:
    vi = _user(vehicle_input, project)
    out = {k: _num(vi[k], 4) for k in ("U_nom_V", "R_ohm", "L_mH", "C_mF", "cables")}
    out.update({"resonance_Hz": _num(vi["resonance_Hz"], 2), "reducible": vi["reducible"], "steps": vi["steps"],
                "warnings": vi["warnings"]})
    return out


@_themed
def harm_run(project: dict) -> dict:
    net, cfg = _build(project)
    res = _user(run_network, net, cfg)
    h = res.harmonic
    out = {"summary": res.summary(), "dc": None, "receivers": [], "figures": [], "emc": [],
           "n_freqs": int(len(h.freqs)), "f_max": _num(h.freqs.max() if h.freqs.size else 0, 0),
           "warnings": list(res.warnings)}
    f0 = float((project["harmonics"].get("grid") or {}).get("f_Hz", 50))
    if res.dc is not None:
        subs, vehs = [], []
        for s in net.of_type(Substation):
            r = res.dc.element(s.name)
            subs.append({"name": s.name, "x": s.x, "I": _num(r["I_rectifier"], 1), "U": _num(r["U_out"], 1),
                         "on": bool(r["conducting"]), "U_neg": _num(r["U_negative_earth"], 2)})
        for v in net.of_type(Vehicle):
            r = res.dc.element(v.name)
            vehs.append({"name": v.name, "x": v.x, "U": _num(r["U_pantograph"], 1), "I": _num(r["I_pantograph"], 1),
                         "P_kW": _num(r["P"] / 1e3, 1), "U_rail": _num(r["U_rail_earth"], 2)})
        out["dc"] = {"converged": res.dc.converged, "iterations": res.dc.iterations, "substations": subs, "vehicles": vehs}
        out["figures"].append(_fig("dc", "DC load flow", "DC voltage profile", plotting.plot_dc_profile(net, res.dc)))
    for v in net.of_type(Vehicle):
        e = h.element(v.name)
        out["figures"].append(_fig(f"vi_{v.name}", "Vehicle spectra", f"Pantograph current of {v.name}",
                                   plotting.plot_spectrum(h.freqs, e["I_pantograph"], f"Pantograph current of {v.name}",
                                                          "RMS current (A)")))
        dcU = res.dc.element(v.name)["U_pantograph"] if res.dc is not None else 0.0
        out["figures"].append(_fig(f"vu_{v.name}", "Vehicle spectra", f"Pantograph voltage of {v.name}",
                                   plotting.plot_waveform_from_harmonics(dcU, h.freqs, e["U_pantograph"], f0,
                                                                         f"Pantograph voltage of {v.name} (DC + harmonics)",
                                                                         "Voltage (V)")))
    for rx in net.of_type(TrackCircuitReceiver):
        i = np.abs(h.element(rx.name)["I_receiver"]) * 1e3
        top = np.argsort(i)[::-1][:8]
        out["receivers"].append({"name": rx.name, "x": rx.x, "max_mA": _num(i.max() if i.size else 0, 3),
                                 "top": [[_num(h.freqs[k], 0), _num(i[k], 3)] for k in top]})
        out["figures"].append(_fig(f"rx_{rx.name}", "Track circuits", f"Current in receiver {rx.name}",
                                   plotting.plot_spectrum(h.freqs, h.element(rx.name)["I_receiver"] * 1e3,
                                                          f"Current in receiver {rx.name}", "RMS current (mA)")))
    for s in net.of_type(Substation):
        if s._ideal or not s._conducting:
            continue
        out["figures"].append(_fig(f"ss_{s.name}", "Substations", f"Output current of {s.name}",
                                   plotting.plot_spectrum(h.freqs, h.element(s.name)["I_out"],
                                                          f"Output current of {s.name}", "RMS current (A)")))
        out["figures"].append(_fig(f"rect_{s.name}", "Substations", f"Rectifier voltage of {s.name}",
                                   plotting.plot_rectifier(s)))
    view = cfg.get("impedance_view") or {}
    for name, (f, Z) in res.scans.items():
        out["figures"].append(_fig(f"z_{name}", "Impedances", name,
                                   plotting.plot_impedance(f, Z, name, quantity=view.get("quantity", "impedance"),
                                                           scale=view.get("scale", "linear"))))
    for p in cfg.get("profiles") or []:
        try:
            fig = plotting.plot_harmonic_profile(h, p["conductor"], float(p["f_Hz"]))
        except (KeyError, ValueError, TypeError) as exc:
            out["warnings"].append(f"Profile «{p.get('conductor')} at {p.get('f_Hz')} Hz» skipped: "
                                   f"{str(exc).strip(chr(39))}. Fix or remove it in Network → Analysis.")
            continue
        out["figures"].append(_fig(f"prof_{p['conductor']}_{p['f_Hz']}", "Profiles", f"{p['conductor']} at {p['f_Hz']} Hz", fig))
    reqs = (project.get("emc") or {}).get("requirements") or []
    ev = emc_mod.evaluate_model(net, h, reqs)
    out["emc"] = _clean_eval(ev)
    for e in ev:
        out["warnings"].extend(e.get("warnings") or [])
    for e, r in zip(ev, reqs):
        q = emc_mod.QUANTITIES.get(r.get("quantity"), {})
        for t in e.get("targets", []):
            vals = [emc_mod.to_unit(abs(x), r.get("unit", "A")) for x in h.element(t["target"])[q["key"]]]
            out["figures"].append(_fig(f"emc_{r['id']}_{t['target']}", "EMC requirements", f"{r['id']} · {t['target']}",
                                       plotting.plot_spectrum_limits(h.freqs, np.array(vals), r,
                                                                     f"{r['id']} {r.get('name', '')} · {t['target']}",
                                                                     f"{q.get('label', '')} ({r.get('unit')})")))
    return out


def _clean_eval(ev):
    for e in ev:
        if e.get("worst_margin_dB") is not None:
            e["worst_margin_dB"] = _num(e["worst_margin_dB"], 2)
        for t in e.get("targets", []) + ([{"bands": e["bands"]}] if "bands" in e else []):
            for b in t["bands"]:
                b["value"] = _num(b["value"], 4)
                b["margin_dB"] = _num(b["margin_dB"], 2)
                if "t_worst_s" in b:
                    b["t_worst_s"] = _num(b["t_worst_s"], 3)
    return ev


@_themed
def harm_vehicle(project: dict, name: str, quantity: str = "impedance", scale: str = "linear") -> dict:
    net, _ = _build(project)
    try:
        v = net.element(name)
    except KeyError as exc:
        raise UserError(str(exc)) from None
    if not isinstance(v, Vehicle):
        raise UserError(f"{name} is not a vehicle")
    f = np.logspace(1, 4, 300)
    figs, res_f = [], None
    if v.admittance is not None:
        Zv = np.array([v.admittance.Z(fi) for fi in f])
        lab = "admittance" if quantity == "admittance" else "impedance"
        figs.append(_fig("zveh", "", f"Input {lab} of {name}",
                         plotting.plot_impedance(f, Zv, f"Input {lab} of {name}", quantity=quantity, scale=scale)))
        res_f = float(f[int(np.argmin(np.abs(Zv)))])
        res_f = _user(vehicle_input, project)["resonance_Hz"] or res_f         # exact resonance of the input circuit
    Zn = HarmonicSolver(net).impedance_scan(f, name)
    nl = "Network admittance" if quantity == "admittance" else "Network impedance"
    figs.append(_fig("znet", "", f"{nl} seen by {name}",
                     plotting.plot_impedance(f, Zn, f"{nl} seen by {name}", quantity=quantity, scale=scale)))
    return {"name": name, "resonance_Hz": _num(res_f, 1), "figures": figs}


def harm_export_zip(project: dict) -> bytes:
    net, cfg = _build(project)
    with tempfile.TemporaryDirectory() as tmp:
        res = _user(run_network, net, cfg)
        out = Path(tmp) / "results"
        write_outputs(res, cfg, out, plots=True)
        (out / "project.simtool").write_text(dump_yaml(project), encoding="utf-8")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for p in sorted(out.iterdir()):
                z.write(p, p.name)
        return buf.getvalue()


# =================================================================== measurements and EMC
def _meas_loaded(handle: str) -> dict:
    """A registered measurement file and its variables; the handle is dropped if the file cannot be read."""
    try:
        cols = measurement.columns({"handle": handle})
    except ValueError as exc:
        measurement._STORE.pop(handle, None)
        raise UserError(str(exc)) from None
    return {"measurement": measurement.info(handle), "columns": cols}


def meas_example() -> dict:
    return _meas_loaded(measurement.from_text(measurement.example_csv(), "example_measurement.csv"))


def meas_upload(stream, length: int, name: str) -> dict:
    """A measurement file uploaded once as binary (REQ-EMC-010): streamed to a temporary file, then listed."""
    return _meas_loaded(_user(measurement.receive, stream, length, name))


def meas_open(path: str) -> dict:
    """A measurement file opened by its path (desktop application, REQ-EMC-010): read in place, no copy."""
    return _meas_loaded(_user(measurement.register, path))


@_themed
def meas_columns(m: dict) -> dict:
    """Variables of a measurement file (CSV or .mat) to choose the time vector and the channel (REQ-EMC-007)."""
    return _user(measurement.columns, m)


@_themed
def _fmax(v) -> float | None:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if v > 0 else None


def meas_analyse(project: dict, m: dict) -> dict:
    reqs = (project.get("emc") or {}).get("requirements") or []
    q = m.get("quantity") or "line_current"
    sel = [r for r in reqs if (not m.get("requirement") or r.get("id") == m.get("requirement")) and r.get("quantity") == q]
    src = m if (m.get("handle") or m.get("data") or m.get("time") or m.get("fs")) else m.get("text", "")
    a = _user(measurement.analyse, src, m.get("channel"), float(m.get("scale") or 1),
              float(m.get("window_s") or 0.5), float(m.get("overlap") or 0.5), m.get("window", "hann"), sel)
    unit = m.get("unit") or "A"
    sp = a["spectra"]
    req_plot = next((r for r in sel if r.get("unit") in ("A", "mA", "V", "mV")), None) if sel else None
    sc = emc_mod.UNITS.get(req_plot["unit"], ("", 1.0))[1] if req_plot else 1.0
    ylab = f"{a['channel']} RMS ({req_plot['unit'] if req_plot else unit})"
    figs = [_fig("sig", "Measurement", "Measured signal", plotting.plot_signal(a["t"], a["x"], f"Signal: {a['channel']}",
                                                                               f"{a['channel']} ({unit})")),
            _fig("fft", "Measurement", "Spectrum of the measurement",
                 plotting.plot_measured_spectrum(sp["f"], sp["mean"], sp["max"],
                                                 f"FFT · {m.get('window', 'hann')} window of {sp['n'] / sp['fs']:.2f} s, "
                                                 f"{len(sp['windows'])} windows", ylab, req_plot, sc,
                                                 f_max=_fmax(m.get("f_max_Hz"))))]
    mx = sp["max"]
    peaks = np.where((mx[1:-1] > mx[:-2]) & (mx[1:-1] >= mx[2:]))[0] + 1      # local maxima
    top = peaks[np.argsort(mx[peaks])[::-1][:10]]
    return {"channels": a["channels"], "channel": a["channel"], "fs": _num(a["fs"], 1),
            "duration_s": _num(a["duration_s"], 3), "n_windows": int(len(sp["windows"])),
            "df_Hz": _num(sp["fs"] / sp["n"], 4), "dc": _num(sp["mean"][0], 4),
            "peaks": [[_num(sp["f"][k], 2), _num(sp["max"][k], 4)] for k in top],
            "evaluation": _clean_eval(a["evaluation"]), "figures": figs}


# =================================================================== Line Harmonics Report (REQ-HARM-014…021)
def _line_compute(project: dict, m: dict | None):
    reqs = (project.get("emc") or {}).get("requirements") or []
    s = _user(linereport.settings, project)
    meas = None
    if m and (m.get("handle") or m.get("text") or m.get("data")):
        sel = [r for r in reqs if r.get("quantity") == "line_current"
               and (not s.get("requirement") or r.get("id") == s["requirement"])]
        src = m if (m.get("handle") or m.get("data") or m.get("time") or m.get("fs")) else m["text"]
        a = _user(measurement.analyse, src, m.get("channel"), float(m.get("scale") or 1),
                  float(m.get("window_s") or 0.5), float(m.get("overlap") or 0.5), m.get("window", "hann"), sel)
        sp = a["spectra"]
        kind = "mean" if s.get("overlay") == "mean" else "max"
        meas = {"f": sp["f"], "v": sp[kind], "evaluation": a["evaluation"],
                "label": f"Measured ({'mean' if kind == 'mean' else 'max'}): {a['channel']}",
                "source": f"{m.get('name', 'measurement')} · channel {a['channel']} · "
                          f"{'mean' if kind == 'mean' else 'maximum'} over windows"}
    return _user(linereport.compute, project, reqs, meas)


@_themed
def line_report(project: dict, m: dict | None = None) -> dict:
    """Spectrum of the propulsion inverters, H(f) and line current with the evaluation (REQ-HARM-014…021)."""
    res = _line_compute(project, m)
    s, op = res["settings"], res["op"]
    figs = [_fig(fid, "Line Harmonics Report", title, fig) for fid, title, fig in linereport.figures(res)]
    ev = _clean_eval([{**e, "bands": [dict(b) for b in e["bands"]]} for e in res["evaluation"]])
    defaults = linereport.defaults(project)
    return {"settings": {k: (v if not isinstance(v, float) else _num(v, 4)) for k, v in s.items()},
            "defaults": {k: (v if not isinstance(v, float) else _num(v, 4)) for k, v in defaults.items()},
            "op": _clean(op, 4), "f_res": _num(res["f_res"], 2), "sum_factor": _num(res["sum_factor"], 3),
            "operating": linereport.op_rows(res), "lines": linereport.line_rows(res, 15),
            "evaluation": ev, "eval_rows": linereport.eval_rows(res),
            "requirements": [{"id": r.get("id"), "name": r.get("name")} for r in
                             (project.get("emc") or {}).get("requirements") or [] if r.get("quantity") == "line_current"],
            "measured": bool(res.get("measurement")), "figures": [f for f in figs if f["id"] != "cloud"], **_line_hifi(res),
            "sweep": _line_sweep(res)}


def _line_sweep(res: dict) -> dict | None:
    """Every operating point of the envelope for the interactive plot of the page (REQ-HARM-043)."""
    sw = res.get("sweep")
    if not sw:
        return None
    req = linereport.display_req(res)
    unit = req["unit"] if req else "A"

    def sig(v):
        return float(f"{float(v):.4g}")
    pts = []
    for p, row in zip(sw["points"], linereport.point_rows(res)):
        q = {"v": _num(p["speed_kmh"], 2), "e": _num(p["effort_pct"], 1), "rising": p["rising"]}
        if "error" in p:
            pts.append({**q, "error": p["error"]})
        else:
            pts.append({**q, "r": p["range"], "mode": p["mode"], "f1": _num(p["f1_Hz"], 2), "M": _num(p["M"], 3), "I": row[5],
                        "stable": p["stable"], "note": row[7], "f": [round(float(x), 2) for x in p["f"]],
                        "x": [sig(x) for x in linereport.in_unit(p["x"], unit)]})
    crit = sw["critical_band"]
    return {"points": pts, "ranges": sw["ranges"], "unit": "dBµA" if unit == "dBuA" else unit, "db": unit == "dBuA",
            "limits": [{k: float(b[k]) for k in ("f_c_Hz", "bw_Hz", "limit")} for b in (req or {}).get("bands") or []],
            "limit_id": req.get("id") if req else None, "rows": linereport.sweep_rows(res),
            "critical": sw["critical"], "corner": res["corner"], "corners": sw["corners"], "n_ok": sw["n_ok"],
            "critical_band": None if not crit else {"req": crit["req"], "f_c_Hz": crit["f_c_Hz"], "value": sig(crit["value"]),
                                                    "margin_dB": None if crit["margin_dB"] > 900 else _num(crit["margin_dB"], 2)},
            "k_i": linereport._ki_row(res["settings"], res["hifi"])[0][1] if res["settings"]["sum"] in ("ki95", "ki995") else None}


def _line_hifi(res: dict) -> dict:
    if "hifi" not in res:
        return {"method": "manual"}
    hr = res["hifi"]
    return {"method": hr["method"], "converters": linereport.conv_rows(res), "conv_head": linereport.CONV_HEAD,
            "conv_list": [{"id": c["id"], "name": c["name"]} for c in hr["converters"]],
            "stability": {"stable": bool(hr["stability"]["stable"]), "detail": hr["stability"]["detail"]},
            "interaction": {"iterations": hr["iterations"], "converged": bool(hr["converged"])},
            "validation": linereport.val_rows(res),
            "limited": [c["name"] for c in hr["converters"] if c["op"] and c["op"].get("torque_limited")]}


def _line_meas(project: dict, m: dict | None):
    """Measured spectrum (A RMS per line) of the measurement chosen for the Line Harmonics Report."""
    if not (m and (m.get("handle") or m.get("text") or m.get("data"))):
        raise UserError("Load a measurement on the Measurements page first")
    res = _line_compute(project, m)
    if not res.get("measurement"):
        raise UserError("The measurement could not be read")
    return res, res["measurement"]


@_themed
def line_run(project: dict, case_id: str) -> dict:
    """Line current along a Performance case: spectrogram and maximum per band (REQ-HARM-035)."""
    from ..harmonics import hifi
    from ..performance import batch
    s = _user(linereport.settings, project)
    case = next((c for c in (project.get("performance") or {}).get("cases") or [] if c.get("id") == case_id), None)
    if case is None:
        raise UserError(f"Simulation case {case_id} not found")
    res = _user(batch.run_case, project, case)
    out = _user(hifi.along_run, project, res, s, 40)
    import matplotlib.pyplot as plt
    from ..harmonics import plotting
    fig, (a1, a2) = plotting._fig(2, h=3.0, sharex=False)
    S_ = np.maximum(out["spectrogram"], 1e-6)
    im = a1.pcolormesh(out["f"], out["t"], 20 * np.log10(S_ / 1e-6), shading="nearest", cmap="viridis")
    a1.set_ylabel("Time (s)")
    a1.set_xlabel("Frequency (Hz)")
    a1.set_title(f"Line current along {case_id} (dBµA per {out['bin_Hz']:g} Hz band)", fontsize=11, loc="left")
    fig.colorbar(im, ax=a1, label="dBµA")
    a2.semilogy(out["f"][1:], np.maximum(out["max"][1:], 1e-9), color=plotting.SERIES[0], lw=1)
    a2.set_xlabel("Frequency (Hz)")
    a2.set_ylabel("Maximum over the run (A)")
    plt.tight_layout()
    top = np.argsort(-out["max"][1:])[:12] + 1
    rows = [[_num(out["f"][k], 1), _num(out["max"][k], 4), _num(out["t_max"][k], 1)] for k in sorted(top)]
    return {"figures": [_fig("run", "Line Harmonics Report", f"Line current along {case_id}", fig)], "rows": rows,
            "n_points": int(len(out["t"]))}


def line_fit(project: dict, m: dict | None, names: list, bands: list | None = None) -> dict:
    """Adjust uncertain parameters to the measurement (REQ-HARM-036)."""
    from ..harmonics import hifi
    s = _user(linereport.settings, project)
    _, meas = _line_meas(project, m)
    if not names:
        raise UserError("Choose at least one parameter to adjust")
    bad = [n for n in names if n not in hifi.FIT_PARAMS]
    if bad:
        raise UserError(f"Unknown parameters: {', '.join(bad)}")
    r = _user(hifi.fit, project, s, np.asarray(meas["f"], float), np.asarray(meas["v"], float), names, bands or None)
    changes = []
    for n in r["project"]["architecture"]["nodes"]:
        old = next((o for o in project["architecture"]["nodes"] if o["id"] == n["id"]), None)
        for k, v in (n.get("params") or {}).items():
            if old is not None and (old.get("params") or {}).get(k) != v:
                changes.append({"node": n["id"], "name": n.get("name") or n["id"], "key": k, "value": _num(v, 5)})
    return {"names": [hifi.FIT_PARAMS[x][0] for x in names], "factors": [_num(x, 4) for x in r["factors"]],
            "changes": changes, "bands": r["bands"], "error_before_dB": _num(r["rms_error_dB_before"], 2),
            "error_after_dB": _num(r["rms_error_dB_after"], 2)}


def line_pdf(project: dict, m: dict | None = None) -> bytes:
    figstyle.apply_palette()
    return _user(linereport.pdf, project, _line_compute(project, m), branding.load_theme()[0])


def line_excel(project: dict, m: dict | None = None) -> bytes:
    return _user(linereport.excel, project, _line_compute(project, m), branding.load_theme()[0])


def emc_export(project: dict, m: dict | None) -> bytes:
    reqs = (project.get("emc") or {}).get("requirements") or []
    model_eval = None
    if project.get("harmonics"):
        net, cfg = _build(project)
        res = _user(run_network, net, cfg)
        model_eval = emc_mod.evaluate_model(net, res.harmonic, reqs)
    meas_eval, info_ = None, ""
    if m and (m.get("handle") or m.get("text") or m.get("data")):
        src = m if (m.get("handle") or m.get("data") or m.get("time") or m.get("fs")) else m["text"]
        a = _user(measurement.analyse, src, m.get("channel"), float(m.get("scale") or 1),
                  float(m.get("window_s") or 0.5), float(m.get("overlap") or 0.5), m.get("window", "hann"), reqs)
        meas_eval, info_ = a["evaluation"], f"{m.get('name', 'measurement')} · channel {a['channel']}"
    return emc_xlsx.export(reqs, model_eval, meas_eval, project, info_)


def emc_import(name: str, data: str) -> dict:
    """Requirement set from a YAML set file or an Excel workbook (REQ-EMC-005)."""
    stem = Path(name or "set").stem.replace("_", " ")
    if (name or "").lower().endswith((".yaml", ".yml")):
        text = _b64(data).decode("utf-8") if data.startswith("data:") else data
        set_name, reqs = _user(emc_xlsx.set_from_yaml, text, stem)
    else:
        reqs = _user(emc_xlsx.import_requirements, _b64(data), stem)
        set_name = stem
    return {"set": set_name, "requirements": reqs}


def emc_set_file(project: dict, set_name: str) -> bytes:
    reqs = [r for r in (project.get("emc") or {}).get("requirements") or [] if (r.get("set") or "") == (set_name or "")]
    if not reqs:
        raise UserError(f"No requirements in the set «{set_name}»")
    return emc_xlsx.set_to_yaml(set_name or "Project requirements", reqs).encode("utf-8")


# =================================================================== architecture layout
def arch_arrange(project: dict) -> dict:
    return {"architecture": arrange(json_copy(project))}


def arch_quick_build(project: dict, options: dict | None = None) -> dict:
    """Typical architecture drawn from the layout (REQ-VEH-063): the new architecture, its summary and the modes
    with the failed components that no longer exist removed."""
    from ..vehicle import quickbuild
    arch = quickbuild.build(project, options)
    vehicle = json_copy(project["vehicle"])
    p = {"vehicle": vehicle}
    removed = quickbuild.clean_modes(p, arch) if (project.get("architecture") or {}).get("nodes") else 0
    return {"architecture": arch, "summary": quickbuild.summary(arch), "modes": vehicle.get("modes") or [],
            "modes_cleaned": removed, "default_motored": quickbuild.default_motored(project["vehicle"]["layout"])}


def arch_quick_preview(project: dict, options: dict | None = None) -> dict:
    """Summary line of the quick build for these options, or the reason it cannot be built."""
    from ..vehicle import quickbuild
    try:
        return {"summary": quickbuild.summary(quickbuild.build(project, options)), "error": None}
    except ValueError as exc:
        return {"summary": "", "error": str(exc)}


def vehicle_modes(project: dict) -> dict:
    """What remains in every mode (REQ-VEH-068)."""
    from ..vehicle import modes as vmodes
    return {"modes": vmodes.overview(project)}


def vehicle_typical_modes(project: dict) -> dict:
    """Typical single-failure degraded modes not yet in the project (REQ-VEH-069)."""
    from ..vehicle import modes as vmodes
    return {"modes": vmodes.typical(project)}


def vehicle_reorder(project: dict, order: list) -> dict:
    """The project with its cars in a new order, every reference following them (REQ-VEH-099)."""
    from ..vehicle.reorder import reorder
    return {"project": reorder(project, order)}


def motor_curves(project: dict, node: str) -> dict:
    """Torque–speed curve and wheel effort of one traction motor of the architecture (REQ-VEH-070)."""
    from ..vehicle.motor import curves
    g = Graph.from_architecture(project.get("architecture"))
    m = g.nodes.get(node)
    if not m or m["type"] != "traction_motor":
        raise ValueError(f"No traction motor «{node}» in the architecture")
    mech = g.reach(node, set(), g.mech)
    gb = next((g.nodes[i] for i in mech if g.nodes[i]["type"] == "gearbox"), None)
    ws = next((g.nodes[i] for i in mech if g.nodes[i]["type"] == "wheelset"), None)
    r = curves(m, gb, ws)
    r["gearbox"] = gb["name"] if gb else None
    r["wheelset"] = ws["name"] if ws else None
    return r


def json_copy(d):
    import json
    return json.loads(json.dumps(d))


# =================================================================== auxiliary balance
def _r(v, nd=1):
    return round(float(v), nd) if v is not None else None


def aux_info(project: dict, mode: str | None = None, case: str | None = None) -> dict:
    p = json_copy(project)
    aux = sync_buses(p)
    modes, cases = aux["modes"], aux["cases"]
    m = next((x for x in modes if x["id"] == mode), modes[0])
    c = next((x for x in cases if x["id"] == case), cases[0])
    ev = aux_model.evaluate(p, m, c)
    summary = []
    for r in aux_model.evaluate_all(p):
        summary.append({"mode": r["mode"]["id"], "case": r["case"]["id"], "converters": [
            {"id": x["id"], "S_kVA": _r(x["S_VA"] / 1e3, 1), "P_kW": _r(x["P_W"] / 1e3, 1), "util_pct": _r(x["utilisation"] * 100, 0),
             "pass": x["pass"], "out": x["out"]} for x in r["converters"]], "unfed": len(r["unfed"])})
    for row in ev["rows"]:
        for k in ("P_W", "S_VA", "Q_var", "P_total_W", "Q_total_var"):
            row[k] = _r(row[k], 1)
        row["cos_phi"] = _r(row["cos_phi"], 3)
    for x in ev["converters"]:
        for k in ("P_W", "Q_var", "S_VA", "S_rated_VA", "P_rated_W"):
            x[k] = _r(x[k], 0)
        x["utilisation"] = _r(x["utilisation"], 4)
        x["margin_pct"] = _r(x["margin_pct"], 1)
        x["cos_phi"] = _r(x["cos_phi"], 3)
    for b in ev["buses"]:
        for k in ("P_W", "Q_var", "S_VA"):
            b[k] = _r(b[k], 0)
    return {"auxiliaries": aux, "converters": aux_model.converters(p), "mode": m["id"], "case": c["id"],
            "evaluation": {k: ev[k] for k in ("rows", "converters", "buses", "unfed", "feeding", "cars")},
            "summary": summary, "warnings": aux_model.validate(p),
            "car_names": __import__("simtool.vehicle.layout", fromlist=["car_names"]).car_names(p["vehicle"]["layout"])}


def aux_export(project: dict) -> bytes:
    t = branding.load_theme()[0]
    return _user(aux_report.export, project, t, t.get("logo_png"))


def aux_pdf(project: dict, diagram_png: str | None = None) -> bytes:
    """Auxiliary balance report (REQ-AUX-031); ``diagram_png``: the single-line diagram drawn by the application."""
    t = branding.load_theme()[0]
    p = json_copy(project)
    sync_buses(p)
    return _user(aux_report.pdf, p, t, _b64(diagram_png) if diagram_png else None, t.get("logo_png"))


# =================================================================== settings, theme and recent projects
def settings() -> dict:
    branding.upgrade_logo()
    t, logo = branding.load_theme()
    return {"theme": t, "has_logo": logo is not None, "welcome": [f.name for f in branding.welcome_images()],
            "defaults": branding.DEFAULT_COLORS,
            "default_series": branding.DEFAULT_SERIES, "user_dir": str(branding.user_dir()),
            "user_name": branding.user_name(), "computer_user": _computer_user(),
            "font": _font_info()}


def _font_info() -> dict:
    """Company font (REQ-GEN-084): family, files and a small sample drawn with it (PNG data URL)."""
    import base64
    fam, files = branding.font_family(), [f.name for f in branding.font_files()]
    sample = None
    if fam:
        try:
            figstyle.use()
            import matplotlib.pyplot as plt
            fig = plt.figure(figsize=(4.2, 0.9))
            fig.text(0.02, 0.62, "Table 1 — Key results 0123456789", fontsize=13, family=[fam], weight="bold", va="center")
            fig.text(0.02, 0.22, "Speed against time · Energy from the line (kWh)", fontsize=10.5, family=[fam], va="center")
            buf = io.BytesIO()
            fig.savefig(buf, format="png", dpi=110, facecolor="white")
            plt.close(fig)
            sample = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
        except Exception:  # noqa: BLE001 - no sample, the rest still shows
            sample = None
    return {"family": fam, "files": files, "sample": sample}


def _computer_user() -> str:
    import getpass
    try:
        return getpass.getuser()
    except Exception:                                   # no user name on this system
        return ""


def settings_user(name: str = "") -> dict:
    """The name written in the history of the projects (REQ-GEN-063)."""
    _user(branding.save_user_name, name)
    return settings()


def settings_language(ui: str | None = None, reports: str | None = None) -> dict:
    """Language of the interface and of the reports and plots (REQ-GEN-089), kept on this computer."""
    from .. import i18n
    c = i18n.save(ui, reports)
    return {**c, "plots": i18n.report_lang()}


def settings_save(company=None, colors=None, series=None, logo_size=None) -> dict:
    _user(branding.save_theme, company, colors, series, logo_size)
    return settings()


def settings_welcome(action: str, data: str = "", name: str = "", order: list | None = None) -> dict:
    """Images of the welcome screen (REQ-GEN-041): add, remove or order them."""
    if action == "add":
        _user(branding.add_welcome_image, data, name)
    elif action == "remove":
        branding.remove_welcome_image(name)
    elif action == "order":
        branding.order_welcome_images(order or [])
    return settings()


def settings_font(action: str, data: str = "", name: str = "") -> dict:
    """Company font of the reports and plots (REQ-GEN-084): add one file or remove them all."""
    if action == "add":
        _user(branding.add_font, data, name)
    elif action == "remove":
        branding.remove_fonts()
    else:
        raise UserError(f"Unknown font action «{action}»")
    from ..core import figstyle
    figstyle.use()
    return settings()


def settings_logo(png: str, svg: str | None = None) -> dict:
    _user(branding.save_logo, png, svg)
    return settings()


def settings_reset(logo: bool = True, colors: bool = True) -> dict:
    branding.reset_theme(logo, colors)
    return settings()


def settings_import(text: str) -> dict:
    try:
        d = parse_yaml(text)
    except UserError:
        raise
    if not isinstance(d, dict) or "colors" not in d:
        raise UserError("The file is not a simtool theme")
    return settings_save(d.get("company"), d.get("colors"), d.get("series"), d.get("logo_size"))


def _thumb(text: str) -> dict:
    """Vehicle of a project file as a thumbnail (REQ-GEN-070, 078): per car, per bogie, 1 for a motored axle, 0
    otherwise (``axles``), with the type, the livery and the shared bogies for the 3D picture."""
    project = open_project(text)["project"]
    info = vehicle_info(project)
    veh = project.get("vehicle") or {}
    return {"axles": [[[1 if a.get("motor") else 0 for a in b["axles"]] for b in c["bogies"]] for c in info["cars"]],
            "type": veh.get("type"), "livery": veh.get("livery") or {},
            "shared": [bool(c.get("shared_next")) for c in info["cars"]], "names": [c["name"] for c in info["cars"]]}


def recent_list() -> dict:
    """Recent projects with the thumbnail of their vehicle, worked out once per entry and kept in the index."""
    out, new = [], {}
    for r in branding.recent():
        if not isinstance(r.get("thumb"), dict):                 # REQ-GEN-078: older entries kept only the axles
            try:
                r["thumb"] = _thumb(branding.recent_text(r["file"]))
            except Exception:                                   # noqa: BLE001  an unreadable copy has no thumbnail
                r["thumb"] = None
            new[r["file"]] = r["thumb"]
        out.append(r)
    if new:
        branding.recent_thumbs(new)
    return {"recent": out}


def recent_forget(file: str) -> dict:
    """Removes a project from the recent list; the project file itself is not deleted (REQ-GEN-076)."""
    entry = _user(branding.forget, file)
    return {"removed": entry.get("name") or file, **recent_list()}


def recent_undo() -> dict:
    _user(branding.restore_removed)
    return recent_list()


def recent_remember(name: str, text: str, summary: str = "", path: str | None = None) -> dict:
    return {"recent": branding.remember(name, text, summary, path=path)}


def recent_open(file: str) -> dict:
    """Reopens a recent project from its own file when it still exists (REQ-GEN-036), else from the local copy."""
    entry = branding.recent_entry(file)
    path = entry.get("path")
    if path and Path(path).is_file():
        out = file_open(path)
        return out
    text = _user(branding.recent_text, file)
    note = [f"The file «{path}» was not found: opened the last copy kept by simtool; Save asks where to save it."] \
        if path else []
    out = {**open_project(text), "filename": entry.get("name") or file, "path": None}
    out["notes"] = out["notes"] + note
    return out


# =================================================================== project files (REQ-GEN-036, REQ-GEN-037)
def file_open(path: str) -> dict:
    from . import files
    text, p = _user(files.read, path)
    return {**open_project(text), "filename": p.name, "path": str(p), "text": text}


def _with_history(obj: dict, hist: dict | None) -> tuple[dict, dict]:
    """The project with its history updated for this save (REQ-GEN-063). ``hist`` = {base, session}: the project when
    the entry of this working session started (JSON text) and the id of that entry."""
    from ..core import history
    if hist is None:
        return obj, {}
    def parsed(x):
        if isinstance(x, str):
            try:
                x = json.loads(x) if x.strip() else None
            except ValueError:
                x = None
        return x if isinstance(x, dict) else None

    try:
        h, sid = history.record(obj, parsed(hist.get("base")), hist.get("session"),
                                saved=parsed(hist.get("saved")) if "saved" in hist else False)
    except Exception as exc:                            # the history never stops a save
        return obj, {"history_error": str(exc)}
    out = dict(obj)
    out["history"] = h
    return out, {"history": h, "session": sid}


def file_save(obj: dict, path: str, summary: str = "", hist: dict | None = None) -> dict:
    from . import files
    obj, extra = _with_history(obj, hist)
    text = dump_yaml(obj)
    out = {**_user(files.save, path, text), **extra}
    files.clear_recovery()
    try:
        branding.remember(out["name"], text, summary, path=out["path"])
    except OSError:
        pass
    return out


def dump_project(obj: dict, hist: dict | None = None) -> dict:
    """Text of the project to save it from the browser (no path), with its history updated (REQ-GEN-063)."""
    if not isinstance(obj, dict) or not hist:
        return {"text": dump_yaml(obj)}
    obj, extra = _with_history(obj, hist)
    return {"text": dump_yaml(obj), **extra}


def history_timeline(project: dict) -> dict:
    """The history of the project with the revisions of the report, newest first (REQ-GEN-063)."""
    from ..core import history
    return {"entries": history.timeline(project), "author": history.default_author()}


def recovery_save(obj: dict, name: str = "", path: str | None = None) -> dict:
    from . import files
    return _user(files.save_recovery, dump_yaml(obj), name, path)


def recovery_get() -> dict:
    from . import files
    r = files.recovery()
    if not r:
        return {"recovery": None}
    try:
        opened = open_project(r["text"])
    except UserError:
        files.clear_recovery()
        return {"recovery": None}
    return {"recovery": {"name": r.get("name"), "path": r.get("path"), "time": r.get("time"),
                         "project": opened["project"], "notes": opened["notes"],
                         "project_name": ((opened["project"].get("project") or {}).get("name") or "")}}


def recovery_clear() -> dict:
    from . import files
    files.clear_recovery()
    return {"ok": True}


# =================================================================== schematics (REQ-SCH-001…044)
def _sch_ds(project: dict):
    """The current dataset (corrections and cable types applied)."""
    from .. import schematics as sch
    ds = _user(sch.current, project)
    if ds is None:
        raise UserError("Import the wiring model first (Schematics → Import)")
    return sch, ds


def _sch_letters(project: dict) -> list:
    return [c.get("letter") for c in ((project.get("vehicle") or {}).get("layout") or {}).get("cars") or []]


def sch_upload(raw: bytes, name: str) -> dict:
    from .. import schematics as sch
    return _user(sch.upload, raw, name)


def sch_example() -> dict:
    """The invented example lists, uploaded as if the user had dropped them, plus example sources, loads, scenarios,
    zones and the cable type completed by hand."""
    from .. import schematics as sch
    files = [sch.upload(raw, name) for name, raw in sch.example.workbooks().items()]
    return {"files": files, "wiring": sch.example.wiring_model_text(), "sources": sch.example.SOURCES, "loads": sch.example.LOADS,
            "scenarios": sch.example.SCENARIOS, "zones": sch.example.ZONES, "cable_types": sch.example.CABLE_TYPES}


def sch_wiring_preview(project: dict, text: str) -> dict:
    """Checks of a wiring model before anything is stored (REQ-SCH-069): its cars, devices and wires, its entries
    against its own wires, and the merge of the entries into the network model."""
    from ..schematics import netmodel as nm
    from ..schematics import store
    model, parts, problems = _user(nm.wiring_parts, text)
    ds = nm.dataset_of(parts) if parts else _sch_dst(project)[0]
    val = nm.validate(model, ds)
    mg = nm.merge(_user(store.user_model)["entries"], model["entries"])
    cars = sorted({p["car"] for p in parts})
    return {"header": model["header"], "cars": cars,
            "devices": sum(len(p["rows"]) for p in parts if p["kind"] == "devices"),
            "wires": sum(len(p["rows"]) for p in parts if p["kind"] == "wires"),
            "problems": problems, "validation": val, "merge": {"counts": mg["counts"]},
            "letters": _sch_letters(project)}


def sch_wiring_import(project: dict, text: str, label: str = "") -> dict:
    """Imports a wiring model (REQ-SCH-069): a new revision of the lists from its devices and wires, and its entries
    merged into the network model."""
    import json as _json
    from .. import schematics as sch
    from ..schematics import netmodel as nm
    from ..schematics import store
    model, parts, problems = _user(nm.wiring_parts, text)
    ds = nm.dataset_of(parts) if parts else None
    val = nm.validate(model, ds)
    if val["errors"]:
        raise UserError("The wiring model has errors and was not imported: " + "; ".join(val["errors"][:6]))
    letters = _sch_letters(project)
    bad = sorted({p["car"] for p in parts} - set(letters))
    if bad:
        raise UserError(f"Car(s) {', '.join(bad)} of the wiring model are not cars of the vehicle layout "
                        f"({', '.join(letters)}): add them in Vehicle → Layout (schematic letter) first")
    out = {}
    if parts:
        files = []
        for p in parts:
            raw = _json.dumps({"model": model["header"], "part": p}, sort_keys=True, ensure_ascii=False).encode("utf-8")
            files.append({"hash": store.put(raw, p), "name": p["name"], "car": p["car"]})
        out["schematics"] = _user(sch.add_revision, project, files,
                                  label or str(model["header"].get("lists_revision") or model["header"].get("name") or "model"))
    um = _user(store.user_model)
    mg = nm.merge(um["entries"], [{**e, "origin": "imported"} for e in model["entries"]])
    header = {**um["header"], **model["header"]}
    store.save_model({"format": nm.FORMAT, "header": header, "entries": mg["entries"], "extra": model.get("extra") or {}})
    return {**out, "counts": mg["counts"], "problems": problems, **sch_model_used(project)}


def sch_import(project: dict, files: list, label: str) -> dict:
    from .. import schematics as sch
    return {"schematics": _user(sch.add_revision, project, files, label)}


def _sch_validation(project, sch, ds, st, lib):
    val = _user(sch.validate, ds, st, lib, _sch_letters(project))
    return sch.acknowledged(st, val)


def sch_info(project: dict) -> dict:
    """Phase, coverage, grouped warnings, SIGNAL classes, zones, device classes, cable types, corrections, changes."""
    from collections import Counter, defaultdict
    from .. import schematics as sch
    from ..schematics.lists import cable_section
    from ..schematics.model import cable_lookup, class_key, library_entry, raw_value
    st = sch.settings(project)
    try:
        ds = _user(sch.current, project)
    except UserError as exc:
        return {"coverage": sch.coverage(project, None), "error": str(exc), "settings": st}
    cov = sch.coverage(project, ds)
    if ds is None:
        return {"coverage": cov, "settings": st, "library": sch.store.library_text()}
    lib = _user(sch.store.library)
    val = _sch_validation(project, sch, ds, st, lib)
    sigs = Counter(w["signal"] for w in ds["wires"])
    zones = Counter((z[1:] if z[:1].isalpha() else z) for w in ds["wires"] for z in (w["zone_a"], w["zone_b"]) if z)
    devs = sorted({(d["car"], d["tag"]) for d in ds["devices"].values()} |
                  {(w[e][0], w[e][1]) for w in ds["wires"] for e in ("a", "b")})
    classes = Counter(d["type"] for d in ds["devices"].values())
    cls = [{"type": t, "devices": n, "has_entry": library_entry(lib, {"type": t}) is not None}
           for t, n in sorted(classes.items(), key=lambda x: (x[0] == "", class_key(x[0])))]
    # cable types found (REQ-SCH-040): those without cross-section first
    cab = cable_lookup(st, sch.user_cable_types())
    types = defaultdict(lambda: {"wires": 0, "signals": Counter()})
    for w in ds["wires"]:
        t = types[w["cable_type"]]
        t["wires"] += 1
        t["signals"][w["signal"]] += 1
    ctypes = []
    for t, d in types.items():
        sec, sh = cable_section(t)
        e = cab.get(t) or {}
        ctypes.append({"type": t, "wires": d["wires"], "signals": dict(d["signals"]), "from_text": sec,
                       "shielded_text": sh, "section_mm2": e.get("section_mm2"), "shielded": e.get("shielded"),
                       "material": e.get("material"), "in_library": bool(e),
                       "source": e.get("source") or ("project" if t in (st.get("cable_types") or {}) else None),
                       "missing": not (e.get("section_mm2") or sec)})
    ctypes.sort(key=lambda x: (not x["missing"], -x["wires"], x["type"]))
    raw = sch.dataset(project)
    corr = [{**c, "now_in_list": raw_value(raw, c.get("item"), c.get("car"), c.get("name"), c.get("field"))}
            for c in st.get("corrections") or []]
    groups = defaultdict(lambda: {"items": 0, "open": 0, "acked": 0, "calc": 0, "level": "info"})
    order = {"error": 0, "warning": 1, "info": 2}
    for v in val:
        g = groups[v["kind"]]
        g["items"] += 1
        g["calc"] += bool(v.get("calc"))
        g["acked"] += bool(v.get("ack"))
        g["open"] += not v.get("ack")
        if order[v["level"]] < order[g["level"]]:
            g["level"] = v["level"]
        g["fix"] = v["fix"]
    rev = (st.get("revisions") or [])[-1]
    return {"coverage": cov, "settings": st, "validation": val[:5000], "validation_total": len(val),
            "levels": dict(Counter(v["level"] for v in val if not v.get("ack"))),
            "groups": [{"kind": k, **g} for k, g in sorted(groups.items(), key=lambda x: (order[x[1]["level"]], x[0]))],
            "signals": [{"code": c, "wires": n, **(st["signals"].get(c) or {"name": "", "calc": False})}
                        for c, n in sorted(sigs.items())],
            "zones": [{"code": z, "wires": n, "name": (st.get("zones") or {}).get(z, "")} for z, n in sorted(zones.items())],
            "devices": [{"car": c, "tag": t} for c, t in devs], "classes": cls, "cable_types": ctypes,
            "corrections": corr, "changes": {k: rev.get(k) for k in ("label", "previous", "cars", "changes", "discarded")},
            "library": sch.store.library_text(), "source": ds.get("source")}


def sch_view(project: dict, car: str | None = None) -> dict:
    """Network view (REQ-SCH-038): the train, or one car."""
    from ..schematics import view
    sch, ds = _sch_ds(project)
    st = sch.settings(project)
    lib = _user(sch.store.library)
    if not car:
        val = _sch_validation(project, sch, ds, st, lib)
        return {"train": view.train(ds, st, _sch_letters(project), val)}
    return {"car": _user(view.car, ds, st, lib, car)}


def sch_find(project: dict, text: str) -> dict:
    from ..schematics import view
    _, ds = _sch_ds(project)
    return {"found": view.find(ds, text)}


def sch_device(project: dict, car: str, tag: str) -> dict:
    """Pins of a device with their wires and the proposed + and − (REQ-SCH-043)."""
    sch, ds = _sch_ds(project)
    out = sch.device_pins(ds, sch.settings(project), str(car or ""), str(tag or ""))
    if not out["pins"]:
        raise UserError(f"{tag} has no wired pins in car {car}: it cannot be a source or a load")
    return out


def sch_correct(project: dict, item: str, car: str, name: str, field: str, value, note: str = "") -> dict:
    """Adds or replaces the user's correction of one field of one wire or device (REQ-SCH-039); value None or ""
    removes it. Returns the corrections of the project."""
    from .. import schematics as sch
    from ..schematics.model import correction, raw_value
    st = sch.settings(project)
    raw = _user(sch.dataset, project)
    if raw is None:
        raise UserError("Import the wiring model first (Schematics → Import)")
    if item == "wire" and not any(w["car"] == car and w["name"] == name for w in raw["wires"]):
        raise UserError(f"There is no wire {name} in car {car}")
    if item == "device" and (car, name) not in raw["devices"]:
        raise UserError(f"There is no device {name} in car {car}")
    rest = [c for c in st.get("corrections") or [] if (c.get("item"), c.get("car"), c.get("name"), c.get("field"))
            != (item, car, name, field)]
    if value in (None, ""):
        return {"corrections": rest}
    orig = raw_value(raw, item, car, name, field)
    c = _user(correction, item, car, name, field, value, orig, note)
    return {"corrections": rest + [c]}


def sch_cable_types_save(project: dict, entries: list) -> dict:
    """Cable types completed on the Schematics page (REQ-SCH-040): saved in the shared library of the user folder
    (one library with the vehicle model, REQ-VEH-030) and copied into the project."""
    from ..vehicle.cables import library, save_user_types
    from .. import schematics as sch
    st = sch.settings(project)
    own = [{k: v for k, v in t.items() if k != "source"} for t in library() if t.get("source") == "user"]
    by = {t["name"]: t for t in own}
    copy = dict(st.get("cable_types") or {})
    for e in entries or []:
        name = str(e.get("type") or "").strip()
        if not name:
            continue
        try:
            sec = float(str(e.get("section_mm2")).replace(",", "."))
        except (TypeError, ValueError):
            sec = 0.0
        if sec <= 0:
            by.pop(name, None)
            copy.pop(name, None)
            continue
        mat = e.get("material") or "Cu"
        d = {**by.get(name, {}), "name": name, "section_mm2": sec, "material": mat, "shielded": bool(e.get("shielded"))}
        if not d.get("R20_ohm_per_km") or d.get("section_mm2") != (by.get(name) or {}).get("section_mm2"):
            d["R20_ohm_per_km"] = round((17.5 if mat == "Cu" else 28.2) / sec, 6)
        by[name] = d
        copy[name] = {"section_mm2": sec, "shielded": bool(e.get("shielded")), "material": mat}
    _user(save_user_types, list(by.values()))
    return {"cable_types": copy}


def sch_library_add(entries: list) -> dict:
    from .. import schematics as sch
    _user(sch.store.add_classes, entries or [])
    return {"library": sch.store.library_text()}


def sch_calc(project: dict, scenario: str | None = None) -> dict:
    sch, ds = _sch_ds(project)
    st = sch.settings(project)
    lib = _user(sch.store.library)
    res = _user(sch.solve, ds, st, lib, sch.scenario(project, scenario))
    wires = sorted((b for b in res["branches"] if b["kind"] == "wire"), key=lambda b: -abs(b["I_A"]))[:300]
    return {"scenario": res["scenario"], "loads": sorted(res["loads"], key=lambda l: -(l.get("drop_V") or -1)),
            "wires": [{k: b.get(k) for k in ("name", "kind", "car", "a", "b", "section", "length_mm", "R", "I_A",
                                            "dV_V", "P_W", "row", "file", "signal")} for b in wires],
            "devices": res["devices"],
            "nodes": {k: round(v, 4) for k, v in res["nodes"].items()},
            "currents": {f"{b['car']}|{b['name']}": round(b["I_A"], 4) for b in res["branches"] if b["kind"] == "wire"},
            "warnings": res["warnings"], "sources": res["sources"], "iterations": res["iterations"],
            **sch_model_used(project)}


def sch_path(project: dict, scenario: str | None, load_id: str) -> dict:
    sch, ds = _sch_ds(project)
    st = sch.settings(project)
    lib = _user(sch.store.library)
    res = _user(sch.solve, ds, st, lib, sch.scenario(project, scenario))
    load = next((l for l in res["loads"] if l.get("id") == load_id), None)
    if load is None or not load["fed"]:
        raise UserError("This load is not fed in this scenario")
    return {"load": {k: load.get(k) for k in ("id", "name", "car", "device", "U_V", "drop_V", "source")},
            **_user(sch.load_path, res, st, load)}


def sch_library_save(text: str) -> dict:
    from .. import schematics as sch
    _user(sch.store.save_library, text)
    return {"library": sch.store.library_text()}


# ------------------------------------------------------------------ network model (REQ-SCH-054…063, 067)
def _sch_dst(project: dict):
    from .. import schematics as sch
    try:
        return sch.current(project), sch.settings(project)
    except (ValueError, OSError):
        return None, sch.settings(project)


def sch_model_info(project: dict) -> dict:
    """State of the network model, its entries (with origin and status), validation and coverage against the
    loaded lists."""
    from ..schematics import netmodel as nm
    from ..schematics import store
    um = _user(store.user_model)
    comp = store.company_model()
    lib = nm.entries_with_origin(um["entries"], comp["entries"] if comp else [])
    ds, st = _sch_dst(project)
    val = nm.validate({"entries": um["entries"]}, ds)
    cov = nm.coverage(ds, st, lib) if ds else None
    text = store.model_text()
    used = (st.get("model") or {})
    rows = []
    for e in lib:
        m = e.get("match") or {}
        rows.append({"key": "|".join(nm.match_key(m)), "match": nm.match_text(m), "class": m.get("type") or "",
                     "role": e.get("role") or ("pass" if e.get("links") or e.get("rule") or e.get("bridge_all") else ""),
                     "pins": "; ".join(f"{x.get('a')}–{x.get('b')}" + (f" {x['kind']}" if x.get("kind") not in (None, "bridge") else "")
                                       for x in e.get("links") or [] if isinstance(x, dict))
                             or (e.get("rule") or ("all pins" if e.get("bridge_all") else "")),
                     "origin": e.get("origin"), "status": e.get("status") or "confirmed", "note": e.get("note") or "",
                     "source": " · ".join(str(v) for v in (e.get("source") or {}).values()), "entry": e})
    return {"header": um["header"], "file": str(store.model_file()), "company_file": str(store.company_model_file() or ""),
            "hash": nm.digest(text), "entries": rows, "validation": val, "coverage": cov,
            "unconfirmed": sum(1 for r in rows if r["status"] == "check"),
            "used": used, "stale": bool(used.get("hash")) and used.get("hash") != nm.digest(text),
            "text": store.library_text()}


def sch_model_preview(project: dict, text: str, replace: bool = False) -> dict:
    """Validation report and merge preview of a model file, before anything is stored (REQ-SCH-059, 054)."""
    from ..schematics import netmodel as nm
    from ..schematics import store
    new = _user(nm.parse, text, True)
    ds, _ = _sch_dst(project)
    val = nm.validate(new, ds)
    mg = nm.merge(_user(store.user_model)["entries"], new["entries"], replace)
    return {"header": new["header"], "validation": val, "merge": {"rows": mg["rows"][:3000], "counts": mg["counts"]}}


def sch_model_import(project: dict, text: str, replace: bool = False) -> dict:
    """Loads a model file into the user model (merge by default, or replace); the project records which model its
    results use (REQ-SCH-063)."""
    from ..schematics import netmodel as nm
    from ..schematics import store
    new = _user(nm.parse, text, True)
    ds, _ = _sch_dst(project)
    val = nm.validate(new, ds)
    if val["errors"]:
        raise UserError("The network model has errors and was not imported: " + "; ".join(val["errors"][:6]))
    um = _user(store.user_model)
    mg = nm.merge(um["entries"], [{**e, "origin": "imported"} for e in new["entries"]], replace)
    header = {**um["header"], **new["header"]} if not replace else new["header"]
    store.save_model({"format": nm.FORMAT, "header": header, "entries": mg["entries"], "extra": new.get("extra") or {}})
    return {"counts": mg["counts"], **sch_model_used(project)}


def sch_model_used(project: dict) -> dict:
    """Name, hash, date and unconfirmed entries of the model the project's results use (REQ-SCH-063)."""
    from ..schematics import netmodel as nm
    from ..schematics import store
    um = store.user_model()
    text = store.model_text()
    return {"model": {"name": um["header"].get("name") or store.model_file().name, "hash": nm.digest(text),
                      "date": um["header"].get("generated_on") or "", "lists_revision": um["header"].get("lists_revision") or "",
                      "unconfirmed": sum(1 for e in um["entries"] if nm.unconfirmed(e))}}


def sch_model_confirm(project: dict, keys: list | None = None, cls: str | None = None) -> dict:
    """Confirms entries (all, the ones given, or all of a class); a company entry is copied into the user model."""
    from ..schematics import netmodel as nm
    from ..schematics import store
    um = _user(store.user_model)
    comp = store.company_model()
    have = {"|".join(nm.match_key(e.get("match"))) for e in um["entries"]}
    for e in (comp["entries"] if comp else []):
        k = "|".join(nm.match_key(e.get("match")))
        if k not in have and (keys is None or k in keys):
            um["entries"].append({kk: v for kk, v in e.items() if kk != "origin"})
    for e in um["entries"]:
        k = "|".join(nm.match_key(e.get("match")))
        if keys is not None and k not in keys:
            continue
        if cls and str((e.get("match") or {}).get("type") or "") != cls:
            continue
        e["status"] = "confirmed"
    store.save_model(um)
    return sch_model_info(project)


def sch_model_entry(project: dict, key: str, entry: dict | None) -> dict:
    """Edits (it becomes confirmed, origin user) or deletes (``entry`` None) one entry of the user model."""
    from ..schematics import netmodel as nm
    from ..schematics import store
    um = _user(store.user_model)
    rest = [e for e in um["entries"] if "|".join(nm.match_key(e.get("match"))) != key]
    if entry is not None:
        e = {k: v for k, v in entry.items() if k not in ("origin",)}
        e["status"] = "confirmed"
        e.pop("learnt", None)
        v = nm.validate({"entries": [e]})
        if v["errors"]:
            raise UserError("; ".join(v["errors"]))
        rest.append(e)
    um["entries"] = rest
    store.save_model(um)
    return sch_model_info(project)


def sch_model_export() -> bytes:
    from ..schematics import store
    return store.library_text().encode("utf-8")


def sch_model_review(project: dict) -> bytes:
    """Review workbook of the model (REQ-SCH-068 (2)(3)): one row per entry, with the devices and wires it affects,
    and the coverage summary."""
    from ..schematics import netmodel as nm
    from ..schematics import store
    ds, st = _sch_dst(project)
    if ds is None:
        raise UserError("Import the wiring model first (Schematics → Import)")
    lib = store.library()
    book = xlsx.Book("Network model review", project, branding.load_theme()[0])
    book.table("Entries", ["Match", "Class", "Role", "Pin pairs / rule", "Status", "Note", "Document", "Page",
                           "Devices", "Wires"], nm.review_rows(lib, ds), kind="summary",
               description="One row per entry of the network model: check every «check» entry against the schematic.")
    cov = nm.coverage(ds, st, lib)
    book.table("Coverage", ["Measure", "Value"],
               [["Devices covered", f"{cov['covered']} of {cov['devices']} ({cov['share'] * 100:.0f} %)"],
                ["Wires covered", f"{cov['wires_covered']} of {cov['wires']} ({cov['wires_share'] * 100:.0f} %)"],
                ["Part numbers covered", f"{cov['references_covered']} of {cov['references']}"],
                ["Devices using an unconfirmed entry", cov["unconfirmed_devices"]]], kind="summary")
    book.table("Without entry", ["Part number / class", "Class", "Devices", "Wires", "Examples"],
               [[u["key"], u["type"], u["devices"], u["wires"], ", ".join(u["tags"])] for u in cov["undefined"]],
               description="Part numbers whose devices have two or more wired pins and no entry, largest first.")
    return book.to_bytes()


def _sch_parts(project: dict):
    from .. import schematics as sch
    st = sch.settings(project)
    ds = _user(sch.current, project)
    if ds is None:
        raise UserError("Import the wiring model first (Schematics → Import)")
    return sch, ds, st, _user(sch.store.library)


def sch_network(project: dict, simplified: bool = True) -> dict:
    """Guided workflow, coverage, blocking devices, proposed loads and the circuits from every source
    (REQ-SCH-047…052)."""
    from ..schematics import roles
    sch, ds, st, lib = _sch_parts(project)
    a = roles.analysis(ds, st, lib)
    circ = roles.circuits(ds, st, lib, simplified, a["blocking"])
    from ..schematics.netmodel import coverage as _model_cov
    und = _model_cov(ds, st, lib)["undefined"][:200]           # REQ-SCH-053 (2): independent of the sources
    srcs = [s for s in st.get("sources") or [] if s.get("device")]
    steps = [
        {"id": "import", "label": "Import the wiring model", "done": True,
         "detail": f"{len(ds['cars'])} cars, {len(ds['devices'])} devices, {len(ds['wires'])} wires", "page": "sch.lists"},
        {"id": "sources", "label": "Sources", "done": bool(srcs),
         "detail": f"{len(srcs)} sources" if srcs else "no source yet: add the battery or the LVPS outputs",
         "page": "sch.sources"},
        {"id": "network", "label": "Complete the network", "done": bool(srcs) and not a["blocking"],
         "detail": f"{a['coverage'] * 100:.0f} % of the devices reachable from a source; {len(a['blocking'])} blocking "
                   f"devices", "page": "sch.network"},
        {"id": "loads", "label": "Loads", "done": bool(st.get("loads")),
         "detail": f"{len(st.get('loads') or [])} loads; {len(a['proposed_loads'])} proposed", "page": "sch.network"},
        {"id": "results", "label": "Results", "done": False, "detail": "voltage at every device per scenario",
         "page": "sch.results"},
    ]
    return {"steps": steps, "coverage": a["coverage"], "devices": a["devices"], "reached": a["reached"],
            "blocking": a["blocking"][:200], "proposed_loads": a["proposed_loads"][:500], "circuits": circ,
            "roles": roles.ROLES, "undefined": und}


def _sch_rev(project: dict) -> str:
    revs = (project.get("schematics") or {}).get("revisions") or []
    return str((revs[-1] if revs else {}).get("label") or "—")


def sch_links(project: dict) -> dict:
    """Links with the vehicle model, consistency, published values and power cables (REQ-SCH-016…018, 022, 023)."""
    from ..schematics import links
    sch, ds, st, lib = _sch_parts(project)
    rev = _sch_rev(project)
    from ..vehicle import cables as cab
    names = {t["name"] for t in cab.library()}
    lk_cables = [l for l in project["architecture"].get("links") or [] if (l.get("cable") or {}).get("mode") == "schematic"]
    unknown_types = sorted({(l["cable"].get("type") or "") for l in lk_cables} - names - {""})
    return {"rev": rev, "proposals": links.proposals(project, ds), "consistency": links.consistency(project, ds),
            "resistances": links.connection_resistances(project, ds, st, lib, rev),
            "ac_loads": links.ac_loads(project, ds, rev), "cable_proposals": links.cable_proposals(project, ds),
            "broken": [{"link": l.get("id"), "cable": l["cable"].get("name") or l.get("id"), "detail": l["cable"]["broken"]}
                       for l in lk_cables if l["cable"].get("broken")],
            "unknown_cable_types": unknown_types}


def sch_power_cables(project: dict, text: str = "", car: str | None = None, min_section: float = 0.0,
                     by: str = "cable") -> dict:
    from ..schematics import links
    _, ds, _, _ = _sch_parts(project)
    return {"items": links.power_wires(ds, text, car or None, float(min_section or 0), by), "rev": _sch_rev(project)}


def sch_cables_sync(project: dict, link_id: str | None = None, refs: list | None = None) -> dict:
    """Apply the schematic to the linked cables (all of them, or link one cable to the references given): returns
    the cables changed and the list of changes (REQ-VEH-029/032)."""
    import copy
    from ..schematics import links
    _, ds, _, _ = _sch_parts(project)
    p = copy.deepcopy(project)
    rev = _sch_rev(project)
    if link_id:
        l = next((x for x in p["architecture"].get("links") or [] if x.get("id") == link_id), None)
        if l is None or not l.get("cable"):
            raise UserError("That connection is not a cable")
        l["cable"]["mode"] = "schematic"
        l["cable"]["schematic"] = [{"car": r["car"], "id": r["id"], "by": r.get("by", "cable")} for r in refs or []]
        if links.resolve_cable(l["cable"], ds) is None:
            raise UserError("Nothing of that cable or wire is in the imported wire list")
    changes = links.sync_cables(p, ds, rev)
    if link_id:
        changes = [c for c in changes if c.get("link") == link_id] or [{"link": link_id, "cable": "", "change": "linked"}]
    out = {x["id"]: x["cable"] for x in p["architecture"].get("links") or [] if x.get("cable")}
    return {"cables": out, "changes": changes, "rev": rev}


def sch_teach(project: dict, car: str, tag: str, scope: str, role: str, pairs: list | None = None,
              changeover: str | None = None) -> dict:
    """What the user teaches on a device, stored in the component library of the user folder (REQ-SCH-049)."""
    from ..schematics import roles
    sch, ds, st, lib = _sch_parts(project)
    dev = ds["devices"].get((car, tag)) or {"tag": tag, "car": car, "type": "", "reference": ""}
    e = _user(roles.teach_entry, scope, {**dev, "car": car}, role, [tuple(p) for p in pairs or []], changeover)
    _user(sch.store.teach, e)
    return sch_network(project)


def sch_warnings_export(project: dict) -> bytes:
    """The warnings list for the schematic team (REQ-SCH-034)."""
    from ..schematics.report import warnings_book
    sch, ds = _sch_ds(project)
    st = sch.settings(project)
    lib = _user(sch.store.library)
    val = _sch_validation(project, sch, ds, st, lib)
    return _user(warnings_book, project, st, val, branding.load_theme()[0])


def sch_export(project: dict) -> bytes:
    from ..schematics.report import export
    sch, ds = _sch_ds(project)
    st = {**sch.settings(project), "model_used": sch_model_used(project)["model"]}
    lib = _user(sch.store.library)
    val = _sch_validation(project, sch, ds, st, lib)
    results = []
    if st.get("sources"):
        for s in st["scenarios"]:
            try:
                results.append(sch.solve(ds, st, lib, s))
            except ValueError:
                pass
    return _user(export, project, ds, st, lib, results, val, branding.load_theme()[0])


def sch_pdf(project: dict) -> bytes:
    """PDF report of Schematics (REQ-SCH-020)."""
    from ..schematics import report as srep
    from ..schematics import roles
    sch, ds = _sch_ds(project)
    st = {**sch.settings(project), "model_used": sch_model_used(project)["model"]}
    lib = _user(sch.store.library)
    val = _sch_validation(project, sch, ds, st, lib)
    results = []
    if st.get("sources"):
        for s in st["scenarios"]:
            try:
                results.append(sch.solve(ds, st, lib, s))
            except ValueError:
                pass
    net = roles.analysis(ds, st, lib)
    try:
        lk = sch_links(project)
    except UserError:
        lk = None
    figstyle.apply_palette()
    return _user(srep.pdf, project, ds, st, val, results, net, lk, branding.load_theme()[0])


# =================================================================== thermal validation (REQ-THERM-001…022)
def _th_motor(project: dict, motor_id: str | None):
    from ..thermal import run as trun
    st = trun.settings(project)
    return _user(trun.motor_node, project, motor_id or st.get("motor") or None)


def thermal_info(project: dict, motor_id: str | None = None) -> dict:
    """Motors, loss data, network parameters (defaults and overrides), settings and the cases to simulate."""
    from ..thermal import defaults as tdef
    from ..thermal import run as trun
    from ..thermal.losses import check
    from ..thermal.network import LABELS as NODE_LABELS
    from ..thermal import library as tlib
    from ..thermal.network import MASS_NODES
    st = trun.settings(project)
    mots = trun.motors(project)
    from ..performance.batch import active_cases
    out = {"settings": st, "motors": mots, "cases": [{"id": c.get("id"), "name": c.get("name")}
                                                      for c in active_cases(project)]}       # REQ-THERM-046
    try:
        d, _, origin = tdef.load()
    except ValueError as exc:
        d, origin = dict(tdef.NETWORK), f"generic values ({exc})"
    out["defaults_origin"] = origin
    out["defaults"] = d
    out["library"] = _user(tlib.models)
    out["nodes"] = {"mass": list(MASS_NODES), "labels": dict(NODE_LABELS)}
    if not mots:
        return out
    node = _th_motor(project, motor_id)
    p = node.get("params") or {}
    data, src = trun.loss_data(node)
    out["defaults"], out["defaults_origin"] = trun.base_network(node)
    out["param_groups"] = trun.param_groups(data)                    # REQ-THERM-051: network of the model
    try:
        _, net, _ = trun.model_of(node)
        out["nodes"] = {"mass": list(net.names[:net.n_mass]), "labels": dict(net.labels)}
    except ValueError:
        pass
    out["motor"] = {"id": node["id"], "name": node.get("name"), "problems": check(data), "source": src,
                    "model": (p.get("loss_data") or {}).get("model") or "",
                    "own_data": bool((p.get("loss_data") or {}).get("motor")), "params": data.get("motor") or {},
                    "patterns": list((data.get("harmonic") or {}).keys()), "overrides": p.get("thermal_network") or {},
                    "n_max_rpm": float(p.get("n_max_rpm") or 6000), "temp_limits": p.get("temp_limits") or {},
                    "pulse_pattern": p.get("pulse_pattern") or "", "u_brake_V": p.get("u_brake_V") or None,   # REQ-VEH-076
                    "same": [n["id"] for n in (project.get("architecture") or {}).get("nodes") or []
                             if n.get("type") == "traction_motor" and n["id"] != node["id"] and
                             {k: v for k, v in (n.get("params") or {}).items() if k not in ("loss_data", "thermal_network", "temp_limits")}
                             == {k: v for k, v in p.items() if k not in ("loss_data", "thermal_network", "temp_limits")}]}
    return out


def thermal_motor_template(project: dict, motor_id: str | None = None) -> bytes:
    from ..thermal import motor_data
    from ..thermal import run as trun
    data = None
    try:
        node = _th_motor(project, motor_id)
        data = trun.loss_data(node)[0]
    except UserError:
        pass
    return _user(motor_data.template, project, branding.load_theme()[0], data or None)


def thermal_example_data() -> dict:
    """Default loss data: the local defaults file when present, else the generic example (REQ-THERM-018)."""
    import copy
    from ..thermal import defaults as tdef
    src = "local defaults file" if tdef.has_local() else "generic example (illustrative values)"
    return {"loss_data": {**copy.deepcopy(tdef.motor_data()), "source": src}}


def _motor_model_response(model: dict, defaulted: list[str]) -> dict:
    from ..thermal import library as tlib
    return {"name": model["name"], "library": tlib.models(), "loss_data": tlib.loss_data(model),
            "patterns": list(model["harmonic"]), "network_defaulted": defaulted}


def thermal_library_import(name: str, data: str, replace: bool = False) -> dict:
    """A motor thermal model (YAML) added to the library in the user folder (REQ-THERM-024). Checked completely before
    anything changes: any problem leaves the library as it was and is returned with all the others in one message
    (REQ-VEH-046). A model with the name of one that is in the library is only replaced when ``replace`` says so."""
    from ..thermal import defaults as tdef
    from ..thermal import library as tlib
    from ..thermal import modelfile
    model = _user(modelfile.parse, _b64(data), name or "model.yaml")
    given = model.pop("network_given")
    defaulted = [k for k, v in tdef.NETWORK.items() if k not in given and v != 0.0]   # 0 = optional feature absent
    try:
        _user(tlib.save, model, bool(replace), given)
    except tlib.Exists:
        return {"exists": True, "name": model["name"], "library": tlib.models()}
    return _motor_model_response(model, defaulted)


def motor_model_check(loss_data: dict | None) -> dict:
    """What the form of a traction motor shows about its model (REQ-VEH-046): origin, pulse patterns and the problems of
    the data stored in the component (empty list: usable)."""
    from ..thermal.losses import check
    if not loss_data or not loss_data.get("motor"):
        return {"info": None, "problems": ["No motor model loaded: use «Load .simmot model»"]}
    return {"info": {"model": loss_data.get("model") or "", "source": loss_data.get("source") or "",
                     "patterns": list((loss_data.get("harmonic") or {}).keys()),
                     "pole_pairs": (loss_data["motor"] or {}).get("ZP"), "n_max_rpm": (loss_data.get("network") or {}).get("n_max")},
            "problems": check(loss_data)}


def thermal_library() -> dict:
    """The motor thermal models of this computer: user folder and built-in (REQ-VEH-046, REQ-VEH-047)."""
    from ..thermal import library as tlib
    return {"library": _user(tlib.models)}


def thermal_library_get(name: str) -> dict:
    from ..thermal import library as tlib
    return _motor_model_response(_user(tlib.load, name), tlib.defaulted(name))


def thermal_library_delete(name: str) -> dict:
    from ..thermal import library as tlib
    _user(tlib.delete, name)
    return {"library": tlib.models()}


def thermal_model_export(project: dict, motor_id: str | None = None) -> bytes:
    """The thermal model of a motor component as a YAML file, to give it to colleagues (REQ-THERM-024)."""
    from ..thermal import library as tlib
    from ..thermal import run as trun
    node = _th_motor(project, motor_id)
    data, _ = trun.loss_data(node)
    model = tlib.from_component(data, trun.network_params(node), node.get("name") or "motor")
    return tlib.to_yaml(model).encode("utf-8")


def thermal_motor_import(name: str, data: str) -> dict:
    """Loss data read from a filled template; the page stores them in the motor component(s)."""
    from ..thermal import motor_data
    return {"loss_data": _user(motor_data.read, _b64(data), name)}


def thermal_motor_check(project: dict, motor_id: str | None = None, pattern: str | None = None) -> dict:
    """Efficiency map and losses along the torque envelope of the motor: check of the data (REQ-VEH-011)."""
    import numpy as np
    from ..thermal import defaults as tdef
    from ..thermal import report as trep
    from ..thermal import run as trun
    from ..vehicle.motor import envelopes
    node = _th_motor(project, motor_id)
    motor, _, par = _user(trun.model_of, node)
    p = node.get("params") or {}
    env = envelopes(p)
    pat0, ub = _user(trun.operation, node, motor)                   # REQ-VEH-076: the data of the motor
    pattern = pattern or pat0
    n_max = env["traction"].n_max
    fig = trep.fig_efficiency(motor, n_max, env["traction"].T_max, -env["brake"].T_max, ub, pattern, par["KSAT"])
    n = np.linspace(n_max / 20, n_max, 12)
    rows = []
    for kind, sgn in (("traction", 1), ("brake", -1)):
        T = env[kind].torque(n) * sgn
        L = motor.total_losses(T, n, ub, pattern, 120.0, par["KSAT"])
        for i in range(n.size):
            Pm = abs(T[i]) * n[i] * 2 * np.pi / 60
            rows.append({"mode": kind, "n": _num(n[i], 0), "T": _num(T[i], 0),
                         "I1": _num(float(np.sqrt(L["Is2"][i])), 1),
                         "P_mech_kW": _num(Pm / 1e3, 1), "P_loss_kW": _num(L["P_total"][i] / 1e3, 2),
                         "eta": _num(Pm / (Pm + L["P_total"][i]), 3) if Pm > 0 else None})
    return {"figure": _fig("eff", "Motor", "Efficiency map at 120 °C", fig), "envelope": rows}


def _th_run_detail(r: dict) -> dict:
    from ..thermal import run as trun
    return {"summary": trun.summary(r), "series": trun.decimate(r),
            "max": [{"key": k, **v} for k, v in r["max"].items()], "labels": {**trun.RESULTS, **r["node_labels"]},
            "nodes": r["node_names"], "cycle_ends": r["cycle_ends"][:200],
            "E_loss_kWh": {k: _num(v, 4) for k, v in r["E_loss_kWh"].items()}}


def thermal_run(project: dict, ids: list | None = None, focus: str | None = None) -> dict:
    """Thermal runs for the Performance cases (REQ-THERM-010): maximum temperatures of every case, the detail of one."""
    from ..performance import batch
    from ..thermal import run as trun
    res = batch.run_cases(project, ids)
    if not res:
        raise UserError("There are no simulation cases: define them in Performance → Cases")
    st = trun.settings(project)
    node = _th_motor(project, None)
    rows, detail = [], None
    from ..core import progress
    for i, r in enumerate(res):
        if progress.cancelled():                          # REQ-GEN-049: the cases already simulated are kept
            break
        progress.step(i, len(res), f"Thermal simulation {i + 1} of {len(res)} · {r['case'].get('id')}")
        cid = r["case"].get("id")
        if "error" in r:
            rows.append({"id": cid, "name": r["case"].get("name"), "error": r["error"]})
            continue
        try:
            th = trun.simulate(node, trun.profile_from_run(r), st, st["cases"].get(cid))
        except ValueError as exc:
            rows.append({"id": cid, "name": r["case"].get("name"), "error": str(exc)})
            continue
        lim = trun.limits(node)
        rows.append({"id": cid, "name": r["case"].get("name"), "mode": r["case"].get("mode"),
                     "over": [k for k, v in lim.items() if th["max"][k]["max_C"] > v],
                     **{k: (_num(v, 2) if isinstance(v, float) else v) for k, v in trun.summary(th).items()
                        if k not in ("name",)}})
        if detail is None and (focus in (None, cid)):
            detail = {"id": cid, **_th_run_detail(th)}
    lim = trun.limits(node)
    ok = [r for r in rows if "error" not in r]
    bad = [r["id"] for r in ok if r.get("over")]
    check = (f"{len(ok) - len(bad)} of {len(ok)} simulations within the limits" + (f"; above: {', '.join(bad)}" if bad else "")) if lim else ""
    out = {"cases": rows, "detail": detail, "limits": lim, "limits_check": check}
    if progress.cancelled():
        out["cancelled"] = True
    return out


def thermal_profile_template(project: dict) -> bytes:
    from ..thermal import run as trun
    return _user(trun.profile_template, project, branding.load_theme()[0])


def thermal_profile_run(project: dict, name: str, data: str, opts: dict | None = None) -> dict:
    """Standalone run from an external time–speed–torque profile (REQ-THERM-019)."""
    from ..thermal import run as trun
    prof = _user(trun.read_profile, _b64(data), name)
    st = trun.settings(project)
    r = _user(trun.simulate, _th_motor(project, None), prof, st, opts or {})
    return {"id": name, **_th_run_detail(r), "points": int(len(prof["t"]))}


def thermal_export(project: dict) -> bytes:
    """Excel of the thermal validation, grouped by family: traction motor and traction battery (REQ-THERM-037/042)."""
    from ..battery.run import nodes as battery_nodes
    from ..thermal import battery as tbat
    from ..thermal import report as trep
    from ..thermal import run as trun
    res = _all_cases(project)
    try:
        runs, errors = trun.run_results(project, res)
    except ValueError as exc:                                   # no traction motor
        runs, errors = [], [str(exc)]
    bruns, berrors = ([], [])
    if any((n.get("params") or {}).get("model") for n in battery_nodes(project)):
        bruns, berrors = _user(tbat.run_results, project, res)
    if not runs and not bruns:
        raise UserError("No thermal simulation could be run: " + ("; ".join(errors + berrors) or "no cases"))
    return _user(trep.excel, project, runs, branding.load_theme()[0], bruns)


# ------------------------------------------------------------- thermal validation of the traction battery (REQ-THERM-038…043)
def _th_battery(project: dict, node_id: str | None) -> dict:
    from ..battery.run import nodes
    ns = nodes(project)
    if not ns:
        raise UserError("The power architecture has no traction battery")
    return next((n for n in ns if n.get("id") == node_id), ns[0])


def thermal_battery_info(project: dict) -> dict:
    """The traction batteries of the architecture, read-only, with their limits and cooling (REQ-THERM-038)."""
    from ..thermal import battery as tbat
    from ..thermal import run as trun
    from ..performance.batch import active_cases
    cases = [{"id": c.get("id"), "name": c.get("name")} for c in active_cases(project)]       # REQ-THERM-046
    return {"batteries": tbat.components(project), "cases": cases, "options": trun.settings(project)["cases"]}


def thermal_battery_run(project: dict, ids: list | None = None, focus: str | None = None, battery: str | None = None) -> dict:
    """Battery thermal runs for the Performance cases: maxima of every case, the detail of one (REQ-THERM-039…042)."""
    from ..core import progress
    from ..performance import batch
    from ..thermal import battery as tbat
    from ..thermal import run as trun
    node = _th_battery(project, battery)
    res = batch.run_cases(project, ids)
    if not res:
        raise UserError("There are no simulation cases: define them in Performance → Cases")
    st = trun.settings(project)
    rows, runs, detail = [], [], None
    for i, r in enumerate(res):
        if progress.cancelled():
            break
        cid = r["case"].get("id")
        progress.step(i, len(res), f"Battery thermal simulation {i + 1} of {len(res)} · {cid}")
        if "error" in r:
            rows.append({"id": cid, "name": r["case"].get("name"), "error": r["error"]})
            continue
        try:
            th = tbat.run_case(project, r, node, st)
        except ValueError as exc:
            rows.append({"id": cid, "name": r["case"].get("name"), "error": str(exc)})
            continue
        runs.append(th)
        rows.append({k: (_num(v, 2) if isinstance(v, float) else v) for k, v in tbat.summary(th).items()} | {"name": r["case"].get("name")})
        if detail is None and focus in (None, cid):
            detail = {"id": cid, **_round_detail(tbat.detail(th))}
    out = {"battery": node.get("name") or node.get("id"), "cases": rows, "detail": detail,
           "limits": tbat.limits(node), "limits_check": tbat.check_text(runs)}
    if progress.cancelled():
        out["cancelled"] = True
    return out


def _round_detail(d: dict) -> dict:
    s = d["summary"]
    d["summary"] = {k: (_num(v, 3) if isinstance(v, float) else v) for k, v in s.items()}
    d["cycle_ends"] = [{k: (_num(v, 2) if isinstance(v, float) else v) for k, v in e.items()} for e in d["cycle_ends"]]
    return d


def thermal_battery_profile_template(project: dict) -> bytes:
    from ..thermal import battery as tbat
    return tbat.profile_template(project, branding.load_theme()[0])


def thermal_battery_profile_run(project: dict, name: str, data: str, opts: dict | None = None, battery: str | None = None) -> dict:
    """Standalone battery run from an external time – power profile (REQ-THERM-039)."""
    from ..thermal import battery as tbat
    prof = _user(tbat.read_profile, _b64(data), name)
    r = _user(tbat.run_profile, project, _th_battery(project, battery), prof, opts or {})
    return {"id": name, "points": r["points"], **_round_detail(tbat.detail(r))}


# ------------------------------------------------------------------------------------------- traction battery
def _battery_response(model: dict, params: dict | None = None) -> dict:
    from ..battery import library as blib
    from ..battery import pack_info
    return {"model": model, "info": pack_info(model, params), "library": blib.models()}


def battery_library() -> dict:
    """The battery models of the library of this computer (REQ-VEH-040)."""
    from ..battery import library as blib
    return {"library": blib.models()}


def battery_import(name: str, data: str, replace: bool = False, params: dict | None = None) -> dict:
    """A battery model file (YAML): checked completely, then added to the library of the user folder. Whole or nothing:
    any problem leaves the library as it was and is returned with all the others in one message (REQ-VEH-041). A model
    with the name of one that is in the library is only replaced when ``replace`` says so."""
    from ..battery import library as blib
    from ..battery import parse
    model = _user(parse, _b64(data), name or "model.yaml")
    try:
        _user(blib.save, model, bool(replace))
    except blib.Exists:
        return {"exists": True, "name": model["name"], "library": blib.models()}
    return _battery_response(model, params)


def battery_library_get(name: str, params: dict | None = None) -> dict:
    from ..battery import library as blib
    return _battery_response(_user(blib.load, name), params)


def battery_library_delete(name: str) -> dict:
    from ..battery import library as blib
    _user(blib.delete, name)
    return {"library": blib.models()}


def battery_check(model: dict | None, params: dict | None = None) -> dict:
    """What the form of a traction battery shows: size of one pack, and every missing or wrong input (REQ-VEH-042/043)."""
    from ..battery import check, describe_cooling, pack_info, settings
    if not model:
        return {"info": None, "problems": ["No battery model loaded: use «Load .simbat model»"]}
    bad = check(model)
    if bad:
        return {"info": None, "problems": bad}
    s, problems = settings(model, params or {})
    return {"info": pack_info(model, params), "problems": problems,
            "cooling_used": None if problems else describe_cooling(s)}


# ------------------------------------------------------------------------ converter models (REQ-HARM-040, 041)
def converter_model_library() -> dict:
    from ..harmonics import convlib
    return {"library": convlib.models()}


def converter_model_import(name: str, data: str, replace: bool = False) -> dict:
    """A .simconv file: checked completely and added to the library of this computer. Whole or nothing."""
    from ..harmonics import convfile
    return converter_model_save(_user(convfile.parse, _b64(data), name or "model.simconv"), replace)


def converter_model_save(model: dict, replace: bool = False) -> dict:
    """A model into the library; ``exists`` when another one has its name and ``replace`` does not say to change it."""
    from ..harmonics import convlib
    try:
        _user(convlib.save, model, bool(replace))
    except convlib.Exists:
        return {"exists": True, "name": model["name"], "library": convlib.models()}
    return {"model": model, "library": convlib.models()}


def converter_model_get(name: str) -> dict:
    from ..harmonics import convlib
    return {"model": _user(convlib.load, name), "library": convlib.models()}


def converter_model_make(params: dict, name: str, supplier: str = "", source: dict | None = None) -> dict:
    """The model made with the data typed in the form of a converter."""
    from ..harmonics import convfile
    return {"model": _user(convfile.from_params, params or {}, name, supplier, source)}


def converter_model_detach(model: dict) -> dict:
    """The fields of the form with the values of a model («Edit as own data»)."""
    from ..harmonics import convfile
    return {"params": convfile.to_params(model)}


def converter_model_export(model: dict | None) -> bytes:
    from ..harmonics import convfile
    if not model:
        raise UserError("This converter has no model to export")
    bad = convfile.check(model)
    if bad:
        raise UserError("The model cannot be exported:\n- " + "\n- ".join(bad))
    return convfile.to_yaml(model).encode("utf-8")


def converter_model_check(params: dict) -> dict:
    """What the form of a motor converter shows: the values in use, the modulation ranges and every problem."""
    from ..harmonics import converter as cv
    from ..harmonics import convfile
    from ..harmonics import patterns as pp
    p = params or {}
    m = p.get("converter_model")
    problems = convfile.check(m) if m else []
    if problems:
        return {"problems": problems, "ranges": [], "values": {}, "patterns": {}}
    e = convfile.effective(p)
    sp = cv.ConverterSpec("c", "Converter", e, e.get("modulation_table") or [])
    pats, ranges, lo = {}, [], 0.0
    for name, d in (e.get("pulse_patterns") or {}).items():
        d = {k: v for k, v in d.items() if k != "messages"}
        bad = pp.check(d, name, sp.topology)
        problems += bad
        if not bad:
            q = pp.Pattern(d)
            pats[name] = {"pulses": q.pulses, "M_min": float(q.M[0]), "M_max": float(q.M[-1]), "n": len(q.M),
                          "origin": d.get("origin", "supplier")}
    try:
        for r in cv.parse_table(sp.table):
            md = sp._complete(r)
            ranges.append({"from_Hz": lo, "to_Hz": r["f0_to_Hz"], "modulation": r["modulation"], "pulses": md["pulses"],
                           "f_sw_Hz": md["f_sw_Hz"], "pattern": r["pattern"], "label": cv.mode_label(md)})
            lo = r["f0_to_Hz"] or lo
    except ValueError as exc:
        problems.append(str(exc))
    vals = {k: sp.get(k) for k in (*convfile._POWER, "topology", "sampling", "sampling_delay", "dc_compensation", *convfile._CONTROL)}
    return {"problems": list(dict.fromkeys(problems)), "ranges": ranges, "values": vals, "patterns": pats}


def pattern_info(pattern: dict, M: float | None = None) -> dict:
    """Waveform and spectrum of a pulse pattern at one modulation index (REQ-HARM-041)."""
    from ..harmonics import patterns as pp
    d = {k: v for k, v in (pattern or {}).items() if k != "messages"}
    bad = pp.check(d, "Pulse pattern")
    if bad:
        raise UserError("\n".join(bad))
    return pp.info(d, M)


def pattern_paste(text: str, topology: str = "2L") -> dict:
    from ..harmonics import patterns as pp
    r = _user(pp.parse_table, text, topology)
    return {"pattern": {"origin": "supplier", "start": r["start"], "rows": r["rows"]}, "messages": r["notes"]}


def pattern_calculate(pulses: int, M_from: float, M_to: float, step: float, topology: str = "2L", gap_deg: float = 1.0) -> dict:
    from ..harmonics import patterns as pp
    try:
        a = (int(pulses), float(M_from), float(M_to), float(step), topology, float(gap_deg))
    except (TypeError, ValueError):
        raise UserError("Pulses, range of M, step and minimum angle must be numbers") from None
    r = _user(pp.calculate, *a)
    return {"pattern": {k: v for k, v in r.items() if k != "messages"}, "messages": r["messages"]}


# ------------------------------------------------------------------ energy management strategies (REQ-VEH-052…054)
def strategy_check(text: str) -> dict:
    """A strategy written as YAML text: the strategy normalised and its text, or every problem found (nothing is kept
    when there is one). ``text`` may also come base64 encoded from a file («Import .yaml»)."""
    from ..strategy import StrategyError, dump, parse
    from ..strategy.requirements import rows
    try:
        s = parse(text)
    except StrategyError as exc:
        return {"problems": exc.problems}
    return {"strategy": s, "yaml": dump(s), "requirements": rows(s)}


def strategy_import(data: str) -> dict:
    """A strategy file chosen by the user (base64)."""
    return strategy_check(_b64(data))


def strategy_example() -> dict:
    """The illustrative strategy shipped with simtool, as the start of a new one."""
    from pathlib import Path
    return strategy_check((Path(__file__).resolve().parent.parent / "strategy" / "example.yaml").read_text(encoding="utf-8"))


def _strategy(s: dict | None) -> dict:
    from ..strategy import StrategyError, check
    if not s:
        raise UserError("No strategy selected")
    try:
        return check(s)
    except StrategyError as exc:
        raise UserError("The strategy is not valid:\n- " + "\n- ".join(exc.problems)) from None


def strategy_review(s: dict | None, batteries: dict | None = None) -> dict:
    """The check of a strategy edited in the application (REQ-VEH-079, 083): errors, warnings with their fix, the
    conditions as sentences and, when valid, the functional requirements (REQ-VEH-054)."""
    from ..strategy.requirements import rows
    from ..strategy.review import review
    from ..strategy import check
    r = review(s or {}, batteries)
    if not r["errors"]:
        try:
            r["requirements"] = rows(check(s))
        except Exception:                   # noqa: BLE001 - the export of requirements never stops the check
            r["requirements"] = []
    return r


def strategy_templates(sources: dict | None = None) -> dict:
    """Typical strategies to start from, those that fit the sources of the vehicle first (REQ-VEH-084)."""
    from ..strategy.templates import catalogue
    return {"templates": catalogue(sources)}


def strategy_template(kind: str, values: dict | None = None, name: str | None = None) -> dict:
    from ..strategy.templates import make
    try:
        return {"strategy": make(kind, values, name)}
    except ValueError as exc:
        raise UserError(str(exc)) from None


def strategy_try(s: dict | None, state: str, signals: dict | None, batteries: list | None = None) -> dict:
    """«Try it» (REQ-VEH-083): the transition that holds from ``state`` for the signals given."""
    from ..strategy import StrategyError
    from ..strategy.review import try_step
    try:
        return try_step(s or {}, state, signals or {}, batteries)
    except StrategyError as exc:
        return {"error": "; ".join(exc.problems)}


def strategy_export(s: dict | None) -> bytes:
    from ..strategy import dump
    return dump(_strategy(s)).encode("utf-8")


def strategy_requirements(s: dict | None, kind: str = "md") -> bytes:
    """Functional requirements generated from a strategy (REQ-VEH-054): Markdown or CSV."""
    from ..strategy.requirements import to_csv, to_markdown
    s = _strategy(s)
    return (to_csv(s) if kind == "csv" else to_markdown(s)).encode("utf-8")


def battery_export(model: dict | None) -> bytes:
    """The model of a traction battery component as a YAML file of the same format (REQ-VEH-040)."""
    from ..battery import check, to_yaml
    if not model:
        raise UserError("This battery has no model to export")
    bad = check(model)
    if bad:
        raise UserError("The model cannot be exported:\n- " + "\n- ".join(bad))
    return to_yaml(model).encode("utf-8")
