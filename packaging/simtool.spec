# -*- mode: python ; coding: utf-8 -*-
# PyInstaller: builds dist/simtool/ (folder with simtool.exe, simtool-mcp.exe and their libraries).
# Usage: pyinstaller packaging/simtool.spec   (from the root of the repository)
import os
import sys

from PyInstaller.utils.hooks import collect_all

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
from simtool import __version__  # noqa: E402

datas = [
    (os.path.join(ROOT, "src", "simtool", "app", "static"), os.path.join("simtool", "app", "static")),
    (os.path.join(ROOT, "src", "simtool", "examples"), os.path.join("simtool", "examples")),
    (os.path.join(ROOT, "src", "simtool", "core", "fonts"), os.path.join("simtool", "core", "fonts")),
    (os.path.join(ROOT, "src", "simtool", "vehicle", "cable_types.yaml"), os.path.join("simtool", "vehicle")),
    (os.path.join(ROOT, "src", "simtool", "schematics", "network_example.yaml"), os.path.join("simtool", "schematics")),
    (os.path.join(ROOT, "src", "simtool", "strategy", "example.yaml"), os.path.join("simtool", "strategy")),
    (os.path.join(ROOT, "src", "simtool", "i18n", "es.json"), os.path.join("simtool", "i18n")),   # REQ-GEN-089
    (os.path.join(ROOT, "src", "simtool", "i18n", "va.json"), os.path.join("simtool", "i18n")),
]
# Built-in model library (REQ-GEN-043, REQ-VEH-047): copied from the company workspace by packaging/bundle_library.py into
# packaging/library/ (git-ignored: company data). Bundled when present; the published executable (GitHub Actions) has none.
LIBRARY = os.path.join(ROOT, "packaging", "library")
if os.path.isdir(LIBRARY):
    if os.environ.get("GITHUB_ACTIONS"):
        raise SystemExit("packaging/library/ (company models) must never be bundled in a build made on GitHub")
    datas.append((LIBRARY, "library"))
    print("simtool.spec: bundling the built-in library from", LIBRARY, "(company data: do not publish this build)")
else:
    print("simtool.spec: NO built-in library bundled (run packaging/bundle_library.py on a company computer first)")
binaries, hidden = [], []
try:  # own window if pywebview is installed
    d, b, h = collect_all("webview")
    datas += d; binaries += b; hidden += h
except Exception:
    pass

icon = os.path.join(ROOT, "packaging", "simtool.ico")   # generic train, drawn by packaging/make_icon.py


def version_info(description: str, name: str):
    """Version resource of the .exe (product, version, description): Windows shows it in the file properties and
    antivirus programs trust executables without it less (REQ-GEN-029)."""
    try:
        from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable,
                                                         VarFileInfo, VarStruct, VSVersionInfo)
    except ImportError:
        return None
    nums = tuple((int(x) if x.isdigit() else 0) for x in (__version__.split(".") + ["0"] * 4)[:4])
    return VSVersionInfo(
        ffi=FixedFileInfo(filevers=nums, prodvers=nums),
        kids=[StringFileInfo([StringTable("040904B0", [
            StringStruct("ProductName", "simtool"),
            StringStruct("FileDescription", description),
            StringStruct("FileVersion", __version__),
            StringStruct("ProductVersion", __version__),
            StringStruct("InternalName", name),
            StringStruct("OriginalFilename", name + ".exe"),
            StringStruct("LegalCopyright", "simtool"),
        ])]), VarFileInfo([VarStruct("Translation", [0x0409, 1200])])],
    )


a = Analysis(
    [os.path.join(ROOT, "packaging", "launch.py")],
    pathex=[os.path.join(ROOT, "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hidden + ["matplotlib.backends.backend_agg", "matplotlib.backends.backend_svg"],
    excludes=["tkinter", "PyQt5", "PyQt6", "PySide2", "IPython", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)


def loading_screen():
    """Loading screen shown by the bootloader as soon as simtool.exe opens (REQ-GEN-071). The build goes on without it
    where it cannot be made (no Pillow, no Tcl/Tk): the application then simply opens without it."""
    if os.environ.get("SIMTOOL_NO_SPLASH") == "1":
        print("simtool.spec: NO loading screen (SIMTOOL_NO_SPLASH=1)")
        return None
    try:
        sys.path.insert(0, os.path.join(ROOT, "packaging"))
        import make_splash
        png = make_splash.make_splash(version=__version__)
        make_splash.install_progress_bar()          # drawn, animated progress bar (REQ-GEN-071)
        return Splash(
            str(png), binaries=a.binaries, datas=a.datas,
            text_pos=make_splash.TEXT_POS, text_size=make_splash.TEXT_SIZE,
            text_color=make_splash.TEXT_COLOR, text_default=make_splash.TEXT_DEFAULT,
            center="active" if sys.platform == "win32" else "default",   # on the screen where the mouse is
        )
    except (Exception, SystemExit) as exc:  # noqa: BLE001
        print("simtool.spec: NO loading screen:", exc)
        return None


splash = loading_screen()
exe = EXE(
    pyz, a.scripts, *([splash] if splash else []), [],
    exclude_binaries=True,
    name="simtool",
    console=False,
    icon=icon if os.path.isfile(icon) else None,
    version=version_info("simtool - electrical modelling of railway vehicles", "simtool"),
)

# Claude bridge (REQ-AST-002): a console executable, because the Claude applications talk to it through its
# standard input and output. It shares the folder (and the libraries) of simtool.exe.
mdatas, mbinaries, mhidden = [], [], []
try:
    d, b, h = collect_all("mcp")
    mdatas += d; mbinaries += b; mhidden += h
except Exception:
    pass
m = Analysis(
    [os.path.join(ROOT, "packaging", "mcp_launch.py")],
    pathex=[os.path.join(ROOT, "src")],
    binaries=mbinaries,
    datas=mdatas,
    hiddenimports=mhidden,
    excludes=["tkinter", "PyQt5", "PyQt6", "PySide2", "IPython", "pytest", "matplotlib", "scipy", "webview"],
    noarchive=False,
)
mexe = EXE(
    PYZ(m.pure), m.scripts, [],
    exclude_binaries=True,
    name="simtool-mcp",
    console=True,
    icon=icon if os.path.isfile(icon) else None,
    version=version_info("simtool - Claude bridge", "simtool-mcp"),
)
coll = COLLECT(exe, a.binaries, a.datas, *([splash.binaries] if splash else []), mexe, m.binaries, m.datas, name="simtool")
