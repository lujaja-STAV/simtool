"""Library of converter models in the user folder (REQ-HARM-040), the same pattern as the battery models: company data,
kept in ``converter_models/`` of the user folder and never in the repository, plus the read-only built-in library of the
executable (REQ-VEH-047). Every operation is whole or nothing."""
from __future__ import annotations

import os
import re
from pathlib import Path

from ..core import builtin
from ..core.filetypes import ext, files_in
from . import convfile

FAMILY = "converter_models"


class Exists(Exception):
    """A model with the same name is already in the library: the caller asks before replacing it."""


def lib_dir() -> Path:
    from ..app.branding import user_dir
    return user_dir() / FAMILY


def _read(f: Path) -> dict:
    return convfile.parse(f.read_bytes(), f.name)


def _files() -> list[tuple[Path, bool]]:
    """(file, built-in) of every model: those of the user folder first."""
    return [(f, False) for f in files_in(lib_dir(), "converter", recursive=True)] + [(f, True) for f in builtin.files(FAMILY)]


def models() -> list[dict]:
    out, names = [], set()
    for f, b in _files():
        folder = builtin.folder_supplier(f, lib_dir(), builtin.family_dir(FAMILY))
        try:
            m = _read(f)
        except (OSError, ValueError) as exc:
            out.append({"name": f.stem, "file": f.name, "builtin": b, "error": str(exc), "supplier": folder})
            continue
        if b and m["name"] in names:                                # a model of the user with the same name wins
            continue
        names.add(m["name"])
        out.append({"name": m["name"], "file": f.name, "builtin": b, "supplier": (m.get("supplier") or "").strip() or folder,
                    "figures": convfile.summary(m)})
    return out


def _find(name: str, own_only: bool = False) -> tuple[Path, bool] | None:
    for f, b in _files():
        if b and own_only:
            continue
        try:
            if _read(f)["name"] == name:
                return f, b
        except (OSError, ValueError):
            continue
    return None


def load(name: str) -> dict:
    found = _find(name)
    if found is None:
        raise ValueError(f"Converter model «{name}» not found in the library")
    return _read(found[0])


def save(model: dict, replace: bool = False) -> Path:
    problems = convfile.check(model)
    if problems:
        raise ValueError("The model cannot be saved:\n- " + "\n- ".join(problems))
    same = _find(model["name"], own_only=True)
    if same and not replace:
        raise Exists(model["name"])
    lib_dir().mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^A-Za-z0-9_.-]+", "_", model["name"].strip()).strip("_.") or "converter"
    target = same[0].with_suffix(ext("converter")) if same else lib_dir() / f"{slug}{ext('converter')}"
    if target.exists() and not (same and target == same[0]):
        raise ValueError(f"The file name «{target.name}» is already used by another model of the library")
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(convfile.to_yaml(model), encoding="utf-8")
    os.replace(tmp, target)
    if same and same[0] != target:
        same[0].unlink(missing_ok=True)
    return target


def delete(name: str) -> None:
    found = _find(name)
    if found is None:
        raise ValueError(f"Converter model «{name}» not found in the library")
    if found[1]:
        raise ValueError(f"«{name}» is a built-in model of the application: it cannot be removed")
    found[0].unlink()
