"""Project files on disk (REQ-GEN-036, REQ-GEN-037): save in place, atomic writes, one backup, recovery copy.

The local server reads and writes the project file by its path (the desktop application gets the path from the
native file dialog). A save is written to a temporary file in the same folder and then renamed over the project
file, so the file is either the old one or the new one, never half written. The first time a file is overwritten
in a session, its previous content is kept next to it as ``<file>.bak`` (one backup, replaced each session).

Projects that have no file yet are never written anywhere the user did not choose: only a recovery copy in the user
folder is kept, offered at the next start after a crash or a closed window.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
from pathlib import Path

from .branding import user_dir

#: files already backed up in this session (only the state before the first overwrite is kept)
_BACKED_UP: set[str] = set()


def _norm(path: str) -> Path:
    p = Path(str(path or "").strip().strip('"')).expanduser()
    if not str(path or "").strip():
        raise ValueError("No file name was given")
    return p


def read(path: str) -> tuple[str, Path]:
    p = _norm(path)
    if not p.is_file():
        raise ValueError(f"The file «{p}» does not exist (moved, renamed or on a drive that is not connected)")
    try:
        return p.read_text(encoding="utf-8-sig"), p.resolve()
    except OSError as exc:
        raise ValueError(f"The file «{p}» cannot be read: {exc.strerror or exc}") from None
    except UnicodeDecodeError:
        raise ValueError(f"The file «{p.name}» is not a text (YAML) project file") from None


def write_atomic(p: Path, text: str) -> None:
    """Writes the whole text or nothing: temporary file in the same folder, flushed, then renamed over ``p``."""
    data = text.encode("utf-8")
    fd, tmp = tempfile.mkstemp(prefix=f".{p.name}.", suffix=".tmp", dir=str(p.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def save(path: str, text: str, backup: bool = True) -> dict:
    """Saves the project text to ``path`` (in place). Returns {path, name, time, backup}."""
    p = _norm(path)
    if p.suffix.lower() not in (".simtool", ".yaml", ".yml"):      # REQ-GEN-044: a new file gets .simtool
        p = p.with_name(p.name + ".simtool")
    if not p.parent.is_dir():
        raise ValueError(f"The folder «{p.parent}» does not exist (deleted, or a drive that is not connected)")
    if p.exists() and not os.access(p, os.W_OK):
        raise ValueError(f"The file «{p.name}» is read-only")
    bak = None
    key = str(p.resolve())
    existed = p.is_file()
    try:
        if backup and existed and key not in _BACKED_UP:
            bak = p.with_name(p.name + ".bak")
            shutil.copyfile(p, bak)
        write_atomic(p, text)
    except OSError as exc:
        raise ValueError(f"The project could not be saved to «{p}»: {exc.strerror or exc}") from None
    if existed:
        _BACKED_UP.add(key)
    return {"path": str(p.resolve()), "name": p.name, "time": time.time(), "backup": str(bak) if bak else None}


# ------------------------------------------------------------------ recovery copy (REQ-GEN-037)
def recovery_dir() -> Path:
    """One recovery copy per instance (REQ-AST-017): the default instance keeps the place of earlier versions."""
    from . import live
    d = user_dir() / "recent"
    return d if live.INSTANCE == live.DEFAULT else d / "instances" / live.INSTANCE


def _rec_files() -> tuple[Path, Path]:
    d = recovery_dir()
    return d / "recovery.yaml", d / "recovery.json"


def save_recovery(text: str, name: str = "", path: str | None = None) -> dict:
    y, j = _rec_files()
    y.parent.mkdir(parents=True, exist_ok=True)
    meta = {"name": name or "project.yaml", "path": path or None, "time": time.time()}
    write_atomic(y, text)
    write_atomic(j, json.dumps(meta))
    return meta


def recovery() -> dict | None:
    y, j = _rec_files()
    if not y.is_file():
        return None
    try:
        meta = json.loads(j.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        meta = {"name": "project.yaml", "path": None, "time": y.stat().st_mtime}
    return {**meta, "text": y.read_text(encoding="utf-8")}


def clear_recovery() -> None:
    for f in _rec_files():
        f.unlink(missing_ok=True)
