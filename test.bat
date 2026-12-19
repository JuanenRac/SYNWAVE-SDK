@echo off
REM SYNWAVE-SDK - written by SYNWAVE-DOCS/tools/sync_ci_tools.py
cd /d "%~dp0"
set "PYTHONPATH=%~dp0python\src"
python -m unittest discover -s tests -v
if errorlevel 1 exit /b 1
call npm --prefix typescript test
if errorlevel 1 exit /b 1
