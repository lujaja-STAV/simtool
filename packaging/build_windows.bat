@echo off
REM Builds the executable in dist\simtool\simtool.exe (run it from the root of the repository)
python -m pip install --upgrade pip
python -m pip install . pyinstaller pywebview || exit /b 1
python -m pytest -q || exit /b 1
REM Built-in library (REQ-GEN-043): every build on a company computer carries all the models of 03. Models.
REM It is company data: the resulting executable is for internal use, never publish it (the GitHub workflow has none).
if "%SIMTOOL_NO_LIBRARY%"=="1" (
  echo WARNING: building WITHOUT the built-in library because SIMTOOL_NO_LIBRARY=1
) else (
  python packaging\bundle_library.py || exit /b 1
)
pyinstaller --noconfirm --clean packaging\simtool.spec || exit /b 1
echo.
echo Executable ready in dist\simtool\simtool.exe
echo For the corporate theme, copy the "branding" folder next to simtool.exe
