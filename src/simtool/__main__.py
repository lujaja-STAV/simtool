"""Entry point.

    simtool                      opens the application (own window or browser)
    simtool app --browser        opens the application in the browser
    simtool app --headless --project p.yaml --instance name
                                 an instance without a window, with its project (REQ-AST-017/018)
    simtool instances --json     running instances (REQ-AST-021)
    simtool stop --instance name stops an instance cleanly
    simtool run case.yaml        runs a harmonics case from the command line
    simtool mcp                  Claude bridge (MCP server on stdin/stdout), started by the Claude applications
"""
from __future__ import annotations

import argparse
import os
import sys
import time
import webbrowser
from pathlib import Path

from . import __version__


class _DesktopApi:
    """Functions the page can call in the desktop window (``window.pywebview.api``)."""

    @staticmethod
    def _dialog(kind_name: str, **kw):
        import webview
        legacy = {"OPEN": "OPEN_DIALOG", "SAVE": "SAVE_DIALOG"}[kind_name]
        kind = getattr(getattr(webview, "FileDialog", None), kind_name, None) or getattr(webview, legacy)
        paths = webview.windows[0].create_file_dialog(kind, **kw)
        if not paths:
            return None
        return str(paths if isinstance(paths, str) else paths[0])

    def pick_measurement(self):
        """Native file dialog: returns the path of a measurement file, opened in place (REQ-EMC-010)."""
        return self._dialog("OPEN", file_types=("Measurements (*.csv;*.txt;*.mat;*.fig;*.h5;*.hdf5)", "All files (*.*)"))

    def pick_project_open(self):
        """Native dialog to open a project file; its path is kept so Save writes back to it (REQ-GEN-036)."""
        return self._dialog("OPEN", file_types=("simtool projects (*.simtool;*.yaml;*.yml)", "All files (*.*)"))

    def pick_project_save(self, name="project.simtool", folder=""):
        """Native «Save as» dialog; returns the chosen path (REQ-GEN-036). New files get .simtool (REQ-GEN-044)."""
        from .core.filetypes import with_ext
        kw = {"save_filename": with_ext(name or "project", "project"), "file_types": ("simtool projects (*.simtool)", "All files (*.*)")}
        if folder:
            kw["directory"] = folder
        return self._dialog("SAVE", **kw)

    def pick_folder(self, start=""):
        """Native folder dialog: the shared folder of the team chat (REQ-GEN-087)."""
        import webview
        kind = getattr(getattr(webview, "FileDialog", None), "FOLDER", None) or webview.FOLDER_DIALOG
        kw = {"directory": start} if start else {}
        paths = webview.windows[0].create_file_dialog(kind, **kw)
        if not paths:
            return None
        return str(paths if isinstance(paths, str) else paths[0])

    def paint_frame(self):
        """Repaints the window frame with the current theme, e.g. after a change in Settings (REQ-GEN-050)."""
        import webview

        from .app import window_frame
        from .app.branding import load_theme
        return window_frame.paint(webview.windows[0] if webview.windows else None, load_theme()[0])


def _app(browser: bool, port: int, project: str | None = None) -> None:
    from .app import splash
    try:
        _app_window(browser, port, project)
    finally:
        splash.close("application ended")   # whatever happens, the loading screen never stays (REQ-GEN-071)


def _app_window(browser: bool, port: int, project: str | None = None) -> None:
    from .app import splash
    splash.update("Loading the calculation libraries\u2026", 0.65)
    from .app import live
    from .app.branding import load_theme
    from .app.server import start

    if project:                      # the page adopts it at start (REQ-AST-018 without --headless)
        from .app import headless
        headless.open_project(project)
        live.LIVE.headless = False
    splash.update("Starting the local server\u2026", 0.75)
    srv, url = start(port)
    _claude_link(url)
    theme, _ = load_theme()
    title = f"{theme.get('product_name') or 'simtool'} {__version__}"
    if not browser:
        try:
            import webview  # pywebview, optional
        except ImportError:
            browser = True
        else:
            try:
                webview.settings["ALLOW_DOWNLOADS"] = True
                from .app import window_frame
                bg = (theme.get("colors") or {}).get("background") or "#F4F5F7"
                win = webview.create_window(title, url, width=1440, height=900, min_size=(1100, 700), js_api=_DesktopApi(),
                                            background_color=bg if window_frame.HEX.match(bg) else "#F4F5F7")
                splash.update("Opening the window\u2026", 1.0)

                def shown():
                    splash.close("window shown")                                 # REQ-GEN-071: the window is there
                    window_frame.paint(win, theme)                               # REQ-GEN-050
                win.events.shown += shown
                from .app.appicon import window_icon
                kw = {"debug": os.environ.get("SIMTOOL_DEBUG") == "1"}           # REQ-GEN-072: developer tools
                try:                                                             # REQ-GEN-081: the settings of the page
                    from .app.branding import user_dir                           # (guide, theme, zoom…) survive a restart
                    store = user_dir() / "webview"
                    store.mkdir(parents=True, exist_ok=True)
                    kw.update(private_mode=False, storage_path=str(store))
                except OSError:
                    pass
                icon = window_icon()                                             # REQ-GEN-074: the train, not Python's
                try:
                    webview.start(**kw, **({"icon": icon} if icon else {}))
                except TypeError:                                                # older pywebview without «icon»
                    webview.start(**kw)
            except Exception as exc:  # no usable window backend (e.g. .NET runtime blocked or missing): use the browser
                print(f"Own window not available ({type(exc).__name__}); opening in the browser instead.")
                browser = True
            else:
                srv.shutdown()
                return
    print(f"{title} at {url}  (Ctrl+C to quit)")
    splash.close("browser")
    webbrowser.open(url)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        srv.shutdown()


def _claude_link(url: str) -> None:
    """Tell the Claude bridge where this application is, and keep its entries up to date (REQ-AST-002, 012)."""
    import atexit

    from .app import claude_connect, live
    try:
        live.publish(url, project_file=live.LIVE.path)
        atexit.register(live.withdraw)
    except OSError as exc:
        print(f"Claude bridge not available: {exc}")
        if live.INSTANCE != live.DEFAULT:
            sys.exit(2)
    try:
        claude_connect.refresh_on_start()
    except Exception as exc:  # noqa: BLE001 — never stop the application for this
        print(f"Claude connection not checked: {exc}")


def _instances(as_json: bool) -> None:
    import json

    from .app import live
    rows = live.instances()
    if as_json:
        print(json.dumps(rows, indent=1))
        return
    if not rows:
        print("No simtool instance is running.")
    for r in rows:
        print(f"{r['instance']:<20} {r['url']:<28} {'headless' if r['headless'] else 'window  '} "
              f"{r['version']:<8} pid {r['pid']:<7} {r['project_file'] or '(no file yet)'}")


def _stop(instance: str) -> None:
    import json
    import urllib.request

    from .app import live
    d = live.read_discovery(live.check_name(instance))
    if not d or not live._alive(d.get("pid")):
        print(f"No instance «{live.check_name(instance)}» is running.", file=sys.stderr)
        sys.exit(1)
    req = urllib.request.Request(d["url"].rstrip("/") + "/api/instance/stop", data=b"{}", method="POST",
                                 headers={"Content-Type": "application/json", "X-Simtool-Token": d["token"]})
    with urllib.request.urlopen(req, timeout=10) as r:
        json.loads(r.read().decode("utf-8"))
    print(f"Instance «{live.check_name(instance)}» is stopping (its project is saved).")


def _run(case: str, out: str | None, plots: bool) -> None:
    from .harmonics import load_case, run_case

    net, cfg = load_case(case)
    out_dir = Path(out) if out else Path(f"results_{Path(case).stem}")
    res = run_case(net, cfg, out_dir, plots=plots)
    print(res.summary())
    print(f"\nResults in {out_dir.resolve()}")


def main(argv=None) -> None:
    from .app import splash
    splash.start()
    ap = argparse.ArgumentParser(prog="simtool", description="Electrical modelling of railway vehicles")
    ap.add_argument("--version", action="version", version=f"simtool {__version__}")
    sub = ap.add_subparsers(dest="cmd")
    a = sub.add_parser("app", help="open the application")
    a.add_argument("--browser", action="store_true", help="use the browser instead of an own window")
    a.add_argument("--port", type=int, default=0)
    a.add_argument("--instance", help="instance name (several simtool can run at the same time, one project each)")
    a.add_argument("--project", help="project file to open at start")
    a.add_argument("--headless", action="store_true", help="no window and no browser; prints the address")
    li = sub.add_parser("instances", help="list the running instances")
    li.add_argument("--json", action="store_true", help="machine-readable list")
    so = sub.add_parser("stop", help="stop a running instance cleanly (its project is saved)")
    so.add_argument("--instance", default="")
    r = sub.add_parser("run", help="run a YAML case of the harmonics module")
    r.add_argument("case")
    r.add_argument("--out")
    r.add_argument("--no-plots", action="store_true")
    m = sub.add_parser("mcp", help="Claude bridge (MCP server on stdin/stdout)")
    m.add_argument("--instance", help="instance to talk to (or SIMTOOL_INSTANCE); default instance otherwise")
    try:
        args = ap.parse_args(argv)
    except SystemExit:
        splash.close()
        raise
    if args.cmd not in (None, "app") or getattr(args, "headless", False):
        splash.close()                       # the loading screen is only for the window (REQ-GEN-071)
    if args.cmd == "mcp":
        from .mcp import main as mcp_main
        mcp_main(["--instance", args.instance] if args.instance else [])
    elif args.cmd == "instances":
        _instances(args.json)
    elif args.cmd == "stop":
        _stop(args.instance)
    elif args.cmd == "run":
        _run(args.case, args.out, not args.no_plots)
    else:
        from .app import live
        try:
            live.set_instance(getattr(args, "instance", None))
        except ValueError as exc:
            ap.error(str(exc))
        if getattr(args, "headless", False):
            from .app import headless
            try:
                headless.run(args.project, args.port)
            except OSError as exc:
                print(exc, file=sys.stderr)
                sys.exit(2)
            return
        _app(getattr(args, "browser", False), getattr(args, "port", 0), getattr(args, "project", None))


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()          # the executable starts the workers of the PDF figures (REQ-PERF-058)
    main(sys.argv[1:])
