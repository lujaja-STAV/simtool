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
sys.path.insert(0, str(ROOT / "src"))
from simtool.app.appicon import save_icon, train_image  # noqa: E402,F401  (the drawing lives in the package: REQ-GEN-074)


def make_icon(out: Path = OUT) -> Path:
    return save_icon(out)


def main() -> int:
    print(f"Executable icon: {make_icon()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
