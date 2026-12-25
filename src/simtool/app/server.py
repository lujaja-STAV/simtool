"""Local HTTP server (127.0.0.1 only) serving the UI and the JSON API."""
from __future__ import annotations

import hmac
import json
import mimetypes
from urllib.parse import unquote
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import api, assistant, claude_connect, teamchat
from .live import LIVE, Conflict
from .branding import load_theme

STATIC = Path(__file__).resolve().parent / "static"
MAX_BODY = 60 * 1024 * 1024
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
#: The calculations and figures run one at a time, application-wide (REQ-GEN-028): matplotlib is not thread-safe
#: (e.g. its mathtext parser of log-axis labels) and the cache of the last run is shared.
API_LOCK = threading.RLock()

#: POST routes that return JSON: route → function(body)
JSON_ROUTES = {
    "/api/new": lambda b: api.new_project(b.get("type")),
    "/api/vehicle/types": lambda b: api.vehicle_types(b.get("project")),
    "/api/example": lambda b: api.load_example(b.get("file", "")),
    "/api/open": lambda b: api.open_project(b.get("text", "")),
    "/api/parse": lambda b: {"value": api.parse_yaml(b.get("text", ""))},
    "/api/dump": lambda b: api.dump_project(b.get("obj"), b.get("history")),
    "/api/vehicle/info": lambda b: api.vehicle_info(b["project"]),
    "/api/vehicle/line_voltage": lambda b: api.vehicle_line_voltage(b["project"]),
    "/api/vehicle/cables": lambda b: api.vehicle_cables(b["project"]),
    "/api/sch/example": lambda b: api.sch_example(),
    "/api/sch/import": lambda b: api.sch_import(b["project"], b.get("files") or [], b.get("label") or ""),
    "/api/sch/info": lambda b: api.sch_info(b["project"]),
    "/api/sch/network": lambda b: api.sch_network(b["project"], b.get("simplified", True)),
    "/api/sch/links": lambda b: api.sch_links(b["project"]),
    "/api/sch/power_cables": lambda b: api.sch_power_cables(b["project"], b.get("text") or "", b.get("car"),
                                                            b.get("min_section") or 0, b.get("by") or "cable"),
    "/api/sch/cables_sync": lambda b: api.sch_cables_sync(b["project"], b.get("link"), b.get("refs")),
    "/api/sch/teach": lambda b: api.sch_teach(b["project"], b.get("car"), b.get("device"), b.get("scope") or "device",
                                              b.get("role") or "", b.get("pairs"), b.get("changeover")),
    "/api/sch/calc": lambda b: api.sch_calc(b["project"], b.get("scenario")),
    "/api/sch/path": lambda b: api.sch_path(b["project"], b.get("scenario"), b.get("load") or ""),
    "/api/sch/library": lambda b: api.sch_library_save(b.get("text") or ""),
    "/api/sch/library/add": lambda b: api.sch_library_add(b.get("entries") or []),
    "/api/sch/view": lambda b: api.sch_view(b["project"], b.get("car")),
    "/api/sch/find": lambda b: api.sch_find(b["project"], b.get("text") or ""),
    "/api/sch/device": lambda b: api.sch_device(b["project"], b.get("car"), b.get("device")),
    "/api/sch/correct": lambda b: api.sch_correct(b["project"], b.get("item"), b.get("car"), b.get("name"),
                                                  b.get("field"), b.get("value"), b.get("note") or ""),
    "/api/sch/cable_types": lambda b: api.sch_cable_types_save(b["project"], b.get("entries") or []),
    "/api/cables/save": lambda b: api.cable_types_save(b.get("types") or []),
    "/api/perf/curves": lambda b: api.perf_curves(b["project"], b.get("load", "AW0"), b.get("mode")),
    "/api/perf/static": lambda b: api.perf_static(b["project"], bool(b.get("matrix"))),
    "/api/perf/track": lambda b: api.track_parse(b.get("data", "")),
    "/api/perf/track_figure": lambda b: api.track_figure(b["project"], b.get("track"), b.get("mode")),
    "/api/perf/sweep_params": lambda b: api.perf_sweep_params(b["project"]),
    "/api/perf/sweep": lambda b: api.perf_sweep(b["project"], b.get("param", ""), b.get("start"), b.get("stop"), b.get("n"),
                                                b.get("ids"), b.get("thermal"), b.get("battery")),
    "/api/perf/run": lambda b: api.perf_run(b["project"], b.get("ids"), b.get("focus"), bool(b.get("fresh"))),
    "/api/perf/case": lambda b: api.perf_case(b["project"], b.get("id", "")),
    "/api/perf/external_read": lambda b: api.perf_external_read(b.get("text", ""), b.get("kind"), b.get("roles"), b.get("units")),
    "/api/perf/external_compare": lambda b: api.perf_external_compare(b["project"], b.get("cycle") or {}),
    "/api/harm/run": lambda b: api.harm_run(b["project"]),
    "/api/harm/vehicle": lambda b: api.harm_vehicle(b["project"], b.get("name", ""), b.get("quantity", "impedance"), b.get("scale", "linear")),
    "/api/harm/vehicle_input": lambda b: api.harm_vehicle_input(b["project"]),
    "/api/meas/example": lambda b: api.meas_example(),
    "/api/meas/open": lambda b: api.meas_open(b.get("path", "")),
    "/api/meas/analyse": lambda b: api.meas_analyse(b["project"], b.get("measurement") or {}),
    "/api/meas/columns": lambda b: api.meas_columns(b.get("measurement") or {}),
    "/api/emc/import": lambda b: api.emc_import(b.get("name", ""), b.get("data", "")),
    "/api/arch/arrange": lambda b: api.arch_arrange(b["project"]),
    "/api/arch/quick_build": lambda b: api.arch_quick_build(b["project"], b.get("options")),
    "/api/arch/quick_preview": lambda b: api.arch_quick_preview(b["project"], b.get("options")),
    "/api/vehicle/modes": lambda b: api.vehicle_modes(b["project"]),
    "/api/vehicle/typical_modes": lambda b: api.vehicle_typical_modes(b["project"]),
    "/api/vehicle/reorder": lambda b: api.vehicle_reorder(b["project"], b.get("order") or []),
    "/api/vehicle/motor_curves": lambda b: api.motor_curves(b["project"], b["node"]),
    "/api/aux/info": lambda b: api.aux_info(b["project"], b.get("mode"), b.get("case")),
    "/api/line/report": lambda b: api.line_report(b["project"], b.get("measurement")),
    "/api/line/run": lambda b: api.line_run(b["project"], b.get("case", "")),
    "/api/line/fit": lambda b: api.line_fit(b["project"], b.get("measurement"), b.get("params") or [], b.get("bands")),
    "/api/settings": lambda b: api.settings(),
    "/api/settings/user": lambda b: api.settings_user(b.get("name", "")),
    "/api/settings/language": lambda b: api.settings_language(b.get("ui"), b.get("reports")),
    "/api/history": lambda b: api.history_timeline(b["project"]),
    "/api/settings/save": lambda b: api.settings_save(b.get("company"), b.get("colors"), b.get("series"), b.get("logo_size")),
    "/api/settings/font": lambda b: api.settings_font(b.get("action", ""), b.get("data", ""), b.get("name", "")),
    "/api/settings/logo": lambda b: api.settings_logo(b.get("png", ""), b.get("svg")),
    "/api/settings/welcome": lambda b: api.settings_welcome(b.get("action", ""), b.get("data", ""), b.get("name", ""),
                                                            b.get("order")),
    "/api/settings/reset": lambda b: api.settings_reset(b.get("logo", True), b.get("colors", True)),
    "/api/settings/import": lambda b: api.settings_import(b.get("text", "")),
    "/api/convmodel/library": lambda b: api.converter_model_library(),
    "/api/convmodel/import": lambda b: api.converter_model_import(b.get("name", ""), b.get("data", ""), bool(b.get("replace"))),
    "/api/convmodel/save": lambda b: api.converter_model_save(b["model"], bool(b.get("replace"))),
    "/api/convmodel/library_get": lambda b: api.converter_model_get(b.get("name", "")),
    "/api/convmodel/make": lambda b: api.converter_model_make(b.get("params"), b.get("name", ""), b.get("supplier", ""), b.get("source")),
    "/api/convmodel/detach": lambda b: api.converter_model_detach(b["model"]),
    "/api/convmodel/check": lambda b: api.converter_model_check(b.get("params")),
    "/api/pattern/info": lambda b: api.pattern_info(b.get("pattern"), b.get("M")),
    "/api/pattern/paste": lambda b: api.pattern_paste(b.get("text", ""), b.get("topology") or "2L"),
    "/api/pattern/calculate": lambda b: api.pattern_calculate(b.get("pulses"), b.get("M_from"), b.get("M_to"), b.get("step"),
                                                              b.get("topology") or "2L", b.get("gap_deg")),
    "/api/battery/library": lambda b: api.battery_library(),
    "/api/battery/import": lambda b: api.battery_import(b.get("name", ""), b.get("data", ""), bool(b.get("replace")),
                                                        b.get("params")),
    "/api/battery/library_get": lambda b: api.battery_library_get(b.get("name", ""), b.get("params")),
    "/api/battery/library_delete": lambda b: api.battery_library_delete(b.get("name", "")),
    "/api/battery/check": lambda b: api.battery_check(b.get("model"), b.get("params")),
    "/api/strategy/check": lambda b: api.strategy_check(b.get("text", "")),
    "/api/strategy/import": lambda b: api.strategy_import(b.get("data", "")),
    "/api/strategy/example": lambda b: api.strategy_example(),
    "/api/strategy/review": lambda b: api.strategy_review(b.get("strategy"), b.get("batteries")),
    "/api/strategy/templates": lambda b: api.strategy_templates(b.get("sources")),
    "/api/strategy/template": lambda b: api.strategy_template(b.get("id", ""), b.get("values"), b.get("name")),
    "/api/strategy/try": lambda b: api.strategy_try(b.get("strategy"), b.get("state", ""), b.get("signals"), b.get("batteries")),
    "/api/thermal/example_data": lambda b: api.thermal_example_data(),
    "/api/thermal/library_import": lambda b: api.thermal_library_import(b.get("name", ""), b.get("data", ""), bool(b.get("replace"))),
    "/api/motor/check": lambda b: api.motor_model_check(b.get("loss_data")),
    "/api/thermal/library": lambda b: api.thermal_library(),
    "/api/thermal/library_get": lambda b: api.thermal_library_get(b.get("name", "")),
    "/api/thermal/library_delete": lambda b: api.thermal_library_delete(b.get("name", "")),
    "/api/thermal/info": lambda b: api.thermal_info(b["project"], b.get("motor")),
    "/api/perf/profile": lambda b: api.perf_profile(b["project"]),
    "/api/perf/stopping": lambda b: api.perf_stopping(b["project"], b.get("cfg")),
    "/api/thermal/battery_info": lambda b: api.thermal_battery_info(b["project"]),
    "/api/thermal/battery_run": lambda b: api.thermal_battery_run(b["project"], b.get("ids"), b.get("focus"), b.get("battery")),
    "/api/thermal/battery_profile_run": lambda b: api.thermal_battery_profile_run(b["project"], b.get("name", ""), b.get("data", ""),
                                                                                b.get("opts"), b.get("battery")),
    "/api/thermal/motor_import": lambda b: api.thermal_motor_import(b.get("name", ""), b.get("data", "")),
    "/api/thermal/motor_check": lambda b: api.thermal_motor_check(b["project"], b.get("motor"), b.get("pattern")),
    "/api/thermal/run": lambda b: api.thermal_run(b["project"], b.get("ids"), b.get("focus")),
    "/api/thermal/profile_run": lambda b: api.thermal_profile_run(b["project"], b.get("name", ""), b.get("data", ""),
                                                                  b.get("opts")),
    "/api/recent": lambda b: api.recent_list(),
    "/api/recent/remember": lambda b: api.recent_remember(b.get("name", ""), b.get("text", ""), b.get("summary", ""),
                                                          b.get("path")),
    "/api/recent/forget": lambda b: api.recent_forget(b.get("file", "")),
    "/api/recent/undo": lambda b: api.recent_undo(),
    "/api/recent/open": lambda b: api.recent_open(b.get("file", "")),
    "/api/file/open": lambda b: api.file_open(b.get("path", "")),
    "/api/file/save": lambda b: _saved(api.file_save(b["obj"], b.get("path", ""), b.get("summary", ""), b.get("history"))),
    "/api/perf/revision_preview": lambda b: api.perf_revision_preview(b["project"], b.get("path"), b.get("ids")),
    "/api/perf/compare_revision": lambda b: api.perf_compare_revision(b["project"], b.get("path"), b["code"]),
    "/api/perf/revision_create": lambda b: api.perf_revision_create(b["project"], b.get("path"), b.get("ids"), b.get("content"),
                                                                     b.get("diagram_png"), b.get("description", ""),
                                                                     b.get("files")),
    "/api/perf/revision_delete": lambda b: api.perf_revision_delete(b["project"], b.get("path"), b.get("code", "")),
    "/api/perf/export_check": lambda b: api.perf_export_check(b["project"], b.get("path")),
    "/api/perf/revision_state": lambda b: api.perf_revision_state(b.get("path"), b.get("codes") or []),
    "/api/sch/model": lambda b: api.sch_model_info(b["project"]),
    "/api/sch/wiring_preview": lambda b: api.sch_wiring_preview(b["project"], b.get("text", "")),
    "/api/sch/wiring_import": lambda b: api.sch_wiring_import(b["project"], b.get("text", ""), b.get("label", "")),
    "/api/sch/model_preview": lambda b: api.sch_model_preview(b["project"], b.get("text", ""), bool(b.get("replace"))),
    "/api/sch/model_import": lambda b: api.sch_model_import(b["project"], b.get("text", ""), bool(b.get("replace"))),
    "/api/sch/model_confirm": lambda b: api.sch_model_confirm(b["project"], b.get("keys"), b.get("class")),
    "/api/sch/model_entry": lambda b: api.sch_model_entry(b["project"], b.get("key", ""), b.get("entry")),
    "/api/sch/model_used": lambda b: api.sch_model_used(b["project"]),
    "/api/recovery": lambda b: api.recovery_get(),
    "/api/recovery/save": lambda b: api.recovery_save(b["obj"], b.get("name", ""), b.get("path")),
    "/api/recovery/clear": lambda b: api.recovery_clear(),
    "/api/claude/status": lambda b: claude_connect.status(),
    "/api/claude/connect": lambda b: _user_err(claude_connect.connect, b.get("targets") or []),
    "/api/claude/disconnect": lambda b: _user_err(claude_connect.disconnect, b.get("targets") or None),
}
#: Shared project of the page and the Claude bridge (REQ-AST-001): no calculation, so outside API_LOCK.
LIVE_ROUTES = {
    "/api/live/push": lambda b: {"rev": LIVE.push_ui(b["project"])},
    "/api/live/poll": lambda b: LIVE.poll(int(b.get("since") or 0)),
    "/api/live/state": lambda b: LIVE.state(),                    # a page watching an instance (REQ-AST-020)
}

#: Team chat (REQ-GEN-087): files in a shared folder, no calculation, so outside API_LOCK (it answers while a run goes on)
CHAT_ROUTES = {
    "/api/chat/poll": lambda b: teamchat.poll(),
    "/api/chat/send": lambda b: _user_err(teamchat.send, b.get("type", ""), b.get("text", ""), b.get("project", ""),
                                          b.get("page", "")),
    "/api/chat/seen": lambda b: teamchat.mark_seen(b.get("last", "")),
    "/api/chat/settings": lambda b: teamchat.save_settings(b["values"]) if "values" in b else teamchat.settings(),
    "/api/chat/test": lambda b: teamchat.test(b.get("folder", "")),
    "/api/chat/preview": lambda b: teamchat.preview(b.get("type", "bug"), b.get("text", ""), b.get("project", ""),
                                                    b.get("page", "")),
}


def _saved(out: dict) -> dict:
    """A page saved the project: the instance knows its file and that the shared project is saved (REQ-AST-018)."""
    from . import live
    LIVE.path, LIVE.name = out.get("path") or LIVE.path, out.get("name") or LIVE.name
    LIVE.saved_rev = LIVE.rev
    live.update_project_file(LIVE.path)
    return out


def _user_err(fn, *a):
    try:
        return fn(*a)
    except (OSError, ValueError) as exc:
        raise api.UserError(str(exc)) from None
#: POST routes that return a file: route → (function(body), type, name)
FILE_ROUTES = {
    "/api/harm/export": (lambda b: api.harm_export_zip(b["project"]), "application/zip", "harmonics_results.zip"),
    "/api/emc/export": (lambda b: api.emc_export(b["project"], b.get("measurement")), XLSX, "emc_requirements.xlsx"),
    "/api/emc/set_file": (lambda b: api.emc_set_file(b["project"], b.get("set", "")), "text/yaml", "requirement_set.yaml"),
    "/api/perf/export": (lambda b: api.perf_export(b["project"]), XLSX, "performance.xlsx"),
    "/api/aux/export": (lambda b: api.aux_export(b["project"]), XLSX, "auxiliary_balance.xlsx"),
    "/api/sch/export": (lambda b: api.sch_export(b["project"]), XLSX, "schematics.xlsx"),
    "/api/sch/pdf": (lambda b: api.sch_pdf(b["project"]), "application/pdf", "schematics_report.pdf"),
    "/api/thermal/motor_template": (lambda b: api.thermal_motor_template(b["project"], b.get("motor")), XLSX,
                                    "motor_loss_data.xlsx"),
    "/api/thermal/profile_template": (lambda b: api.thermal_profile_template(b["project"]), XLSX,
                                      "thermal_load_profile.xlsx"),
    "/api/thermal/export": (lambda b: api.thermal_export(b["project"]), XLSX, "thermal_validation.xlsx"),
    "/api/thermal/battery_profile_template": (lambda b: api.thermal_battery_profile_template(b["project"]), XLSX,
                                              "battery_thermal_profile.xlsx"),
    "/api/battery/export": (lambda b: api.battery_export(b.get("model")), "application/x-yaml", "battery_model.simbat"),
    "/api/convmodel/export": (lambda b: api.converter_model_export(b.get("model")), "application/x-yaml", "converter_model.simconv"),
    "/api/strategy/export": (lambda b: api.strategy_export(b.get("strategy")), "application/x-yaml", "energy_strategy.simsys"),
    "/api/strategy/requirements_md": (lambda b: api.strategy_requirements(b.get("strategy"), "md"), "text/markdown",
                                      "energy_strategy_requirements.md"),
    "/api/strategy/requirements_csv": (lambda b: api.strategy_requirements(b.get("strategy"), "csv"), "text/csv",
                                       "energy_strategy_requirements.csv"),
    "/api/thermal/model_export": (lambda b: api.thermal_model_export(b["project"], b.get("motor")), "application/x-yaml",
                                  "motor_thermal_model.simmot"),
    "/api/sch/warnings_export": (lambda b: api.sch_warnings_export(b["project"]), XLSX, "schematics_warnings.xlsx"),
    "/api/aux/pdf": (lambda b: api.aux_pdf(b["project"], b.get("diagram_png")), "application/pdf",
                     "auxiliary_balance_report.pdf"),
    "/api/settings/export": (lambda b: api.dump_yaml(__import__("simtool.app.branding", fromlist=["x"]).export_theme()).encode(),
                             "text/yaml", "simtool_theme.yaml"),
    "/api/line/pdf": (lambda b: api.line_pdf(b["project"], b.get("measurement")), "application/pdf",
                      "line_harmonics_report.pdf"),
    "/api/line/export": (lambda b: api.line_excel(b["project"], b.get("measurement")), XLSX,
                         "line_harmonics_report.xlsx"),
    "/api/sch/model_export": (lambda b: api.sch_model_export(), "application/x-yaml", "network_model.yaml"),
    "/api/sch/model_review": (lambda b: api.sch_model_review(b["project"]), XLSX, "network_model_review.xlsx"),
    "/api/perf/revision_file": (lambda b: api.perf_revision_file(b["project"], b.get("path"), b.get("code", ""),
                                                                 b.get("kind", "pdf")), "application/octet-stream", "revision"),
    "/api/perf/cycles": (lambda b: api.perf_export_file(b["project"], b.get("path"), "cycles"), XLSX, "MotorCycles.xlsx"),
    "/api/perf/results_xlsx": (lambda b: api.perf_export_file(b["project"], b.get("path"), "results"), XLSX,
                               "SimulationResults.xlsx"),
    "/api/perf/pptx": (lambda b: api.perf_pptx(b["project"], b.get("ids")),
                       "application/vnd.openxmlformats-officedocument.presentationml.presentation", "summary.pptx"),
    "/api/perf/pdf": (lambda b: api.perf_pdf(b["project"], b.get("ids"), b.get("content"), b.get("diagram_png"), b.get("draft", False)),
                      "application/pdf",
                      "simulations.pdf"),
}


class Handler(BaseHTTPRequestHandler):
    server_version = "simtool"

    def log_message(self, fmt, *args):
        pass

    def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code: int = 200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _file(self, data: bytes, ctype: str, name: str):
        self._send(200, data, ctype, {"Content-Disposition": f'attachment; filename="{name}"'})

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            raise api.UserError("Request too large")
        raw = self.rfile.read(n) if n else b"{}"
        try:
            return json.loads(raw.decode("utf-8"))
        except ValueError:
            raise api.UserError("Invalid JSON") from None

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/api/info":
            theme, logo = load_theme()
            return self._json({**api.info(), "theme": theme, "has_logo": logo is not None})
        if path == "/api/i18n":                                            # REQ-GEN-089
            from .. import i18n
            c = i18n.choice()
            ui, plots = c["ui"], i18n.report_lang()
            return self._json({**c, "plots": plots, "langs": i18n.LANGS, "ui_catalog": i18n.raw(ui),
                               "plot_catalog": i18n.raw(plots)})
        if path == "/api/library":
            return self._json(api.library())
        if path == "/api/perf/track_template":
            return self._file(api.track_template(), XLSX, "track_data_template.xlsx")
        if path == "/branding/logo":
            _, logo = load_theme()
            if logo is None:
                return self._send(404, b"", "text/plain")
            return self._send(200, logo.read_bytes(), mimetypes.guess_type(logo.name)[0] or "application/octet-stream")
        if path.startswith("/branding/welcome/"):                      # REQ-GEN-041
            from .branding import welcome_image
            from urllib.parse import unquote
            f = welcome_image(unquote(path.rsplit("/", 1)[-1]))
            if f is None:
                return self._send(404, b"", "text/plain")
            return self._send(200, f.read_bytes(), mimetypes.guess_type(f.name)[0] or "application/octet-stream")
        if path in ("/", ""):
            path = "/index.html"
        f = (STATIC / path.lstrip("/")).resolve()
        if STATIC not in f.parents or not f.is_file():
            return self._send(404, b"Not found", "text/plain; charset=utf-8")
        ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        if f.suffix in (".js", ".mjs"):                     # REQ-GEN-080: never what the Windows registry says
            ctype = "text/javascript"
        if ctype.startswith("text/") or ctype.endswith("javascript"):
            ctype += "; charset=utf-8"
        self._send(200, f.read_bytes(), ctype)

    def do_POST(self):
        path = self.path.split("?", 1)[0]
        if path == "/api/meas/upload":
            return self._upload()
        if path == "/api/sch/upload":
            return self._sch_upload()
        try:
            b = self._body()
            if path in LIVE_ROUTES:
                return self._json(LIVE_ROUTES[path](b))
            if path in CHAT_ROUTES:
                return self._json(CHAT_ROUTES[path](b))
            if path == "/api/instance/stop":
                return self._stop()
            if path.startswith("/api/bridge/"):
                return self._bridge(path[len("/api/bridge/"):], b)
            if path.startswith("/api/job/"):                                  # REQ-GEN-049
                return self._job(path[len("/api/job/"):], b)
            if path in JSON_ROUTES:
                with API_LOCK:
                    out = JSON_ROUTES[path](b)
                return self._json(out)
            if path in FILE_ROUTES:
                fn, ctype, name = FILE_ROUTES[path]
                with API_LOCK:
                    data = fn(b)
                return self._file(data, ctype, name)
            return self._json({"error": "Unknown route"}, 404)
        except api.UserError as exc:
            return self._json({"error": str(exc)}, 400)
        except KeyError as exc:
            return self._json({"error": f"Missing data {exc}"}, 400)
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            return self._json({"error": f"Internal error: {exc}"}, 500)

    def _job(self, what: str, b: dict):
        """Long calculations in the background (REQ-GEN-049): «start» any JSON or file route, then «status» (progress,
        the result when done), «cancel» and «file» (the file of a finished file route). The job holds the API lock as
        any request; «status» and «cancel» do not need it, so they answer while it runs."""
        from . import jobs
        if what == "start":
            route, body, label = b.get("path"), b.get("body") or {}, b.get("label") or ""
            if route in JSON_ROUTES:
                return self._json({"id": jobs.start(label, JSON_ROUTES[route], body, lock=API_LOCK)})
            if route in FILE_ROUTES:
                fn, ctype, name = FILE_ROUTES[route]
                return self._json({"id": jobs.start(label, fn, body, lock=API_LOCK, file=(ctype, name))})
            return self._json({"error": "Unknown route"}, 404)
        if what == "status":
            return self._json(jobs.status(str(b.get("id"))))
        if what == "cancel":
            return self._json(jobs.cancel(str(b.get("id"))))
        if what == "file":
            data, ctype, name = jobs.result_file(str(b.get("id")))
            return self._file(data, ctype, name)
        return self._json({"error": "Unknown route"}, 404)

    def _bridge(self, tool: str, b: dict):
        """A tool call from the Claude bridge: only with the token of the discovery file (REQ-AST-009)."""
        if not hmac.compare_digest(self.headers.get("X-Simtool-Token") or "", LIVE.token):
            return self._json({"error": "Not allowed"}, 403)
        try:
            with API_LOCK:
                return self._json(assistant.call(tool, b))
        except Conflict as exc:
            return self._json({"error": str(exc)}, 409)

    def _stop(self):
        """Stop request of an instance (REQ-AST-018): only with the token of its discovery file."""
        if not hmac.compare_digest(self.headers.get("X-Simtool-Token") or "", LIVE.token):
            return self._json({"error": "Not allowed"}, 403)
        LIVE.stop.set()
        return self._json({"stopping": True})

    def _upload(self):
        """Measurement file sent once as raw binary (REQ-EMC-010): no size limit, streamed to disk."""
        try:
            n = int(self.headers.get("Content-Length") or 0)
            name = unquote(self.headers.get("X-File-Name") or "measurement")
            from ..harmonics import measurement
            handle = api._user(measurement.receive, self.rfile, n, name)   # streaming does not need the lock
            with API_LOCK:
                out = api._meas_loaded(handle)
            return self._json(out)
        except api.UserError as exc:
            return self._json({"error": str(exc)}, 400)
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            return self._json({"error": f"Internal error: {exc}"}, 500)

    def _sch_upload(self):
        """A device or wire list sent as raw binary (REQ-SCH-003)."""
        try:
            n = int(self.headers.get("Content-Length") or 0)
            name = unquote(self.headers.get("X-File-Name") or "list.xlsx")
            raw = self.rfile.read(n)
            with API_LOCK:
                out = api.sch_upload(raw, name)
            return self._json(out)
        except api.UserError as exc:
            return self._json({"error": str(exc)}, 400)
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            return self._json({"error": f"Internal error: {exc}"}, 500)


def start(port: int = 0) -> tuple[ThreadingHTTPServer, str]:
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/"
