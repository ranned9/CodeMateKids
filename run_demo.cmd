@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

rem Keep this file ASCII-only. cmd.exe misparses non-ASCII batch lines that
rem were saved with LF. Chinese messages are printed by scripts\run_demo.py.

where python >nul 2>nul
if errorlevel 1 (
  echo [CodeMateKids] Python 3.12 is required. Install Python 3.12 and run again.
  exit /b 1
)

python scripts\run_demo.py
exit /b %ERRORLEVEL%
