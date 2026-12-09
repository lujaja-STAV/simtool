"""The icon of simtool: a generic train (REQ-GEN-035), never a company logo.

``packaging/make_icon.py`` saves it as the icon of simtool.exe; the application window uses it too (REQ-GEN-073), also
when started with ``python -m simtool``, where the program is python.exe and Windows would show the Python icon.
"""
from __future__ import annotations

from pathlib import Path

SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
PRIMARY = (11, 63, 117, 255)      # #0B3F75, primary colour of the default palette
ACCENT = (168, 173, 0, 255)       # #A8AD00


def train_image(size: int = 1024):
    """A front view of a generic tram on its rails."""
    from PIL import Image, ImageDraw
    k = size / 256
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    s = lambda *v: [x * k for x in v]  # noqa: E731
    d.line(s(128, 6, 128, 26), fill=PRIMARY, width=int(8 * k))                    # pantograph
    d.line(s(96, 14, 160, 14), fill=PRIMARY, width=int(8 * k))
    d.rounded_rectangle(s(44, 26, 212, 214), radius=40 * k, fill=PRIMARY)          # body
    d.rounded_rectangle(s(64, 48, 192, 120), radius=16 * k, fill=(255, 255, 255, 255))   # windscreen
    d.rectangle(s(44, 140, 212, 150), fill=ACCENT)                                 # stripe
    for x in (82, 174):                                                            # headlights
        d.ellipse(s(x - 12, 166, x + 12, 190), fill=(255, 255, 255, 255))
    d.polygon(s(76, 214, 100, 214, 88, 236, 64, 236), fill=PRIMARY)                # running gear
    d.polygon(s(156, 214, 180, 214, 192, 236, 168, 236), fill=PRIMARY)
    d.rounded_rectangle(s(24, 238, 232, 250), radius=6 * k, fill=PRIMARY)          # rails
    return im


def save_icon(out: Path) -> Path:
    """Writes the icon as a Windows .ico with the sizes Windows uses (16 to 256 px)."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    train_image().resize((256, 256), resample=1).save(tmp, format="ICO", sizes=SIZES)
    tmp.replace(out)
    return out


def window_icon() -> str | None:
    """Path of the icon for the application window: drawn once into the user folder; None if it cannot be made."""
    try:
        from .branding import user_dir
        path = user_dir() / "simtool.ico"
        if not path.is_file() or path.stat().st_size == 0:
            save_icon(path)
        return str(path)
    except Exception:  # noqa: BLE001 — the window opens with the default icon rather than not at all
        return None
