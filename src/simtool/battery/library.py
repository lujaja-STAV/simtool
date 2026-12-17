"""Library of traction battery models in the user folder (REQ-VEH-040), the same pattern as the motor thermal models.

Models are company data: they are kept in ``battery_models/`` of the user folder, never in the repository. Every
operation is whole or nothing: a file that fails any check leaves the library exactly as it was (REQ-VEH-041).
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from ..core import builtin
from ..core.filetypes import ext, files_in
from . import file as bfile
from .model import states_of


class Exists(Exception):
    """A model with the same name is already in the library: the caller asks before replacing it."""


def lib_dir() -> Path:
    from ..app.branding import user_dir
    return user_dir() / "battery_models"


def _slug(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", s.strip()).strip("_.") or "battery"


def _read(f: Path) -> dict:
    return bfile.parse(f.read_bytes(), f.name)


FAMILY = "battery_models"


def _files(with_builtin: bool = True) -> list[Path]:
    """The model files: those of the user folder, then the built-in ones of the executable (REQ-VEH-047)."""
    own = files_in(lib_dir(), "battery", recursive=True)   # .simbat and the .yaml of earlier versions (REQ-GEN-044);
    #                                                        sub-folders give the supplier (REQ-VEH-102)
    return own + (builtin.files(FAMILY) if with_builtin else [])


def _is_builtin(f: Path) -> bool:
    return not _under(f, lib_dir())


def _under(f: Path, d: Path) -> bool:
    try:
        Path(f).resolve().relative_to(Path(d).resolve())
        return True
    except ValueError:
        return False


def supplier(m: dict, f: Path) -> str:
    """REQ-VEH-102: the key ``supplier`` of the file, else the first sub-folder of the library that holds it."""
    return (m.get("supplier") or "").strip() or builtin.folder_supplier(f, lib_dir(), builtin.family_dir(FAMILY))


def figures(m: dict) -> dict:
    """Key figures of a model for the library picker (REQ-VEH-102): pack = nominal voltage, energy, 30 s peak C-rate;
    cell = nominal voltage and capacity."""
    c = m["cell"]
    if m["kind"] == "pack":
        p = m["pack"]
        out = {"U_nom_V": p["ns"] * c["nominal_V"], "capacity_Ah": p["np"] * c["capacity_Ah"],
               "E_kWh": p["ns"] * p["np"] * c["capacity_Ah"] * c["nominal_V"] / 1000.0}
        if p.get("c_peak_30s"):
            out["c_peak_30s"] = p["c_peak_30s"]
        return out
    return {"U_nom_V": c["nominal_V"], "capacity_Ah": c["capacity_Ah"]}


def models() -> list[dict]:
    """The models of the library: name, file, kind and states, or the error that stops reading one."""
    out, names = [], set()
    for f in _files():
        b = _is_builtin(f)
        try:
            m = _read(f)
            if b and m["name"] in names:                    # a model of the user with the same name wins
                continue
            names.add(m["name"])
            out.append({"name": m["name"], "file": f.name, "builtin": b, "kind": m["kind"], "states": states_of(m),
                        "supplier": supplier(m, f), "figures": figures(m)})
        except (OSError, ValueError) as exc:
            out.append({"name": f.stem, "file": f.name, "builtin": b, "error": str(exc),
                        "supplier": builtin.folder_supplier(f, lib_dir(), builtin.family_dir(FAMILY))})
    return out


def _find(name: str, with_builtin: bool = True) -> Path | None:
    for f in _files(with_builtin):
        try:
            if _read(f)["name"] == name or f.name == name:
                return f
        except (OSError, ValueError):
            if f.stem == name or f.name == name:
                return f
    return None


def save(model: dict, replace: bool = False) -> Path:
    """Adds a model (already checked). With the name of another model: ``Exists`` unless ``replace``."""
    problems = bfile.check(model)
    if problems:
        raise ValueError("The model cannot be saved:\n- " + "\n- ".join(problems))
    same = _find(model["name"], with_builtin=False)
    if same is not None and not replace:
        raise Exists(model["name"])
    lib_dir().mkdir(parents=True, exist_ok=True)
    target = same.with_suffix(ext("battery")) if same is not None else lib_dir() / f"{_slug(model['name'])}{ext('battery')}"
    if target.exists() and target != same:
        raise ValueError(f"The file name «{target.name}» is already used by another model of the library")
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(bfile.to_yaml(model), encoding="utf-8")
    os.replace(tmp, target)                                      # whole or nothing
    if same is not None and same != target:                      # a .yaml of an earlier version: now .simbat
        same.unlink(missing_ok=True)
    return target


def load(name: str) -> dict:
    f = _find(name)
    if f is None:
        raise ValueError(f"Battery model «{name}» not found in the library")
    return _read(f)


def delete(name: str) -> None:
    f = _find(name)
    if f is None:
        raise ValueError(f"Battery model «{name}» not found in the library")
    if _is_builtin(f):
        raise ValueError(f"«{name}» is a built-in model of the application: it cannot be removed")
    f.unlink()
