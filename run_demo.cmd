@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

rem 语音常开：logs\sis.env.local 存在且填了值时自动注入 SIS 凭证。
rem 缺文件或值不全不拦截启动，只是语音按钮保持不可用。
set "SIS_ENV=%CD%\logs\sis.env.local"
set "SIS_LOADED=0"
if exist "%SIS_ENV%" (
  for /f "usebackq eol=# tokens=1,* delims==" %%A in ("%SIS_ENV%") do (
    if not "%%A"=="" set "%%A=%%B"
  )
  if defined CMK_SIS_AK (
    if defined CMK_SIS_PROJECT_ID if defined CMK_SIS_SK set "SIS_LOADED=1"
  )
)
if not defined CMK_SIS_REGION set "CMK_SIS_REGION=cn-north-4"
if "%SIS_LOADED%"=="1" (
  echo [CodeMateKids] 已载入 SIS 语音配置（区域：%CMK_SIS_REGION%）。
) else (
  echo [CodeMateKids] 未启用 SIS 语音，课堂照常可用。
)

python -c "import sys; sys.exit(0 if sys.version_info[:2]==(3, 12) else 1)" 2>nul
if errorlevel 1 (
  echo [CodeMateKids] 需要 Python 3.12，请安装 Python 3.12 后重试。
  echo 当前解释器版本：
  python --version
  exit /b 1
)

python scripts\check_env.py 2>nul
if errorlevel 2 (
  echo [CodeMateKids] 依赖不完整，已停止启动。
  echo 请先运行：scripts\bootstrap_env.cmd
  exit /b 2
)
if errorlevel 1 (
  echo [CodeMateKids] 环境检查未通过，请检查 Python 3.12 与依赖。
  exit /b 1
)

echo [CodeMateKids] Python 3.12 与依赖校验通过，正在启动 Demo...
echo 打开 http://127.0.0.1:8000/?v=number-controls 开始学习。
python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
endlocal
