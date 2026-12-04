"""Instance without a window (REQ-AST-018): opens a project at start, serves it to the Claude bridge and to any
page that watches it (REQ-AST-020), and saves the changes to the project file itself, since there may be no page.

The save rules are those of the application (REQ-GEN-036/037): the project file is written in place, whole or
nothing, with one backup per session; while a page is watching, the page saves as usual and the server only steps in
when nobody has saved a change for a while. If the file cannot be written, a recovery copy is kept.
"""
from __future__ import annotations

import signal
import threading
import time

from . import api, files, live

#: seconds after the last change before the server writes it (a page watching saves first, as usual)
SETTLE_S = 2.0
#: a page that polled within this time is considered to be watching and saving
PAGE_S = 10.0


def open_project(path: str) -> dict:
    """Load the project file into the shared project of this instance (migrated like any opened project)."""
    r = api.file_open(path)
    live.LIVE.push_ui(r["project"])
    live.LIVE.path, live.LIVE.name, live.LIVE.headless = r["path"], r["filename"], True
    live.LIVE.saved_rev = live.LIVE.rev
    return r


def save_now(reason: str = "") -> bool:
    """Write the live project to its file if it has unsaved changes; a recovery copy if that fails."""
    L = live.LIVE
    rev, project = L.get_quiet()
    if project is None or rev <= L.saved_rev:
        return False
    try:
        if not L.path:
            raise OSError("no project file")
        api.file_save(project, L.path, "")
        L.saved_rev = rev
        return True
    except Exception as exc:  # noqa: BLE001 — never lose a change: keep the recovery copy
        try:
            files.save_recovery(api.dump_yaml(project), L.name or "project.yaml", L.path)
        except OSError:
            pass
        print(f"Project not saved{(' (' + reason + ')') if reason else ''}: {exc}; recovery copy kept")
        return False


def _autosave_loop() -> None:
    L = live.LIVE
    while not L.stop.wait(1.0):
        if L.rev > L.saved_rev and time.time() - L.changed_at >= SETTLE_S:
            if not L.page_active(PAGE_S) or time.time() - L.changed_at >= 3 * PAGE_S:
                save_now("autosave")


def run(project: str | None, port: int = 0) -> None:
    """``simtool app --headless``: no window, no browser; prints the address and waits for a stop request."""
    from .server import start
    from .. import __version__
    if project:
        open_project(project)
    srv, url = start(port)
    live.publish(url, project_file=live.LIVE.path, headless=True)
    t = threading.Thread(target=_autosave_loop, daemon=True)
    t.start()

    def _stop(*_):
        live.LIVE.stop.set()
    for sig in (signal.SIGINT, signal.SIGTERM, getattr(signal, "SIGBREAK", None)):
        if sig is not None:
            try:
                signal.signal(sig, _stop)
            except (ValueError, OSError):
                pass
    print(f"simtool {__version__} · instance «{live.INSTANCE}» at {url}"
          + (f" · project {live.LIVE.path}" if live.LIVE.path else "") + " · no window", flush=True)
    try:
        while not live.LIVE.stop.wait(0.5):
            pass
    finally:
        save_now("stop")
        srv.shutdown()
        live.withdraw()
        print(f"Instance «{live.INSTANCE}» stopped", flush=True)
