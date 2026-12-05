@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

rem Keep this file ASCII-only. cmd.exe misparses non-ASCII batch lines that
rem were saved with LF. Chinese messages are printed by scripts\run_demo.py.
rem
rem Prefer .venv when bootstrap_env.cmd created it, so a classroom machine does
rem not depend on whichever "python" happens to be first on PATH.

if exist ".venv\Scripts\python.exe" (
  set "CMK_PY=.venv\Scripts\python.exe"
) else (
  set "CMK_PY=python"
  where python >nul 2>nul
  if errorlevel 1 goto missing
)

"%CMK_PY%" scripts\run_demo.py
exit /b %ERRORLEVEL%

:missing
echo [CodeMateKids] Python 3.12 is required. Install Python 3.12 and run again.
exit /b 1
