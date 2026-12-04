"""run_demo.cmd 的 Python 部分：中文提示、SIS 与审核环境文件、依赖检查与 uvicorn。

.cmd 只保留 ASCII：cmd.exe 在 LF/混合行尾下遇到中文会把一行切成两段并执行后半截，
把提示搬到 Python 后，启动脚本怎么存行尾都不会再触发该问题。
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = ROOT / "logs" / "sis.env.local"
CHECK_ENV = ROOT / "scripts" / "check_env.py"
HOST = "127.0.0.1"
PORT = "8000"

SIS_KEYS = ("CMK_SIS_AK", "CMK_SIS_PROJECT_ID", "CMK_SIS_SK")
MODERATION_KEYS = ("CMK_MODERATION_AK", "CMK_MODERATION_PROJECT_ID", "CMK_MODERATION_SK")


def parse_env_file(path: Path) -> dict[str, str]:
    """解析 KEY=VALUE；忽略空行与 # 注释，值内的 = 保留。"""
    if not path.is_file():
        return {}
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        text = path.read_text(encoding="gbk", errors="replace")
    values: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if key:
            values[key] = value.strip()
    return values


def apply_sis_env(environ=None) -> str:
    """把 logs\\sis.env.local 注入环境（文件优先，与旧 cmd 一致），返回区域。"""
    env = os.environ if environ is None else environ
    env.update(parse_env_file(ENV_FILE))
    env.setdefault("CMK_SIS_REGION", "cn-north-4")
    return env["CMK_SIS_REGION"]


def sis_ready(environ=None) -> bool:
    env = os.environ if environ is None else environ
    return all(env.get(key) for key in SIS_KEYS)


def moderation_ready(environ=None) -> bool:
    """审核与 SIS 各自记账：只配一项时另一项照常停用，互不牵连。"""
    env = os.environ if environ is None else environ
    return all(env.get(key) for key in MODERATION_KEYS)


def _say(text: str = "") -> None:
    print(text, flush=True)


def _check_python() -> bool:
    if sys.version_info[:2] == (3, 12):
        return True
    _say("[CodeMateKids] 需要 Python 3.12，请安装 Python 3.12 后重试。")
    _say(f"当前解释器版本：{sys.version.split()[0]}")
    return False


def _check_dependencies() -> int:
    result = subprocess.run(
        [sys.executable, str(CHECK_ENV)],
        cwd=str(ROOT),
        stderr=subprocess.DEVNULL,
    )
    if result.returncode == 2:
        _say("[CodeMateKids] 依赖不完整，已停止启动。")
        _say(r"[CodeMateKids] 请先运行：scripts\bootstrap_env.cmd")
        return 2
    if result.returncode != 0:
        _say("[CodeMateKids] 环境检查未通过，请检查 Python 3.12 与依赖。")
        return 1
    return 0


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    region = apply_sis_env()
    if sis_ready():
        _say(f"[CodeMateKids] 已载入 SIS 语音配置（区域：{region}）。")
    else:
        _say("[CodeMateKids] 未启用 SIS 语音，课堂照常可用。")
    if moderation_ready():
        _say("[CodeMateKids] 已载入内容审核配置，模型回复多一道检查。")
    else:
        _say("[CodeMateKids] 未启用内容审核，课堂照常可用。")

    if not _check_python():
        return 1

    code = _check_dependencies()
    if code:
        return code

    _say("[CodeMateKids] Python 3.12 与依赖校验通过，正在启动 Demo...")
    _say(f"打开 http://{HOST}:{PORT}/?v=number-controls 开始学习。")
    try:
        return subprocess.call(
            [sys.executable, "-m", "uvicorn", "backend.app:app", "--host", HOST, "--port", PORT],
            cwd=str(ROOT),
        )
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
