"""Built-in model library shipped with the executable (REQ-VEH-047, REQ-GEN-043).

A folder ``library/`` with one sub-folder per family (``battery_models/``, ``thermal_models/``) is bundled with the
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


def files(family: str) -> list[Path]:
    """The built-in model files of a family (``*.yaml``, also in sub-folders), sorted."""
    d = family_dir(family)
    return sorted(d.rglob("*.yaml")) if d else []
