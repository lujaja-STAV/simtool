"""Loading screen of the executable (REQ-GEN-071).

The PyInstaller bootloader shows ``packaging/splash.png`` as soon as ``simtool.exe`` is opened, before Python starts;
these functions write the progress on it and close it. Outside the executable (``python -m simtool``), or when the
executable was built without it, they do nothing.

Inside the executable every step is written to ``<user folder>/logs/splash.log`` (new file at each start), so a screen
that does not close can be diagnosed on the computer where it happens.
"""
from __future__ import annotations

import os
import sys
import threading
import time

SAFETY_S = 15.0      # the loading screen closes after this at the latest

_closed = False
_mod = None          # pyi_splash once imported: importing it removes _PYI_SPLASH_IPC from the environment
_t0 = time.monotonic()
_log_lock = threading.Lock()


def log_path():
    from .branding import user_dir
    return user_dir() / "logs" / "splash.log"


def _log(msg: str, new: bool = False) -> None:
    """One line in splash.log, only inside the executable (or with SIMTOOL_SPLASH_LOG=1); never fails."""
    if not (getattr(sys, "frozen", False) or os.environ.get("SIMTOOL_SPLASH_LOG") == "1"):
        return
    try:
        p = log_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        with _log_lock, open(p, "w" if new else "a", encoding="utf-8") as f:
            f.write(f"{time.monotonic() - _t0:8.3f} s  [{threading.current_thread().name}]  {msg}\n")
    except Exception:  # noqa: BLE001
        pass


def _module():
    global _mod
    if _closed:
        return None
    if _mod is None:
        if "_PYI_SPLASH_IPC" not in os.environ:      # set by the bootloader only when it shows the screen
            return None
        try:
            import pyi_splash  # only exists inside an executable built with a Splash target
        except Exception as exc:  # noqa: BLE001
            _log(f"import pyi_splash failed: {exc!r}")
            return None
        _mod = pyi_splash
        _log(f"pyi_splash imported, alive={_alive(_mod)}")
        close_later(SAFETY_S)                        # never left on screen, whatever happens next
    return _mod


def _alive(m) -> bool:
    try:
        return bool(m.is_alive())
    except Exception:  # noqa: BLE001
        return False


def start() -> None:
    """Called first thing at start: worker processes inherit this and never show the loading screen again."""
    if os.environ.get("PYINSTALLER_SUPPRESS_SPLASH_SCREEN") != "1":
        from .. import __version__
        exe = sys.executable
        try:
            built = time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(exe)))
        except OSError:
            built = "?"
        _log(f"start: simtool {__version__}, {exe} (built {built}), "
             f"_PYI_SPLASH_IPC={'_PYI_SPLASH_IPC' in os.environ}", new=True)
    os.environ["PYINSTALLER_SUPPRESS_SPLASH_SCREEN"] = "1"


_send_lock = threading.Lock()
_target = 0.0        # share of the loading done when the current step ends (0…1)


def message(text: str, target: float) -> str:
    """What the loading screen receives: «<percent>|<text>». Its own script draws the bar and eases it towards the
    percentage (``packaging/make_splash.py``, PROGRESS_TCL), so the bar moves even while Python is busy."""
    return f"{round(max(0.0, min(1.0, target)) * 100)}|{text}"


def _send(m, text: str) -> bool:
    with _send_lock:
        if _closed or not m.is_alive():
            return False
        m.update_text(text)
        return True


def update(text: str, target: float | None = None) -> None:
    """Progress text on the loading screen; the bar heads for ``target`` (0…1) during this step."""
    global _target
    m = _module()
    if m is None:
        _log(f"update {text!r}: no loading screen (closed={_closed})")
        return
    if target is not None:
        _target = max(_target, target)
    try:
        if _send(m, message(text, _target)):
            _log(f"update {text!r} ({_target:.0%}): sent")
        else:
            _log(f"update {text!r}: not alive")
    except Exception as exc:  # noqa: BLE001 — the loading screen must never stop the application
        _log(f"update {text!r}: {exc!r}")


def close(why: str = "") -> None:
    """Closes the loading screen; safe to call several times and from any thread."""
    global _closed
    m = _module()
    if m is None:
        _closed = True
        return
    try:
        with _send_lock:
            _closed = True
            m.close()
        _log(f"close ({why or 'called'}): done, alive={_alive(m)}")
    except Exception as exc:  # noqa: BLE001
        _log(f"close ({why or 'called'}): {exc!r}")


def close_later(seconds: float) -> None:
    """Closes the loading screen after ``seconds`` at the latest."""
    t = threading.Timer(seconds, close, kwargs={"why": f"after {seconds:g} s"})
    t.daemon = True
    t.start()
