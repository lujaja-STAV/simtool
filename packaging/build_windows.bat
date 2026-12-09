@echo off
REM Builds the executable in dist\simtool\simtool.exe. It can be double-clicked or run from any folder: the window
REM stays open at the end and the whole output is kept in build.log at the root of the repository (REQ-GEN-071).
REM Set SIMTOOL_NO_SPLASH=1 to build without the loading screen, SIMTOOL_NO_LIBRARY=1 without the built-in library.
setlocal
cd /d "%~dp0.."
if /i "%~1"=="--inner" goto :build

set "LOG=%CD%\build.log"
powershell -NoProfile -ExecutionPolicy Bypass -Command "cmd /c 'packaging\build_windows.bat --inner 2>&1' | Tee-Object -FilePath $env:LOG; exit $LASTEXITCODE"
set "RC=%ERRORLEVEL%"
echo.
if "%RC%"=="0" goto :ok
echo ============================================================
echo  BUILD FAILED. The error is above; the whole output is in:
echo  %LOG%
echo ============================================================
pause
exit /b %RC%
:ok
echo Executable ready: %CD%\dist\simtool\simtool.exe   - log in %LOG%
echo Open simtool.exe from dist\simtool, never from build\ (PyInstaller's working folder, removed now).
echo simtool-mcp.exe next to it is the Claude bridge: nothing to install or open. The Claude applications start it
echo themselves once you press "Connect to Claude" in simtool (start screen). Keep it in the same folder.
start "" explorer /select,"%CD%\dist\simtool\simtool.exe"
echo For the corporate theme, copy the "branding" folder next to simtool.exe
pause
exit /b 0

:build
set "COMMIT=unknown"
for /f %%c in ('git rev-parse --short HEAD 2^>nul') do set "COMMIT=%%c"
echo Building simtool from commit %COMMIT% on %DATE% %TIME%   (run "git pull" first to build the latest)
echo [1/5] Python and dependencies
python --version || exit /b 1
python -m pip install --upgrade pip
python -m pip install . pyinstaller pywebview pytest pillow || exit /b 1
echo [2/5] Tests
python -m pytest -q || exit /b 1
echo [3/5] Built-in library
REM Built-in library (REQ-GEN-043): every build on a company computer carries all the models of 03. Models.
REM It is company data: the resulting executable is for internal use, never publish it (the GitHub workflow has none).
if "%SIMTOOL_NO_LIBRARY%"=="1" (
  echo WARNING: building WITHOUT the built-in library because SIMTOOL_NO_LIBRARY=1
) else (
  python packaging\bundle_library.py || exit /b 1
)
echo [4/5] Icon
python packaging\make_icon.py
echo [5/5] Executable
pyinstaller --noconfirm --clean packaging\simtool.spec || exit /b 1
REM build\ is PyInstaller's working folder: its simtool.exe cannot run (no libraries next to it), so it is removed
if exist build rmdir /s /q build
exit /b 0
