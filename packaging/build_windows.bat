@echo off
REM Builds the executable in dist\simtool\simtool.exe and, with Inno Setup 6, the installer
REM dist\simtool-<version>-setup.exe (REQ-GEN-077), then keeps the build as a version (REQ-GEN-090): the folder
REM dist\simtool-<version>\ (source code of the commit, program folder, setup, VERSION.txt) and dist\simtool-<version>.zip,
REM both copied to the version-control folder given by SIMTOOL_RELEASE_DIR or by the first line of a git-ignored
REM release_folder.txt at the root of the repository (a version already there is never overwritten).
REM It can be double-clicked or run from any folder: the window stays open at the end and the whole output is kept in build.log at the root of the repository (REQ-GEN-071).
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
for %%f in ("%CD%\dist\simtool-*.zip") do echo Version ready:    %%~dpnf\   and   %%~ff
echo Open simtool.exe from dist\simtool, never from build\ (PyInstaller's working folder, removed now).
echo simtool-mcp.exe next to it is the Claude bridge: nothing to install or open. The Claude applications start it
echo themselves once you press "Connect to Claude" in simtool (start screen). Keep it in the same folder.
set "SHOW=%CD%\dist\simtool\simtool.exe"
for %%f in ("%CD%\dist\simtool-*.zip") do set "SHOW=%%~ff"
start "" explorer /select,"%SHOW%"
if not exist "%CD%\dist\simtool\branding\" echo For the company theme, put a "branding" folder at the root of the repository and build again, or copy it next to simtool.exe
pause
exit /b 0

:build
set "COMMIT=unknown"
for /f %%c in ('git rev-parse --short HEAD 2^>nul') do set "COMMIT=%%c"
echo Building simtool from commit %COMMIT% on %DATE% %TIME%   (run "git pull" first to build the latest)
echo [1/7] Python and dependencies
python --version || exit /b 1
python -m pip install --upgrade pip
python -m pip install . pyinstaller pywebview pillow || exit /b 1
set "VER="
for /f %%v in ('python -c "import simtool; print(simtool.__version__)"') do set "VER=%%v"
if not defined VER (echo The version of simtool could not be read & exit /b 1)
echo Version %VER%
echo [2/7] Tests
if "%SIMTOOL_BUILD_TESTS%"=="1" (
  python -m pip install pytest || exit /b 1
  python -m pytest -q || exit /b 1
) else (
  echo Skipped: GitHub runs them on every push. Use "build_windows.bat --tests" to run them here first.
)
echo [3/7] Built-in library
REM Built-in library (REQ-GEN-043): every build on a company computer carries all the models of 03. Models.
REM It is company data: the resulting executable is for internal use, never publish it (the GitHub workflow has none).
if "%SIMTOOL_NO_LIBRARY%"=="1" (
  echo WARNING: building WITHOUT the built-in library because SIMTOOL_NO_LIBRARY=1
) else (
  python packaging\bundle_library.py || exit /b 1
)
echo [4/7] Icon
python packaging\make_icon.py
echo [5/7] Executable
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
echo [6/7] Installer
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
  goto :version
)
"%ISCC%" /Q /DAppVersion=%VER% packaging\simtool.iss || exit /b 1
REM A setup built here carries the built-in library (company data): for internal use only, never publish it.

:version
echo [7/7] Version folder and .zip
REM REQ-GEN-090: dist\simtool-<version>\ = source\ (the files of the commit under Git, nothing git-ignored), simtool\
REM (program folder), the setup and VERSION.txt; zipped with the tar.exe of Windows. Internal use only, like the setup.
set "REL=simtool-%VER%"
set "RELDIR=dist\%REL%"
set "TAR=%SystemRoot%\System32\tar.exe"
if exist "%RELDIR%\" rmdir /s /q "%RELDIR%"
if exist "dist\%REL%.zip" del /q "dist\%REL%.zip"
mkdir "%RELDIR%\source" || exit /b 1
git archive --format=zip -o "%RELDIR%\source.zip" HEAD || exit /b 1
"%TAR%" -x -f "%RELDIR%\source.zip" -C "%RELDIR%\source" || exit /b 1
del /q "%RELDIR%\source.zip"
xcopy "dist\simtool" "%RELDIR%\simtool\" /E /I /Y /Q >nul || exit /b 1
if exist "dist\%REL%-setup.exe" copy /y "dist\%REL%-setup.exe" "%RELDIR%\" >nul
set "BRANCH=unknown"
for /f %%b in ('git rev-parse --abbrev-ref HEAD 2^>nul') do set "BRANCH=%%b"
set "DIRTY=no"
for /f "delims=" %%l in ('git status --porcelain 2^>nul') do set "DIRTY=yes"
set "HASLIB=yes"
if "%SIMTOOL_NO_LIBRARY%"=="1" set "HASLIB=no"
set "HASBRAND=no"
if exist "dist\simtool\branding\" set "HASBRAND=yes"
set "INFO=%RELDIR%\VERSION.txt"
> "%INFO%" echo simtool %VER%
>>"%INFO%" echo Commit: %COMMIT%   branch: %BRANCH%
>>"%INFO%" echo Built: %DATE% %TIME%   computer: %COMPUTERNAME%
>>"%INFO%" echo Built-in library inside: %HASLIB%   company brand folder inside: %HASBRAND%
>>"%INFO%" echo Internal use only: the program carries company data. Never publish it.
if "%DIRTY%"=="yes" >>"%INFO%" echo WARNING: the working copy had changes not committed; source\ holds the commit only, not those changes.
if "%DIRTY%"=="yes" echo WARNING: the working copy has changes not committed: source\ holds commit %COMMIT% only. Commit first to keep them.
pushd dist
"%TAR%" -a -c -f "%REL%.zip" "%REL%" || (popd & exit /b 1)
popd
echo Version folder: %CD%\%RELDIR%
echo Zip:            %CD%\dist\%REL%.zip
REM Version-control folder of the company (never in the repository): SIMTOOL_RELEASE_DIR, else release_folder.txt.
set "DEST=%SIMTOOL_RELEASE_DIR%"
if not defined DEST if exist "release_folder.txt" set /p DEST=<"release_folder.txt"
if not defined DEST (
  echo No version-control folder set: nothing copied. Write its path in release_folder.txt at the root of the
  echo repository ^(or set SIMTOOL_RELEASE_DIR^) to copy each version there.
  exit /b 0
)
set "DEST=%DEST:"=%"
if "%DEST:~-1%"=="\" set "DEST=%DEST:~0,-1%"
REM No parenthesised blocks from here on: a path with ")" in it would break them.
if not exist "%DEST%\" goto :version_unreachable
if exist "%DEST%\%REL%.zip" goto :version_exists
if exist "%DEST%\%REL%\" goto :version_exists
xcopy "%RELDIR%" "%DEST%\%REL%\" /E /I /Y /Q >nul || goto :version_copy_failed
copy /y "dist\%REL%.zip" "%DEST%\" >nul || goto :version_copy_failed
echo Copied to the version-control folder: %DEST%\%REL%\ and %DEST%\%REL%.zip
exit /b 0
:version_exists
echo NOT copied: version %VER% is already in "%DEST%" and is never overwritten. Raise the version or remove it by hand.
exit /b 0
:version_unreachable
echo NOT copied: the version-control folder "%DEST%" cannot be reached. Copy the folder and the .zip by hand.
exit /b 0
:version_copy_failed
echo NOT copied completely: copying to "%DEST%" failed. Check that folder and copy the version by hand.
exit /b 0
