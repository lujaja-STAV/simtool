"""Imported lists, kept in the user folder and never in the project file or the repository (REQ-SCH-007).

Each imported workbook is stored once as JSON, named by the SHA-256 of its bytes; the project keeps only that hash
(revisions, REQ-SCH-008). On another computer the lists are imported again from the Excel files.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import yaml

from ..app.branding import user_dir

_EXAMPLE_LIB = Path(__file__).with_name("network_example.yaml")
_CACHE: dict[str, dict] = {}


def folder() -> Path:
    return user_dir() / "schematics"


def put(raw: bytes, parsed: dict) -> str:
    h = hashlib.sha256(raw).hexdigest()[:24]
    folder().mkdir(parents=True, exist_ok=True)
    (folder() / f"{h}.json").write_text(json.dumps(parsed, ensure_ascii=False), encoding="utf-8")
    _CACHE[h] = parsed
    return h


def get(h: str) -> dict | None:
    if h in _CACHE:
        return _CACHE[h]
    if h.startswith("example-"):                      # lists of the example project: regenerated anywhere
        from . import example, lists
        for name, raw in example.workbooks().items():
            if example.example_hash(name) == h:
                _CACHE[h] = lists.read(raw, name)
                return _CACHE[h]
        return None
    f = folder() / f"{h}.json"
    if not f.is_file():
        return None
    _CACHE[h] = json.loads(f.read_text(encoding="utf-8"))
    return _CACHE[h]


# ------------------------------------------------------------------ network model (REQ-SCH-054…063)
def model_file() -> Path:
    return user_dir() / "schematics_model.yaml"


def _legacy_file() -> Path:
    return user_dir() / "schematics_library.yaml"


def company_model_file() -> Path | None:
    """Company network model next to the executable or in the installed brand folder (never in Git)."""
    from ..app.branding import candidate_dirs, company_dir
    for d in [x for x in candidate_dirs() if "branding" in str(x)] + [company_dir()]:
        f = d / "schematics_model.yaml"
        if f.is_file() and d != user_dir() / "branding":
            return f
    return None


def model_text() -> str:
    """Text of the user's model (the older library file is read when there is no model yet)."""
    for f in (model_file(), _legacy_file()):
        if f.is_file():
            return f.read_text(encoding="utf-8")
    return _EXAMPLE_LIB.read_text(encoding="utf-8")


def user_model() -> dict:
    from .netmodel import parse
    return parse(model_text(), generated=False)


def company_model() -> dict | None:
    from .netmodel import parse
    f = company_model_file()
    if f is None:
        return None
    try:
        return parse(f.read_text(encoding="utf-8"), generated=True)
    except ValueError:
        return None


def save_model(model: dict) -> dict:
    from .netmodel import dump
    model_file().parent.mkdir(parents=True, exist_ok=True)
    model_file().write_text(dump(model), encoding="utf-8")
    return model


def library_text() -> str:
    """The user model as text (advanced editor)."""
    from .netmodel import dump
    return dump(user_model())


def library() -> list[dict]:
    """Entries that apply: the user's, then the company model's where the user has none (REQ-SCH-054 (4))."""
    from .netmodel import entries_with_origin
    comp = company_model()
    return entries_with_origin(user_model()["entries"], comp["entries"] if comp else [])


def add_classes(entries: list[dict]) -> list[dict]:
    """Adds entries for device classes that have none (REQ-SCH-033)."""
    m = user_model()
    for e in entries:
        t = str(e.get("type") or "").strip()
        if not t:
            continue
        kind = e.get("kind") or "none"
        body = {"bridge": {"rule": "terminal"}, "terminal": {"rule": "terminal"}, "none": {"links": []},
                "contact": {"links": [{"a": "1", "b": "2", "kind": "contact"}]},
                "fuse": {"links": [{"a": "1", "b": "2", "kind": "fuse"}]}}.get(kind, {"links": []})
        m["entries"].append({"match": {"type": t}, **body, "status": "confirmed"})
    save_model(m)
    return library()


def teach(entry: dict) -> list[dict]:
    """What the user taught on a device (REQ-SCH-049) into the user model; an entry with the same match is
    replaced. Taught entries are confirmed (REQ-SCH-058)."""
    from .netmodel import match_key
    m = user_model()
    k = match_key(entry["match"])
    m["entries"] = [e for e in m["entries"] if match_key(e.get("match")) != k] + [{**entry, "status": "confirmed"}]
    save_model(m)
    return library()


def save_library(text: str) -> list[dict]:
    """Advanced editor: the whole user model as text, checked before it is stored."""
    from .netmodel import parse, validate
    m = parse(text, generated=False)
    v = validate(m)
    if v["errors"]:
        raise ValueError("Network model not saved: " + "; ".join(v["errors"][:8]))
    save_model(m)
    return library()
