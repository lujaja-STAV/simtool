"""Built-in model library shipped with the executable (REQ-VEH-047, REQ-GEN-043).

A folder ``library/`` with one sub-folder per family (``battery_models/``, ``thermal_models/``, ``converter_models/``) is bundled with the
executable by ``packaging/bundle_library.py`` on the computers of the company. It is read-only, never in Git, and
absent from the executable published on GitHub (then the built-in library is empty).

Where it is looked for, in this order: the folder named by ``SIMTOOL_BUILTIN_LIBRARY``; ``library/`` inside the
bundle of the executable (PyInstaller); ``library/`` next to the executable.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path


def root() -> Path | None:
    cands = []
    env = os.environ.get("SIMTOOL_BUILTIN_LIBRARY")
    if env:
        return Path(env) if Path(env).is_dir() else None          # an explicit folder is the only one looked at
    if getattr(sys, "frozen", False):
        if getattr(sys, "_MEIPASS", None):
            cands.append(Path(sys._MEIPASS) / "library")
        cands.append(Path(sys.executable).resolve().parent / "library")
    return next((c for c in cands if c.is_dir()), None)


def family_dir(family: str) -> Path | None:
    r = root()
    d = r / family if r else None
    return d if d is not None and d.is_dir() else None


#: kind of the model files of each family (REQ-GEN-044: their own extension, or .yaml/.yml of earlier versions)
FAMILY_KIND = {"battery_models": "battery", "thermal_models": "motor", "converter_models": "converter"}


def files(family: str) -> list[Path]:
    """The built-in model files of a family (own extension or ``*.yaml``/``*.yml``, also in sub-folders), sorted."""
    from .filetypes import files_in
    d = family_dir(family)
    kind = FAMILY_KIND.get(family)
    if not d:
        return []
    return files_in(d, kind, recursive=True) if kind else sorted(d.rglob("*.yaml"))


def folder_supplier(f: Path, *roots: Path | None) -> str:
    """REQ-VEH-102: the supplier of a model file from its place in a library: the first sub-folder, under the first
    root that holds the file, of the folders it is in («» when the file is straight in the root)."""
    for r in roots:
        if r is None:
            continue
        try:
            parts = Path(f).resolve().relative_to(Path(r).resolve()).parts
        except ValueError:
            continue
        return parts[0] if len(parts) > 1 else ""
    return ""
