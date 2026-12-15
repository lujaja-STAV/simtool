"""Visual theme and user settings (REQ-GEN-011, REQ-GEN-012, REQ-GEN-035).

The theme is built in layers, each one over the previous:

1. the default colours of the company palette (``DEFAULT_COLORS``, ``DEFAULT_SERIES``);
2. an optional brand folder installed with the package (``simtool/branding/``: ``theme.json`` and ``logo.png`` /
   ``logo.svg``); the repository does not ship one: logos are never in Git;
3. the settings of the user (Settings page), kept in the user folder so they survive updates:

       Windows   %APPDATA%/simtool/branding/theme.json + logo.png (+ logo.svg)
       others    ~/.config/simtool/branding/...

   or, when the user has none, a ``branding`` folder next to the executable (or ``SIMTOOL_BRANDING``).

A layer without a logo keeps the logo of the layer below. ``SIMTOOL_USER_DIR`` moves the user folder and
``SIMTOOL_COMPANY_BRANDING`` the company folder (tests).
"""
from __future__ import annotations

import base64
import json
import os
import re
import sys
from pathlib import Path

#: Colours of the company palette (REQ-GEN-012). Pass/fail colours stay fixed for readability.
DEFAULT_COLORS = {"primary": "#0B3F75", "accent": "#A8AD00", "background": "#F4F5F7", "surface": "#FFFFFF",
                  "ink": "#161B22", "header_bg": "#0B3F75", "header_fg": "#FFFFFF"}
#: Colours of the plot series, in order (REQ-GEN-019): the company palette, ordered so that neighbours are easy to
#: tell apart; all readable on white (the light warm grey of the palette is left out for that reason).
DEFAULT_SERIES = ["#0B3F75", "#00B5E2", "#A8AD00", "#7C2855", "#005E5D", "#00599C", "#7D9AAA", "#000000"]
LOGO_SIZES = ("small", "medium", "large")
DEFAULT_THEME = {"product_name": "simtool", "company": "", "tagline": "Electrical modelling of railway vehicles",
                 "colors": DEFAULT_COLORS, "series": DEFAULT_SERIES, "logo_size": "medium", "logo": None}
EDITABLE = ("primary", "accent", "background")
HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")


def user_dir() -> Path:
    env = os.environ.get("SIMTOOL_USER_DIR")
    if env:
        return Path(env)
    if os.name == "nt" and os.environ.get("APPDATA"):
        return Path(os.environ["APPDATA"]) / "simtool"
    return Path.home() / ".config" / "simtool"


def settings_dir() -> Path:
    return user_dir() / "branding"


def candidate_dirs() -> list[Path]:
    dirs = [settings_dir()]
    env = os.environ.get("SIMTOOL_BRANDING")
    if env:
        dirs.insert(0, Path(env))
    base = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path.cwd()
    dirs.append(base / "branding")
    return dirs


def _blank():
    return json.loads(json.dumps(DEFAULT_THEME))


def company_dir() -> Path:
    """Optional brand folder installed with the package (none in the repository)."""
    env = os.environ.get("SIMTOOL_COMPANY_BRANDING")
    return Path(env) if env else Path(__file__).resolve().parents[1] / "branding"


def _read(f: Path) -> dict | None:
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else None
    except (OSError, ValueError):
        return None


def load_theme() -> tuple[dict, Path | None]:
    """Returns (theme, logo path or None). ``theme['logo_png']`` is the raster logo used in plots and reports."""
    theme = _blank()
    logo = png = source = None
    company = company_dir()
    layers = [(company, _read(company / "theme.json") or {})] if company.is_dir() else []
    for d in candidate_dirs():
        u = _read(d / "theme.json")
        if u is not None:
            layers.append((d, u))
            source = str(d)
            break
    for d, u in layers:
        colors = {**theme["colors"], **(u.get("colors") or {})}
        theme.update({k: v for k, v in u.items() if k != "colors"})
        theme["colors"] = colors
        if d == company and not u.get("logo"):                     # the company logo is found by its name
            lg = next((d / n for n in ("logo.svg", "logo.png") if (d / n).is_file()), None)
        else:
            lg = d / u["logo"] if u.get("logo") else None
        if lg is not None and lg.is_file():
            logo = lg
            p = d / "logo.png"
            png = p if p.is_file() else (lg if lg.suffix.lower() == ".png" else None)
    theme["logo"] = logo.name if logo else None
    theme["source"] = source
    theme["logo_png"] = str(png) if png else None
    return theme, logo


def _write(theme_user: dict):
    d = settings_dir()
    d.mkdir(parents=True, exist_ok=True)
    (d / "theme.json").write_text(json.dumps(theme_user, indent=2, ensure_ascii=False), encoding="utf-8")


def _current_user() -> dict:
    f = settings_dir() / "theme.json"
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    except (OSError, ValueError):
        return {}


def save_theme(company: str | None = None, colors: dict | None = None, series: list | None = None,
               logo_size: str | None = None) -> dict:
    u = _current_user()
    if series is not None:
        if not isinstance(series, list) or not 2 <= len(series) <= 12:
            raise ValueError("The series palette needs between 2 and 12 colours")
        for v in series:
            if not HEX.match(str(v)):
                raise ValueError(f"Series colour «{v}» is not a #RRGGBB colour")
        u["series"] = [str(v).upper() for v in series]
    if logo_size is not None:
        if logo_size not in LOGO_SIZES:
            raise ValueError(f"Logo size must be one of {', '.join(LOGO_SIZES)}")
        u["logo_size"] = logo_size
    if company is not None:
        u["company"] = str(company).strip()[:120]
    if colors is not None:
        c = dict(u.get("colors") or {})
        for k in EDITABLE:
            v = colors.get(k)
            if v is None:
                continue
            if not HEX.match(str(v)):
                raise ValueError(f"Colour {k}: «{v}» is not a #RRGGBB colour")
            c[k] = str(v).upper()
        c["header_bg"] = c.get("primary", DEFAULT_COLORS["primary"])
        u["colors"] = c
    _write(u)
    return load_theme()[0]


def _decode(data: str) -> bytes:
    try:
        return base64.b64decode(data.split(",", 1)[-1])
    except (ValueError, TypeError):
        raise ValueError("Invalid image") from None


def trim_png(png: bytes, pad: float = 0.03) -> bytes:
    """Removes the empty margins (transparent or white) around a logo (REQ-GEN-018), keeping a small padding."""
    import io

    import numpy as np
    from matplotlib import image as mpimg
    img = mpimg.imread(io.BytesIO(png), format="png")
    if img.ndim == 2:
        img = np.stack([img] * 3, axis=-1)
    if img.dtype != np.float32 and img.dtype != np.float64:
        img = img.astype(float) / 255.0
    rgb = img[..., :3]
    alpha = img[..., 3] if img.shape[-1] == 4 else np.ones(img.shape[:2])
    ink = (alpha > 0.06) & ~(rgb.min(axis=-1) > 0.96)
    rows, cols = np.where(ink.any(axis=1))[0], np.where(ink.any(axis=0))[0]
    if not len(rows) or not len(cols):
        return png
    h, w = img.shape[:2]
    p = int(round(pad * max(rows[-1] - rows[0], cols[-1] - cols[0])))
    r0, r1 = max(rows[0] - p, 0), min(rows[-1] + p + 1, h)
    c0, c1 = max(cols[0] - p, 0), min(cols[-1] + p + 1, w)
    if (r0, r1, c0, c1) == (0, h, 0, w):
        return png
    out = io.BytesIO()
    crop = np.ascontiguousarray(img[r0:r1, c0:c1])
    if crop.shape[-1] == 3:
        crop = np.concatenate([crop, alpha[r0:r1, c0:c1, None]], axis=-1)
    mpimg.imsave(out, np.clip(crop, 0, 1), format="png")
    return out.getvalue()


def save_logo(png_b64: str, svg_text: str | None = None) -> dict:
    """The logo as PNG, with its empty margins trimmed (used everywhere: app, plots, reports); an uploaded SVG is
    kept as the original."""
    png = _decode(png_b64)
    if not png.startswith(b"\x89PNG"):
        raise ValueError("The logo must be sent as PNG (SVG logos are converted by the application)")
    if len(png) > 5_000_000:
        raise ValueError("The logo is too large (maximum 5 MB)")
    try:
        png = trim_png(png)
    except Exception:  # noqa: BLE001 - an image that cannot be trimmed is kept as it is
        pass
    d = settings_dir()
    d.mkdir(parents=True, exist_ok=True)
    (d / "logo.png").write_bytes(png)
    u = _current_user()
    if svg_text:
        if "<script" in svg_text.lower():
            raise ValueError("The SVG logo cannot contain scripts")
        (d / "logo.svg").write_text(svg_text, encoding="utf-8")
    else:
        (d / "logo.svg").unlink(missing_ok=True)
    u["logo"], u["logo_trimmed"] = "logo.png", True
    _write(u)
    return load_theme()[0]


def upgrade_logo() -> None:
    """Logos uploaded with 0.4.0 were stored untrimmed and shown as SVG: trim them once and use the PNG."""
    d = settings_dir()
    f = d / "theme.json"
    if not f.is_file() or not (d / "logo.png").is_file():
        return
    try:
        u = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if u.get("logo_trimmed"):
        return
    try:
        (d / "logo.png").write_bytes(trim_png((d / "logo.png").read_bytes()))
    except Exception:  # noqa: BLE001 - keep the logo as it is
        pass
    u["logo"], u["logo_trimmed"] = "logo.png", True
    _write(u)


def reset_theme(logo: bool = True, colors: bool = True) -> dict:
    u = _current_user()
    if colors:
        u.pop("colors", None)
        u.pop("series", None)
    if logo:
        u.pop("logo", None)
        for n in ("logo.png", "logo.svg"):
            (settings_dir() / n).unlink(missing_ok=True)
    _write(u)
    return load_theme()[0]


def export_theme() -> dict:
    t, _ = load_theme()
    return {"simtool_theme": 1, "company": t.get("company", ""), "colors": {k: t["colors"][k] for k in EDITABLE},
            "series": list(t.get("series") or DEFAULT_SERIES), "logo_size": t.get("logo_size", "medium")}


# ------------------------------------------------------------------ recent projects (start screen)
def recent_dir() -> Path:
    return user_dir() / "recent"


def _recent_index() -> list:
    try:
        return json.loads((recent_dir() / "index.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def remember(name: str, text: str, summary: str = "", keep: int = 8, path: str | None = None) -> list:
    """Keeps a local copy of the last projects opened or saved, to reopen them from the start screen. ``path`` is the
    project's own file (REQ-GEN-036): reopening uses that file when it still exists, the copy otherwise."""
    import hashlib
    import time
    d = recent_dir()
    d.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", name or "project.yaml")[:80] or "project.yaml"
    if path:
        stem, dot, ext = safe.rpartition(".")
        tag = hashlib.sha1(str(path).lower().encode()).hexdigest()[:8]
        safe = f"{stem}.{tag}.{ext}" if dot else f"{safe}.{tag}"
    idx = [r for r in _recent_index() if r.get("file") != safe and not (path and r.get("path") == path)]
    (d / safe).write_text(text, encoding="utf-8")
    idx.insert(0, {"file": safe, "name": name, "summary": summary, "time": time.time(), "path": path or None})
    for old in idx[keep:]:
        if old["file"] not in {r["file"] for r in idx[:keep]}:
            (d / old["file"]).unlink(missing_ok=True)
    idx = idx[:keep]
    (d / "index.json").write_text(json.dumps(idx, indent=1), encoding="utf-8")
    return idx


def recent_thumbs(thumbs: dict) -> None:
    """Stores the vehicle thumbnails of recent entries (file → thumbnail) in the index."""
    idx = _recent_index()
    for r in idx:
        if r.get("file") in thumbs:
            r["thumb"] = thumbs[r["file"]]
    (recent_dir() / "index.json").write_text(json.dumps(idx, indent=1), encoding="utf-8")


def _write_index(idx: list) -> None:
    (recent_dir() / "index.json").write_text(json.dumps(idx, indent=1), encoding="utf-8")


_REMOVED = "removed.json"


def forget(file: str) -> dict:
    """Removes a project from the recent list (REQ-GEN-076); its own file is never touched. Its copy kept by simtool
    stays until the next removal, so that «Undo» can bring it back."""
    d = recent_dir()
    idx = _recent_index()
    pos = next((i for i, r in enumerate(idx) if r.get("file") == Path(file).name), None)
    if pos is None:
        raise ValueError("That project is no longer in the recent list")
    entry = idx.pop(pos)
    try:                                                    # the copy of the previous removal goes for good
        old = json.loads((d / _REMOVED).read_text(encoding="utf-8"))
        if old.get("entry", {}).get("file") not in {r.get("file") for r in idx} | {entry["file"]}:
            (d / old["entry"]["file"]).unlink(missing_ok=True)
    except (OSError, ValueError, KeyError, TypeError):
        pass
    (d / _REMOVED).write_text(json.dumps({"entry": entry, "pos": pos}), encoding="utf-8")
    _write_index(idx)
    return entry


def restore_removed() -> list:
    """Undoes the last removal from the recent list."""
    d = recent_dir()
    try:
        rem = json.loads((d / _REMOVED).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ValueError("There is nothing to undo") from None
    entry, pos = rem["entry"], int(rem.get("pos", 0))
    idx = [r for r in _recent_index() if r.get("file") != entry.get("file")]
    if (d / entry["file"]).is_file():
        idx.insert(min(pos, len(idx)), entry)
        _write_index(idx)
    (d / _REMOVED).unlink(missing_ok=True)
    return idx


def recent() -> list:
    return [r for r in _recent_index() if (recent_dir() / r.get("file", "")).is_file()]


def recent_entry(file: str) -> dict:
    return next((r for r in _recent_index() if r.get("file") == Path(file).name), {})


def recent_text(file: str) -> str:
    p = recent_dir() / Path(file).name
    if not p.is_file():
        raise ValueError("That recent project is no longer available")
    return p.read_text(encoding="utf-8")


# ------------------------------------------------------------------ welcome screen images (REQ-GEN-041)
WELCOME_TYPES = {b"\x89PNG": ".png", b"\xff\xd8\xff": ".jpg", b"RIFF": ".webp"}


def _welcome_dir(base: Path) -> Path:
    return base / "welcome"


def welcome_images() -> list[Path]:
    """Images of the welcome screen, in order: the user's (Settings) or else the company brand folder's."""
    for base in [settings_dir()] + [d for d in candidate_dirs() if d != settings_dir()] + [company_dir()]:
        d = _welcome_dir(base)
        if d.is_dir():
            order = _read(d / "order.json") or {}
            files = [f for f in d.iterdir() if f.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp") and f.is_file()]
            rank = {n: i for i, n in enumerate(order.get("order") or [])}
            files.sort(key=lambda f: (rank.get(f.name, 10_000), f.name))
            if files:
                return files
    return []


def add_welcome_image(data_b64: str, name: str = "") -> list[str]:
    raw = _decode(data_b64)
    ext = next((e for magic, e in WELCOME_TYPES.items() if raw.startswith(magic)), None)
    if ext is None or (ext == ".webp" and raw[8:12] != b"WEBP"):
        raise ValueError("The image must be PNG, JPEG or WebP")
    if len(raw) > 8_000_000:
        raise ValueError("The image is too large (maximum 8 MB)")
    d = _welcome_dir(settings_dir())
    d.mkdir(parents=True, exist_ok=True)
    stem = "".join(ch for ch in Path(name or "image").stem if ch.isalnum() or ch in "-_")[:40] or "image"
    f, k = d / f"{stem}{ext}", 2
    while f.exists():
        f, k = d / f"{stem}_{k}{ext}", k + 1
    f.write_bytes(raw)
    order = (_read(d / "order.json") or {}).get("order") or []
    _set_order(order + [f.name])
    return [x.name for x in welcome_images()]


def _set_order(names: list[str]) -> None:
    d = _welcome_dir(settings_dir())
    d.mkdir(parents=True, exist_ok=True)
    (d / "order.json").write_text(json.dumps({"order": names}, indent=1), encoding="utf-8")


def remove_welcome_image(name: str) -> list[str]:
    d = _welcome_dir(settings_dir())
    f = d / Path(name).name
    if f.is_file():
        f.unlink()
    return [x.name for x in welcome_images()]


def order_welcome_images(names: list[str]) -> list[str]:
    have = {f.name for f in welcome_images()}
    _set_order([n for n in names if n in have])
    return [x.name for x in welcome_images()]


def welcome_image(name: str) -> Path | None:
    return next((f for f in welcome_images() if f.name == Path(name).name), None)


# ------------------------------------------------------------------ user name for the history of the projects (REQ-GEN-063)
def user_name() -> str:
    """The name the user gave in Settings (empty = not given)."""
    return str((_read(settings_dir() / "user.json") or {}).get("name") or "").strip()


def save_user_name(name: str) -> str:
    d = settings_dir()
    d.mkdir(parents=True, exist_ok=True)
    name = str(name or "").strip()[:80]
    (d / "user.json").write_text(json.dumps({"name": name}, ensure_ascii=False), encoding="utf-8")
    return name


# ------------------------------------------------------------------ company font (REQ-GEN-084)
FONT_EXT = (".ttf", ".otf")
FONT_MAX_FILES, FONT_MAX_BYTES = 10, 10_000_000


def _font_dir(base: Path) -> Path:
    return base / "fonts"


def font_files() -> list[Path]:
    """Files of the company font: the user's (Settings) or else those of a brand folder next to the executable or
    installed with the package. Never in the repository."""
    for base in [settings_dir()] + [d for d in candidate_dirs() if d != settings_dir()] + [company_dir()]:
        d = _font_dir(base)
        if d.is_dir():
            files = sorted(f for f in d.iterdir() if f.suffix.lower() in FONT_EXT and f.is_file())
            if files:
                return files
    return []


def font_family_of(path: Path | str) -> str:
    """Family name of a font file; ValueError when the file is not a font matplotlib can use."""
    from matplotlib.ft2font import FT2Font
    try:
        name = FT2Font(str(path)).family_name
    except Exception as exc:  # noqa: BLE001 - any reading error means «not a font»
        raise ValueError(f"«{Path(path).name}» is not a TrueType or OpenType font file") from exc
    if not name:
        raise ValueError(f"«{Path(path).name}» has no family name")
    return name


def font_family() -> str | None:
    """Family of the company font, or None (the bundled font is used)."""
    for f in font_files():
        try:
            return font_family_of(f)
        except ValueError:
            continue
    return None


def add_font(data: str, name: str) -> dict:
    """Stores one uploaded font file in the user folder after checking that it is a font."""
    import tempfile
    raw = _decode(data)
    nm = Path(str(name or "")).name
    if Path(nm).suffix.lower() not in FONT_EXT:
        raise ValueError("The font must be a .ttf or .otf file")
    if len(raw) > FONT_MAX_BYTES:
        raise ValueError("The font file is too large (maximum 10 MB)")
    nm = re.sub(r"[^A-Za-z0-9._ -]", "_", nm)
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / nm
        f.write_bytes(raw)
        fam = font_family_of(f)
    d = _font_dir(settings_dir())
    d.mkdir(parents=True, exist_ok=True)
    old = [p for p in d.iterdir() if p.suffix.lower() in FONT_EXT]
    have = {font_family_of(p) for p in old if p.name != nm and _is_font(p)}
    if have and fam not in have:                 # a new family replaces the old one
        for p in old:
            p.unlink(missing_ok=True)
    elif len([p for p in old if p.name != nm]) >= FONT_MAX_FILES:
        raise ValueError(f"At most {FONT_MAX_FILES} font files")
    (d / nm).write_bytes(raw)
    return {"family": fam, "files": [p.name for p in font_files()]}


def _is_font(p: Path) -> bool:
    try:
        font_family_of(p)
        return True
    except ValueError:
        return False


def remove_fonts() -> None:
    d = _font_dir(settings_dir())
    if d.is_dir():
        for p in d.iterdir():
            if p.suffix.lower() in FONT_EXT:
                p.unlink(missing_ok=True)
