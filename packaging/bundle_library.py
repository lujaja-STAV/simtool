"""Copies the company model library into ``packaging/library/`` so that ``simtool.spec`` bundles it in the executable
(REQ-GEN-043, REQ-VEH-047).

Standing rule: every executable built on a company computer carries the built-in library: all the traction battery
models, all the motor thermal models and all the converter models of the workspace (every new family of models joins it here).

Usage (from the root of the repository)::

    python packaging/bundle_library.py [path/to/"03. Models"]

The folder of the models is, in this order: the argument, ``SIMTOOL_MODELS_DIR``, ``../../03. Models`` (the workspace).

* Every model is read with the application's own loader. If any model is unreadable the script stops with the list of
  problems and **nothing is bundled** (no model is left out silently).
* ``packaging/library/`` is git-ignored: the models are company data and never go into Git. The executable that results
  is for internal use and must not be published; the GitHub release workflow has no models, so its executable carries
  an empty built-in library. The script and ``simtool.spec`` refuse to bundle inside GitHub Actions.
* An old ``packaging/library/`` is moved aside (``packaging/_library_old_<time>``), never deleted.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
DEST = ROOT / "packaging" / "library"

#: family folder of the workspace → (where its model files are, folder in the executable, loader name)
FAMILIES = {
    "Traction Batteries": ("models", "battery_models", "battery"),         # models/**/*.simbat or *.yaml (cells and packs)
    "Traction Motors": (None, "thermal_models", "motor"),                  # <motor>/<motor>.simmot or .yaml, "_" folders skipped
    "Motor Converters": (None, "converter_models", "converter"),                       # **/*.simconv (sub-folders = suppliers)
}


def models_dir(argv: list[str]) -> Path:
    given = argv[0] if argv else os.environ.get("SIMTOOL_MODELS_DIR")
    return Path(given) if given else ROOT.parents[1] / "03. Models"


def sources(models: Path) -> list[tuple[str, Path, Path]]:
    """(loader, file, relative destination) of every model file of the workspace."""
    out = []
    bat = models / "Traction Batteries" / "models"
    from simtool.core.filetypes import ext, files_in, suffixes
    for f in files_in(bat, "battery", recursive=True):                   # REQ-GEN-044: either extension
        out.append(("battery", f, Path("battery_models") / f.relative_to(bat)))
    mot = models / "Traction Motors"
    for d in sorted(mot.iterdir()) if mot.is_dir() else []:
        f = next((d / f"{d.name}{s}" for s in suffixes("motor") if (d / f"{d.name}{s}").is_file()), d / f"{d.name}.simmot")
        if d.is_dir() and not d.name.startswith(("_", ".")):
            out.append(("motor", f, Path("thermal_models") / f.name))            # a missing file is reported by check()
    conv = models / "Motor Converters"
    for f in sorted(conv.rglob(f"*{ext('converter')}")) if conv.is_dir() else []:                                   # REQ-HARM-040
        if not any(p.startswith(("_", ".")) for p in f.relative_to(conv).parts):
            out.append(("converter", f, Path("converter_models") / f.relative_to(conv)))
    return out


def check(kind: str, f: Path) -> tuple[str | None, str | None]:
    """(problem, name): the problem is None when the application loads the file."""
    try:
        data = f.read_bytes()
        if kind == "battery":
            from simtool.battery import parse
            return None, parse(data, f.name)["name"]
        if kind == "converter":
            from simtool.harmonics import convfile
            return None, convfile.parse(data, f.name)["name"]
        from simtool.thermal import modelfile
        return None, modelfile.parse(data, f.name)["name"]
    except (OSError, ValueError) as exc:
        return str(exc), None


def main(argv: list[str]) -> int:
    if os.environ.get("GITHUB_ACTIONS"):
        print("Refusing to bundle the company library inside GitHub Actions (REQ-GEN-043).", file=sys.stderr)
        return 2
    models = models_dir(argv)
    if not models.is_dir():
        print(f"Model folder not found: {models}\nGive it as an argument or in SIMTOOL_MODELS_DIR.", file=sys.stderr)
        return 1
    found = sources(models)
    problems, seen = [], {}
    for kind, src, _ in found:
        err, name = check(kind, src)
        if err:
            problems.append(f"{src}: {err}")
        elif (kind, name) in seen:                      # the application finds a model by its name: it must be unique
            problems.append(f"{src}: the name «{name}» is already used by {seen[(kind, name)]}")
        else:
            seen[(kind, name)] = src
    if problems:
        print("The library was NOT bundled: these models cannot be loaded by the application:\n- " + "\n- ".join(problems),
              file=sys.stderr)
        return 1
    if not found:
        print(f"No model found in {models}: nothing to bundle.", file=sys.stderr)
        return 1
    if DEST.exists():
        shutil.move(str(DEST), str(DEST.parent / f"_library_old_{time.strftime('%Y%m%d_%H%M%S')}"))
    lines = []
    for _, src, rel in found:
        target = DEST / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, target)
        lines.append(f"{hashlib.sha256(target.read_bytes()).hexdigest()[:12]}  {rel.as_posix()}")
    (DEST / "MANIFEST.txt").write_text("Built-in library bundled in the executable (company data: do not publish)\n"
                                      f"Source: {models}\n\n" + "\n".join(lines) + "\n", encoding="utf-8")
    counts = {}
    for kind, _, _ in found:
        counts[kind] = counts.get(kind, 0) + 1
    print(f"Built-in library ready in {DEST}: " + ", ".join(f"{n} {k} model{'s' if n != 1 else ''}" for k, n in counts.items()))
    print("The executable built with it contains company data: for internal use, do NOT publish it.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
