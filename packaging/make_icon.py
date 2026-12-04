"""Builds ``packaging/simtool.ico``, the icon of ``simtool.exe`` (REQ-GEN-035), before PyInstaller runs.

The icon is a generic train drawn here (no company logo: logos are never in the repository; each user uploads the
company logo in Settings). It is drawn at 1024 px and saved with the sizes Windows uses (16 to 256 px).

    python packaging/make_icon.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "packaging" / "simtool.ico"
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


def make_icon(out: Path = OUT) -> Path:
    train_image().resize((256, 256), resample=1).save(out, format="ICO", sizes=SIZES)
    return out


def main() -> int:
    print(f"Executable icon: {make_icon()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
