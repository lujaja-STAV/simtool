@echo off
REM Builds the executable in dist\simtool\simtool.exe and, with Inno Setup 6, the installer
REM dist\simtool-<version>-setup.exe (REQ-GEN-077). It can be double-clicked or run from any folder: the window
REM stays open at the end and the whole output is kept in build.log at the root of the repository (REQ-GEN-071).
REM Set SIMTOOL_NO_SPLASH=1 to build without the loading screen, SIMTOOL_NO_LIBRARY=1 without the built-in library.
REM The tests are not run by default (GitHub runs them on every push); "build_windows.bat --tests" runs them first.
setlocal
cd /d "%~dp0.."
if /i "%~1"=="--inner" goto :build
set "SIMTOOL_BUILD_TESTS=0"
if /i "%~1"=="--tests" set "SIMTOOL_BUILD_TESTS=1"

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
for %%f in ("%CD%\dist\simtool-*-setup.exe") do echo Installer ready:  %%~ff   (installs for this user, no administrator rights)
echo Open simtool.exe from dist\simtool, never from build\ (PyInstaller's working folder, removed now).
echo simtool-mcp.exe next to it is the Claude bridge: nothing to install or open. The Claude applications start it
echo themselves once you press "Connect to Claude" in simtool (start screen). Keep it in the same folder.
start "" explorer /select,"%CD%\dist\simtool\simtool.exe"
if not exist "%CD%\dist\simtool\branding\" echo For the company theme, put a "branding" folder at the root of the repository and build again, or copy it next to simtool.exe
pause
exit /b 0

:build
set "COMMIT=unknown"
for /f %%c in ('git rev-parse --short HEAD 2^>nul') do set "COMMIT=%%c"
echo Building simtool from commit %COMMIT% on %DATE% %TIME%   (run "git pull" first to build the latest)
echo [1/6] Python and dependencies
python --version || exit /b 1
python -m pip install --upgrade pip
python -m pip install . pyinstaller pywebview pillow || exit /b 1
echo [2/6] Tests
if "%SIMTOOL_BUILD_TESTS%"=="1" (
  python -m pip install pytest || exit /b 1
  python -m pytest -q || exit /b 1
) else (
  echo Skipped: GitHub runs them on every push. Use "build_windows.bat --tests" to run them here first.
)
echo [3/6] Built-in library
REM Built-in library (REQ-GEN-043): every build on a company computer carries all the models of 03. Models.
REM It is company data: the resulting executable is for internal use, never publish it (the GitHub workflow has none).
if "%SIMTOOL_NO_LIBRARY%"=="1" (
  echo WARNING: building WITHOUT the built-in library because SIMTOOL_NO_LIBRARY=1
) else (
  python packaging\bundle_library.py || exit /b 1
)
echo [4/6] Icon
python packaging\make_icon.py
echo [5/6] Executable
pyinstaller --noconfirm --clean packaging\simtool.spec || exit /b 1
REM build\ is PyInstaller's working folder: its simtool.exe cannot run (no libraries next to it), so it is removed
if exist build rmdir /s /q build
REM Company brand folder (REQ-GEN-088): a git-ignored "branding" folder at the root of the working copy (theme, logo,
REM font, chat.json of the team chat) goes next to simtool.exe, so the portable folder and the installer carry it.
if exist "branding\" (
  xcopy "branding" "dist\simtool\branding\" /E /I /Y /Q >nul || exit /b 1
  echo Company brand folder included: branding\ copied to dist\simtool\branding
) else (
  echo No branding\ folder at the root of the repository: the build has no company theme, font or team chat folder
)
echo [6/6] Installer
REM Windows installer (REQ-GEN-077) made with Inno Setup 6 when it is on this computer; the portable folder is kept.
if exist dist\simtool-*-setup.exe del /q dist\simtool-*-setup.exe
set "ISCC="
for /f "delims=" %%i in ('where ISCC.exe 2^>nul') do if not defined ISCC set "ISCC=%%i"
if not defined ISCC if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not defined ISCC (
  echo Inno Setup 6 was not found: NO installer made, only the portable folder dist\simtool.
  echo To get the installer, install Inno Setup 6 from https://jrsoftware.org/isdl.php choosing
  echo "Install for me only" ^(no administrator rights needed^), then build again.
  exit /b 0
)
set "VER="
for /f %%v in ('python -c "import simtool; print(simtool.__version__)"') do set "VER=%%v"
"%ISCC%" /Q /DAppVersion=%VER% packaging\simtool.iss || exit /b 1
REM A setup built here carries the built-in library (company data): for internal use only, never publish it.
exit /b 0
