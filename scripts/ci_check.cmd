@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0.."

rem Keep this file ASCII-only: cmd.exe misparses non-ASCII batch lines saved with LF.
rem One command for "did I break anything": backend pytest + the 20 Node checks.

if exist ".venv\Scripts\python.exe" (
  set "CMK_PY=.venv\Scripts\python.exe"
) else (
  set "CMK_PY=python"
)

"%CMK_PY%" -m pytest tests -q -p no:cacheprovider
if errorlevel 1 goto failed

for %%f in (tests\js_*_check.mjs) do (
  node "%%f"
  if errorlevel 1 goto failed
)

echo [CodeMateKids] CI check passed.
exit /b 0

:failed
echo [CodeMateKids] CI check failed.
exit /b 1
