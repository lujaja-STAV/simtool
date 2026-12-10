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


BAR_CELLS = 12
TICK_S = 0.12        # the progress bar moves this often while the application loads
_send_lock = threading.Lock()
_label = ""
_target = 0.0        # where the bar heads for in the current step (0…1)
_shown = 0.0         # where the bar is
_ticker = None
_stop = threading.Event()   # set when the screen closes: the bar stops at once


def bar(fraction: float, blink: bool = False) -> str:
    """The progress bar as text (the only part of the loading screen that can change): ● done, ○ to do; with
    ``blink`` the next cell is lit too, so that the bar pulses while a step takes long."""
    n = max(0, min(BAR_CELLS, int(fraction * BAR_CELLS)))
    cells = ["\u25cf"] * n + ["\u25cb"] * (BAR_CELLS - n)
    if blink and n < BAR_CELLS:
        cells[n] = "\u25cf"
    return " ".join(cells)


def _send(m, text: str) -> bool:
    with _send_lock:
        if _closed or not m.is_alive():
            return False
        m.update_text(text)
        return True


def _tick() -> None:
    """Moves the bar a little towards the target of the current step, so it never looks stuck."""
    global _shown
    k = 0
    while not _closed:
        if _stop.wait(TICK_S):
            return
        m = _mod
        if m is None or _closed:
            return
        k += 1
        _shown += max(0.0, _target - _shown) * 0.04          # creeps towards the end of the step, never past it
        try:
            if not _send(m, f"{bar(_shown, blink=k % 4 < 2)}     {_label}"):
                return
        except Exception:  # noqa: BLE001
            return


def update(text: str, target: float | None = None) -> None:
    """Progress text on the loading screen; ``target`` (0…1) is where the bar heads for during this step."""
    global _label, _target, _shown, _ticker
    m = _module()
    if m is None:
        _log(f"update {text!r}: no loading screen (closed={_closed})")
        return
    _label = text
    if target is not None:
        _shown = max(_shown, _target)          # the previous step is done
        _target = max(_target, min(1.0, target))
    try:
        if _send(m, f"{bar(_shown)}     {text}"):
            _log(f"update {text!r}: sent")
        else:
            _log(f"update {text!r}: not alive")
    except Exception as exc:  # noqa: BLE001 — the loading screen must never stop the application
        _log(f"update {text!r}: {exc!r}")
    if _ticker is None:
        _ticker = threading.Thread(target=_tick, name="splash-progress", daemon=True)
        _ticker.start()


def close(why: str = "") -> None:
    """Closes the loading screen; safe to call several times and from any thread."""
    global _closed
    m = _module()
    if m is None:
        _closed = True
        _stop.set()
        return
    try:
        with _send_lock:
            _closed = True
            _stop.set()
            m.close()
        _log(f"close ({why or 'called'}): done, alive={_alive(m)}")
    except Exception as exc:  # noqa: BLE001
        _log(f"close ({why or 'called'}): {exc!r}")


def close_later(seconds: float) -> None:
    """Closes the loading screen after ``seconds`` at the latest."""
    t = threading.Timer(seconds, close, kwargs={"why": f"after {seconds:g} s"})
    t.daemon = True
    t.start()
