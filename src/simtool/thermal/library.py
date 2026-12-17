"""Library of motor thermal models (REQ-THERM-024).

A *motor thermal model* is a YAML file with the whole model of one traction motor (Appendix A of the thermal
requirements): the thermal-network parameters (A.5) and the motor data (A.6) with the harmonic curves::

    name: Motor X                      # optional (default: the file name)
    network: {n_max: …, C_WS: …, …}    # A.5 (keys not given take the generic values and are reported)
    motor:                             # A.6
      ZP: …
      …
      harmonic: {<pattern>: {traction: [[f_Hz, P_W], …], braking: [[f_Hz, P_W], …]}}

The same format as the local defaults file. Models are company data: they are imported from the application into the
user folder (``thermal_models/``), never into the repository; the executable of the company computers also carries a
read-only built-in library (REQ-VEH-047, :mod:`..core.builtin`). The file is checked completely before anything
changes (REQ-VEH-046, :mod:`.modelfile`). When a model is given to a motor component, its data
are copied into the component (``params.loss_data``, with the network in ``loss_data.network``), so the project
file is self-contained.
"""
from __future__ import annotations

import copy
import os
import re
from pathlib import Path

import yaml

from ..core import builtin
from ..core.filetypes import ext, files_in
from . import defaults as dflt
from . import modelfile
from .losses import check  # noqa: F401  (kept: other modules import it from here)

FAMILY = "thermal_models"


class Exists(Exception):
    """A model with the same name is already in the library: the caller asks before replacing it."""


def lib_dir() -> Path:
    from ..app.branding import user_dir
    return user_dir() / FAMILY


def _slug(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", s.strip()).strip("_.") or "motor"


def parse(text, filename: str = "model.yaml") -> dict:
    """A model from the text (or bytes) of a YAML file, checked completely (REQ-VEH-046): one error that lists every
    problem. See :mod:`.modelfile`."""
    m = modelfile.parse(text, filename)
    m.pop("network_given", None)
    return m


def to_yaml(model: dict, only: list[str] | None = None) -> str:
    """The file of a model. ``only``: the network keys to write (those the original file gave: nothing is invented)."""
    m = {**model["motor"], "harmonic": model["harmonic"]}
    net = model["network"] if only is None else {k: v for k, v in model["network"].items() if k in only}
    doc = {"format": modelfile.FORMAT, "name": model["name"]}
    if model.get("supplier"):                          # REQ-VEH-102
        doc["supplier"] = model["supplier"]
    doc["network"] = net
    if model.get("topology"):                          # REQ-THERM-051: the network of the motor (A.7)
        doc["topology"] = model["topology"]
    doc["motor"] = m
    return yaml.safe_dump(doc, sort_keys=False, allow_unicode=True)


def _entries() -> list[dict]:
    """Every model file: those of the user folder, then the built-in ones (REQ-VEH-047) whose name is not taken."""
    out, names = [], set()
    own = files_in(lib_dir(), "motor", recursive=True)  # .simmot and the .yaml of earlier versions (REQ-GEN-044);
    #                                                     sub-folders give the supplier (REQ-VEH-102)
    for builtin_, files in ((False, own), (True, builtin.files(FAMILY))):
        for f in files:
            try:
                m = modelfile.parse(f.read_bytes(), f.name)
                given = m.pop("network_given")
                e = {"file": f, "builtin": builtin_, "name": m["name"], "model": m, "supplier": supplier(m, f),
                     "defaulted": [k for k, v in dflt.NETWORK.items() if k not in given and v != 0.0]}
            except (OSError, ValueError) as exc:
                e = {"file": f, "builtin": builtin_, "name": f.stem, "error": str(exc), "supplier": supplier({}, f)}
            if builtin_ and "error" not in e and e["name"] in names:
                continue
            names.add(e["name"])
            out.append(e)
    return out


def save(model: dict, replace: bool = False, network_given: list[str] | None = None) -> Path:
    """Adds a model (already checked) to the user library. With the name of another one: ``Exists`` unless ``replace``.
    Whole or nothing. ``network_given``: the network keys that the original file gave (only those are written, so the
    library keeps reporting the ones that take the generic values)."""
    problems = modelfile.check(yaml.safe_load(to_yaml(model, network_given)), model["name"])[0]
    if problems:
        raise ValueError("The model cannot be saved:\n- " + "\n- ".join(problems))
    same = next((e for e in _entries() if e["name"] == model["name"] and not e["builtin"]), None)
    if same is not None and not replace:
        raise Exists(model["name"])
    lib_dir().mkdir(parents=True, exist_ok=True)
    old = same["file"] if same else None
    target = old.with_suffix(ext("motor")) if old is not None else lib_dir() / f"{_slug(model['name'])}{ext('motor')}"
    if target.exists() and target != old:
        raise ValueError(f"The file name «{target.name}» is already used by another model of the library")
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(to_yaml(model, network_given), encoding="utf-8")
    os.replace(tmp, target)
    if old is not None and old != target:              # a .yaml of an earlier version replaced: written as .simmot
        old.unlink(missing_ok=True)
    return target


def supplier(m: dict, f: Path) -> str:
    """REQ-VEH-102: the key ``supplier`` of the file, else the first sub-folder of the library that holds it."""
    return (m.get("supplier") or "").strip() or builtin.folder_supplier(f, lib_dir(), builtin.family_dir(FAMILY))


def figures(m: dict) -> dict:
    """Key figures of a model for the library picker (REQ-VEH-102): pole pairs, traction voltage, pulse patterns."""
    mot = m["motor"]
    return {"ZP": mot.get("ZP"), "U_TRAC_V": mot.get("U_TRAC"), "patterns": len(m["harmonic"])}


def models() -> list[dict]:
    """The models of the library: name, file, supplier, pulse patterns and key figures, built-in or not, or the error
    that stops reading one."""
    return [({"name": e["name"], "file": e["file"].name, "builtin": e["builtin"], "supplier": e["supplier"], "error": e["error"]}
             if "error" in e else
             {"name": e["name"], "file": e["file"].name, "builtin": e["builtin"], "supplier": e["supplier"],
              "patterns": list(e["model"]["harmonic"]), "figures": figures(e["model"])})
            for e in _entries()]


def load(name: str) -> dict:
    for e in _entries():
        if (e["name"] == name or e["file"].name == name) and "model" in e:
            return e["model"]
    raise ValueError(f"Motor thermal model «{name}» not found in the library")


def defaulted(name: str) -> list[str]:
    """The network parameters that the file of a library model does not give (they take the generic values)."""
    for e in _entries():
        if (e["name"] == name or e["file"].name == name) and "model" in e:
            return e["defaulted"]
    return []


def delete(name: str) -> None:
    for e in _entries():
        if e["name"] == name or e["file"].name == name:
            if e["builtin"]:
                raise ValueError(f"«{name}» is a built-in model of the application: it cannot be removed")
            e["file"].unlink()
            return
    raise ValueError(f"Motor thermal model «{name}» not found in the library")


def loss_data(model: dict) -> dict:
    """What is stored in the motor component when the model is given to it."""
    out = {"motor": copy.deepcopy(model["motor"]), "harmonic": copy.deepcopy(model["harmonic"]),
           "network": copy.deepcopy(model["network"]), "source": model["name"], "model": model["name"]}
    if model.get("supplier"):
        out["supplier"] = model["supplier"]
    if model.get("topology"):
        out["topology"] = copy.deepcopy(model["topology"])
    return out


def from_component(data: dict, network: dict, name: str) -> dict:
    """A model from the data of a motor component (to export it and give it to colleagues)."""
    out = {"name": data.get("model") or name, "network": network, "motor": copy.deepcopy(data["motor"]),
           "harmonic": copy.deepcopy(data["harmonic"])}
    if data.get("supplier"):
        out["supplier"] = data["supplier"]
    if data.get("topology"):
        out["topology"] = copy.deepcopy(data["topology"])
    return out
