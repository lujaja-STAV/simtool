"""Windows installer (REQ-GEN-077): the Inno Setup script, the local build and the release workflow agree."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ISS = (ROOT / "packaging" / "simtool.iss").read_text(encoding="utf-8")


def _setup(key):
    m = re.search(rf"^{key}=(.*)$", ISS, re.M)
    assert m, f"{key} missing in packaging/simtool.iss"
    return m.group(1).strip()


def test_installs_for_the_current_user_without_administrator_rights():
    assert _setup("PrivilegesRequired") == "lowest"
    assert _setup("DefaultDirName") == r"{autopf}\simtool"          # %LOCALAPPDATA%\Programs\simtool
    assert _setup("DisableDirPage") == "yes"


def test_same_app_id_so_updates_install_in_place():
    assert _setup("AppId") == "{{075B0BE6-3B6C-4879-AFAF-D10EB5BC6702}"
    assert r'Type: filesandordirs; Name: "{app}\_internal"' in ISS      # old libraries removed on update


def test_shortcuts_uninstaller_and_launch():
    assert r'Name: "{autoprograms}\simtool"; Filename: "{app}\simtool.exe"' in ISS
    assert re.search(r'Name: "\{autodesktop\}\\simtool".*Tasks: desktopicon', ISS)
    assert _setup("UninstallDisplayIcon") == r"{app}\simtool.exe"
    assert 'Description: "Launch simtool"' in ISS
    assert "{userappdata}" not in ISS and "[UninstallDelete]" not in ISS   # the user folder is never removed


def test_packs_the_folder_built_by_the_spec():
    spec = (ROOT / "packaging" / "simtool.spec").read_text(encoding="utf-8")
    assert 'name="simtool"' in spec and '#define SourceDir "..\\dist\\simtool"' in ISS
    assert _setup("SetupIconFile") == "simtool.ico"                    # drawn by make_icon.py next to the script
    assert _setup("OutputBaseFilename") == "simtool-{#AppVersion}-setup"


def test_local_build_and_release_make_it():
    bat = (ROOT / "packaging" / "build_windows.bat").read_text(encoding="utf-8")
    assert "packaging\\simtool.iss" in bat and "/DAppVersion=%VER%" in bat
    wf = (ROOT / ".github" / "workflows" / "release-windows.yml").read_text(encoding="utf-8")
    assert "packaging/simtool.iss" in wf and "/VERYSILENT" in wf and "unins000.exe" in wf
    assert '"${{ env.SETUP }}" "${{ env.SETUP }}.sha256"' in wf


def test_local_build_runs_the_tests_only_when_asked():
    """REQ-GEN-071: GitHub runs the tests on every push; the local build runs them only with --tests."""
    bat = (ROOT / "packaging" / "build_windows.bat").read_text(encoding="utf-8")
    assert 'if /i "%~1"=="--tests" set "SIMTOOL_BUILD_TESTS=1"' in bat
    assert 'if "%SIMTOOL_BUILD_TESTS%"=="1" (' in bat
