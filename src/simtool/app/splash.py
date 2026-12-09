"""Loading screen of the executable (REQ-GEN-071).

The PyInstaller bootloader shows ``packaging/splash.png`` as soon as ``simtool.exe`` is opened, before Python starts;
these functions write the progress on it and close it. Outside the executable (``python -m simtool``), or when the
executable was built without it, they do nothing.
"""
from __future__ import annotations

import os
import threading

_closed = False


def _module():
    if _closed or "_PYI_SPLASH_IPC" not in os.environ:     # set by the bootloader only when it shows the screen
        return None
    try:
        import pyi_splash  # only exists inside an executable built with a Splash target
    except ImportError:
        return None
    return pyi_splash


def start() -> None:
    """Called first thing at start: worker processes inherit this and never show the loading screen again."""
    os.environ["PYINSTALLER_SUPPRESS_SPLASH_SCREEN"] = "1"


def update(text: str) -> None:
    """Progress text on the loading screen."""
    m = _module()
    if m is None:
        return
    try:
        if m.is_alive():
            m.update_text(text)
    except Exception:  # noqa: BLE001 — the loading screen must never stop the application
        pass


def close() -> None:
    """Closes the loading screen; safe to call several times and from any thread."""
    global _closed
    m = _module()
    _closed = True
    if m is None:
        return
    try:
        m.close()
    except Exception:  # noqa: BLE001
        pass


def close_later(seconds: float) -> None:
    """Closes the loading screen after ``seconds`` at the latest (if the page never says it has loaded)."""
    t = threading.Timer(seconds, close)
    t.daemon = True
    t.start()
