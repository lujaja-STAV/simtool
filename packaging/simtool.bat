@echo off
REM Opens simtool with the installed Python (alternative to the .exe). Run it from the root of the repository.
set PYTHONPATH=%~dp0..\src;%PYTHONPATH%
python -m simtool app %*
