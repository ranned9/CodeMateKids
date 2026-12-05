"""离线安装包脚本：命令拼装与离线包状态判定。

只测纯逻辑（命令参数、manifest 校验），不联网、不跑 pip；
真实的“下载 → 离线安装”由 `python scripts\\offline_env.py build|install` 手工验证。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import offline_env


def _bundle(tmp_path: Path, name: str = "demo-1.0-py3-none-any.whl") -> Path:
    """造一个最小离线包：一个 wheel 文件 + write_manifest 生成的真实 manifest。"""
    out = tmp_path / "offline"
    wheels = out / offline_env.WHEELS_DIRNAME
    wheels.mkdir(parents=True)
    (wheels / name).write_bytes(b"wheel-bytes")
    offline_env.write_manifest(out, wheels, binary_only=True)
    return out


def test_offline_install_never_touches_the_index(tmp_path: Path) -> None:
    wheels = tmp_path / "wheels"
    commands = offline_env.install_commands("python", wheels_dir=wheels)

    assert len(commands) == 1, "离线安装只应有一条命令，不能偷偷去升级 pip"
    command = commands[0]
    assert "--no-index" in command
    assert command[command.index("--find-links") + 1] == str(wheels)
    assert command[command.index("--requirement") + 1] == str(offline_env.LOCK)


def test_online_install_keeps_pip_upgrade() -> None:
    commands = offline_env.install_commands("python", wheels_dir=None)

    assert "--upgrade" in commands[0] and "pip" in commands[0], "联网安装要先升级 pip，保持原有行为"
    assert "--requirement" in commands[1]
    assert all("--no-index" not in command for command in commands)


def test_download_prefers_wheels_only() -> None:
    command = offline_env.download_command("python", Path("dest"), binary_only=True)

    assert command[command.index("--only-binary") + 1] == ":all:"
    assert "--requirement" in command


def test_bundle_needs_manifest(tmp_path: Path) -> None:
    ready, reason = offline_env.bundle_status(tmp_path / "offline")

    assert ready is False
    assert "manifest" in reason


def test_bundle_accepts_intact_files(tmp_path: Path) -> None:
    ready, reason = offline_env.bundle_status(_bundle(tmp_path), full=True)

    assert ready is True, reason
    assert "1 个文件" in reason


def test_bundle_rejects_tampered_file(tmp_path: Path) -> None:
    out = _bundle(tmp_path)
    (out / offline_env.WHEELS_DIRNAME / "demo-1.0-py3-none-any.whl").write_bytes(b"tampered")

    ready, reason = offline_env.bundle_status(out)

    assert ready is False
    assert "被改动" in reason


def test_bundle_rejects_changed_lock(tmp_path: Path) -> None:
    out = _bundle(tmp_path)
    manifest_path = out / offline_env.MANIFEST_NAME
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["requirementsLock"]["sha256"] = "0" * 64
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")

    ready, reason = offline_env.bundle_status(out)

    assert ready is False
    assert "已变更" in reason


def test_lock_entries_are_pinned() -> None:
    entries = offline_env.lock_requirements()

    assert entries, "requirements.lock.txt 不应为空"
    assert all("==" in entry for entry in entries), "锁定文件里的每一条都必须是精确版本"
