@echo off
setlocal
cd /d "%~dp0.."

rem Keep this file ASCII-only: cmd.exe misparses non-ASCII lines saved with LF.
rem Chinese messages are printed by scripts\offline_env.py.
rem
rem This wrapper only locates Python 3.12. The actual work (create .venv, install
rem locked requirements, prefer the offline wheel bundle) lives in Python.

set "CMK_PY="
where py >nul 2>nul
if errorlevel 1 goto try_python
py -3.12 -c "import sys" >nul 2>nul
if errorlevel 1 goto try_python
set "CMK_PY=py -3.12"
goto run

:try_python
where python >nul 2>nul
if errorlevel 1 goto missing
set "CMK_PY=python"

:run
%CMK_PY% scripts\offline_env.py install %*
exit /b %ERRORLEVEL%

:missing
echo [CodeMateKids] Python 3.12 is required. Install Python 3.12 and run again.
exit /b 1
