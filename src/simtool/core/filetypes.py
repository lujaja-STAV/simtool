"""Own file extensions of simtool and the identifier of every file (REQ-GEN-044).

Every file is YAML inside; its extension says what it is and its first key ``format`` says it again:

==========  ====================  ==============================================
extension   ``format``            contents
==========  ====================  ==============================================
.simtool    simtool-project       project (self-contained: every model copied in)
.simmot     simtool-motor-1       traction motor model (REQ-VEH-046)
.simbat     simtool-battery-1     traction battery model (REQ-VEH-040)
.simsys     simtool-strategy-1    energy management state machine (REQ-VEH-052)
.simconv    simtool-converter-1   Model of a motor converter (REQ-HARM-040)
==========  ====================  ==============================================

The loaders check the identifier (the content), never only the extension: a renamed file or a file of another type
gives one clear error naming the type found and the type expected. Files with ``.yaml``/``.yml`` are still accepted
everywhere and are recognised by their content; files written from now on get the new extension.
"""
from __future__ import annotations

import re
from pathlib import Path

#: kind → (extension, identifier, what it is)
KINDS = {
    "project": (".simtool", "simtool-project", "simtool project"),
    "motor": (".simmot", "simtool-motor-1", "traction motor model"),
    "battery": (".simbat", "simtool-battery-1", "traction battery model"),
    "strategy": (".simsys", "simtool-strategy-1", "energy management state machine"),
    "converter": (".simconv", "simtool-converter-1", "converter model"),
}
LEGACY = (".yaml", ".yml")
PROJECT_FORMAT = KINDS["project"][1]


def ext(kind: str) -> str:
    return KINDS[kind][0]


def suffixes(kind: str) -> tuple[str, ...]:
    """Extensions accepted for a kind: its own and the YAML ones of earlier versions."""
    return (ext(kind), *LEGACY)


def accept(kind: str) -> str:
    """The ``accept`` text of a file dialog: «.simmot,.yaml,.yml»."""
    return ",".join(suffixes(kind))


def files_in(folder: Path, kind: str, recursive: bool = False) -> list[Path]:
    """Files of a kind in a folder, with the new extension or a YAML one (REQ-GEN-044, compatibility), sorted."""
    if not folder or not Path(folder).is_dir():
        return []
    walk = Path(folder).rglob if recursive else Path(folder).glob
    return sorted({f for s in suffixes(kind) for f in walk(f"*{s}") if f.is_file()})


def with_ext(name: str, kind: str) -> str:
    """A file name with the extension of its kind: «model.yaml» → «model.simmot»; a name with no extension gets it."""
    n = (name or "").strip() or {"project": "project"}.get(kind, kind)
    stem = re.sub(r"\.(ya?ml|simtool|simmot|simbat|simsys|simconv)$", "", n, flags=re.I)
    return stem + ext(kind)


def detect(d) -> str | None:
    """The kind of a decoded file from its content: its identifier, or for files of earlier versions without one the
    keys that only that kind has. ``None`` when it is none of them."""
    if not isinstance(d, dict):
        return None
    f = str(d.get("format") or "")
    for kind, (_, ident, _) in KINDS.items():
        base = ident.rsplit("-", 1)[0] if ident[-1].isdigit() else ident
        if f == ident or f.startswith(base + "-") or f == base:
            return kind
    if f:
        return None
    if "format_version" in d or ("vehicle" in d and "architecture" in d):
        return "project"
    if "motor" in d and isinstance(d.get("motor"), dict):
        return "motor"
    if "cell" in d and "kind" in d:
        return "battery"
    if "states" in d and "transitions" in d:
        return "strategy"
    return None


def expect(d, kind: str, filename: str = "") -> None:
    """``ValueError`` naming the type found and the type expected when ``d`` is not a file of ``kind``."""
    found = detect(d)
    if found == kind:
        return
    want = f"a {KINDS[kind][2]} ({ext(kind)}, format {KINDS[kind][1]})"
    where = f"«{filename}»" if filename else "The file"
    if found is None:
        f = d.get("format") if isinstance(d, dict) else None
        raise ValueError(f"{where} is not {want}" + (f": its format is «{f}»" if f else ": it is not a simtool file of that type"))
    raise ValueError(f"{where} is a {KINDS[found][2]} (format {KINDS[found][1]}), not {want}")


def refuse_other(d, kind: str, filename: str = "") -> None:
    """``ValueError`` only when ``d`` is recognised as a file of another kind (a battery model loaded as a motor…); a
    file that is none of them is left to the complete check of its own loader, which lists every problem."""
    found = detect(d)
    if found is not None and found != kind:
        expect(d, kind, filename)
