"""启动脚本编码守卫：.cmd 只留 ASCII，中文提示由 Python 打印。"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.run_demo import parse_env_file


def test_run_demo_cmd_is_ascii_only() -> None:
    """cmd.exe 在 LF/混合行尾下会把含中文的一行切成两段执行后半截。"""
    data = (ROOT / "run_demo.cmd").read_bytes()
    assert data.decode("ascii")
    assert data.count(b"\n") == data.count(b"\r\n")
    assert b"scripts\\run_demo.py" in data


def test_launcher_prints_chinese_from_python() -> None:
    text = (ROOT / "scripts" / "run_demo.py").read_text(encoding="utf-8")
    assert "SIS 语音配置" in text
    assert "开始学习" in text


def test_cmd_line_endings_are_pinned() -> None:
    attributes = (ROOT / ".gitattributes").read_text(encoding="utf-8")
    assert "*.cmd text eol=crlf" in attributes


def test_env_file_parser(tmp_path) -> None:
    path = tmp_path / "sis.env.local"
    path.write_text(
        "\ufeff# comment\n\nCMK_SIS_AK=ak-1\nCMK_SIS_SK=sk=with=equals\nnot a pair\n",
        encoding="utf-8",
    )
    values = parse_env_file(path)
    assert values == {"CMK_SIS_AK": "ak-1", "CMK_SIS_SK": "sk=with=equals"}


def test_env_file_parser_missing_file(tmp_path) -> None:
    assert parse_env_file(tmp_path / "absent.env") == {}
