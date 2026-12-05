r"""离线安装包构建与环境安装：把锁定依赖收进 offline/，并支持无外网安装。

课堂机房常常没有外网，`pip install -r requirements.lock.txt` 会在第一步就失败。
这个脚本把两件事放在一起：

1. `build`：在**有网**的机器上把 `requirements.lock.txt` 的 wheel 全部下载到
   `offline/wheels/`，同时写 `offline/manifest.json`（Python 版本、平台、逐文件
   sha256、锁定依赖快照），并立即用 `pip install --dry-run --no-index` 自检
   “只靠这个目录能不能装齐”。
2. `install`：在**目标机器**上创建 `.venv` 并安装依赖；检测到完整离线包时走
   `--no-index --find-links`，没有离线包时退回原来的联网安装。
3. `verify`：重新核对 manifest 的 sha256 与可安装性，用于拷贝到机房后先做一次体检。

用法（Windows，Python 3.12）：

    python scripts\offline_env.py build        # 联网机器上生成离线包
    python scripts\offline_env.py build --zip  # 额外打一个可整包拷贝的 zip
    python scripts\offline_env.py verify       # 校验离线包完整性与可安装性
    python scripts\offline_env.py install      # 创建 .venv 并安装（优先走离线包）

产物：

    offline\wheels\*.whl
    offline\manifest.json
    offline\CodeMateKids-offline-wheels.zip   # 仅 --zip 时生成

`scripts\bootstrap_env.cmd` 只负责定位 Python 3.12，真正的安装逻辑都在这里，
因此 .cmd 可以保持纯 ASCII（cmd.exe 会把含中文的 LF 行切坏）。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "requirements.lock.txt"
DEFAULT_OUT = ROOT / "offline"
WHEELS_DIRNAME = "wheels"
MANIFEST_NAME = "manifest.json"
MANIFEST_FORMAT = 1
ZIP_NAME = "CodeMateKids-offline-wheels.zip"


def _say(text: str = "") -> None:
    print(text, flush=True)


def _run(command: list[str], *, capture: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=str(ROOT),
        check=False,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=capture,
    )


def lock_requirements(lock_path: Path = LOCK) -> list[str]:
    """锁定文件里的依赖行：去掉空行与 `#` 注释，保留原顺序。"""
    lines: list[str] = []
    for raw in lock_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line and not line.startswith("#"):
            lines.append(line)
    return lines


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def wheel_files(wheels_dir: Path) -> list[Path]:
    if not wheels_dir.is_dir():
        return []
    return sorted(path for path in wheels_dir.iterdir() if path.is_file())


def download_command(
    python: str, dest: Path, *, binary_only: bool, index_url: str | None = None
) -> list[str]:
    """pip download 命令：锁定文件决定版本，`--only-binary` 保证拿到可直接安装的 wheel。"""
    command = [
        python,
        "-m",
        "pip",
        "download",
        "--dest",
        str(dest),
        "--requirement",
        str(LOCK),
        "--disable-pip-version-check",
        "--no-input",
    ]
    if binary_only:
        command += ["--only-binary", ":all:"]
    if index_url:
        command += ["--index-url", index_url]
    return command


def verify_command(python: str, wheels_dir: Path) -> list[str]:
    """离线可安装性自检：不联网、不落盘地解析一遍锁定依赖。

    `--ignore-installed` 很关键：否则已装好的包会被当成“已满足”，
    缺 wheel 的依赖就查不出来。
    """
    return [
        python,
        "-m",
        "pip",
        "install",
        "--dry-run",
        "--ignore-installed",
        "--no-index",
        "--find-links",
        str(wheels_dir),
        "--requirement",
        str(LOCK),
        "--disable-pip-version-check",
    ]


def venv_python(root: Path = ROOT) -> Path:
    if os.name == "nt":
        return root / ".venv" / "Scripts" / "python.exe"
    return root / ".venv" / "bin" / "python"


def install_commands(python: str, *, wheels_dir: Path | None) -> list[list[str]]:
    """安装命令序列：离线只装锁定依赖；联网先升级 pip，保持原有行为。"""
    base = [python, "-m", "pip", "install", "--disable-pip-version-check"]
    if wheels_dir is not None:
        return [base + ["--no-index", "--find-links", str(wheels_dir), "--requirement", str(LOCK)]]
    return [
        [python, "-m", "pip", "install", "--upgrade", "pip", "--disable-pip-version-check"],
        base + ["--requirement", str(LOCK)],
    ]


def read_manifest(out_dir: Path) -> dict | None:
    path = out_dir / MANIFEST_NAME
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("format") != MANIFEST_FORMAT:
        return None
    if not isinstance(data.get("files"), list):
        return None
    return data


def bundle_status(out_dir: Path, *, full: bool = False) -> tuple[bool, str]:
    """离线包是否可用：manifest 存在、锁定文件没变、文件齐全（可选逐个哈希）。

    返回 `(ready, 说明)`。说明会直接打给老师看，所以用中文。
    """
    manifest = read_manifest(out_dir)
    if manifest is None:
        return False, "没有找到 offline\\manifest.json"
    lock = manifest.get("requirementsLock") or {}
    if lock.get("sha256") and lock["sha256"] != sha256_file(LOCK):
        return False, "requirements.lock.txt 已变更，离线包需要重新生成"
    wheels_dir = out_dir / WHEELS_DIRNAME
    missing: list[str] = []
    total = 0
    for entry in manifest["files"]:
        name = entry.get("name")
        if not isinstance(name, str) or not name:
            return False, "manifest 里有非法文件名"
        path = wheels_dir / name
        if not path.is_file():
            missing.append(name)
            continue
        size = path.stat().st_size
        if isinstance(entry.get("size"), int) and entry["size"] != size:
            missing.append(name)
            continue
        if full and entry.get("sha256") and entry["sha256"] != sha256_file(path):
            missing.append(name)
            continue
        total += size
    if missing:
        preview = "、".join(missing[:3])
        more = f" 等 {len(missing)} 个" if len(missing) > 3 else ""
        return False, f"离线包缺文件或被改动：{preview}{more}"
    return True, f"{len(manifest['files'])} 个文件，{total / 1024 / 1024:.1f} MB"


def write_manifest(out_dir: Path, wheels_dir: Path, *, binary_only: bool) -> dict:
    entries = [
        {"name": path.name, "size": path.stat().st_size, "sha256": sha256_file(path)}
        for path in wheel_files(wheels_dir)
    ]
    manifest = {
        "format": MANIFEST_FORMAT,
        "createdAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "python": platform.python_version(),
        "interpreter": sys.executable,
        "platform": sys.platform,
        "machine": platform.machine(),
        "binaryOnly": binary_only,
        "requirementsLock": {
            "path": "requirements.lock.txt",
            "sha256": sha256_file(LOCK),
            "entries": lock_requirements(),
        },
        "files": entries,
        "totalBytes": sum(entry["size"] for entry in entries),
    }
    (out_dir / MANIFEST_NAME).write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return manifest


def make_zip(out_dir: Path) -> Path:
    """把 manifest 与 wheel 打成一个可整包拷贝的 zip（zip 自身不重复入包）。"""
    target = out_dir / ZIP_NAME
    wheels_dir = out_dir / WHEELS_DIRNAME
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.write(out_dir / MANIFEST_NAME, MANIFEST_NAME)
        for path in wheel_files(wheels_dir):
            archive.write(path, f"{WHEELS_DIRNAME}/{path.name}")
    return target


def _verify_install(python: str, wheels_dir: Path) -> bool:
    result = _run(verify_command(python, wheels_dir), capture=True)
    if result.returncode == 0:
        return True
    _say("[offline] 离线安装自检未通过，pip 输出如下：")
    output = (result.stdout or "") + (result.stderr or "")
    _say(output.strip()[-2000:])
    return False


def build(args: argparse.Namespace) -> int:
    out_dir = Path(args.out).resolve()
    wheels_dir = out_dir / WHEELS_DIRNAME
    if args.force and wheels_dir.is_dir():
        shutil.rmtree(wheels_dir)
    wheels_dir.mkdir(parents=True, exist_ok=True)

    binary_only = not args.allow_sdist
    _say(f"[offline] 目标目录：{out_dir}")
    _say("[offline] 正在下载锁定依赖的 wheel（需要外网，只需做一次）...")
    result = _run(download_command(sys.executable, wheels_dir, binary_only=binary_only,
                                   index_url=args.index_url))
    if result.returncode != 0 and binary_only:
        _say("[offline] 严格 wheel 模式失败，回退为允许源码包；离线安装那一步可能需要编译工具。")
        binary_only = False
        result = _run(download_command(sys.executable, wheels_dir, binary_only=binary_only,
                                       index_url=args.index_url))
    if result.returncode != 0:
        _say("[offline] 下载失败：检查网络、pip 源与 requirements.lock.txt。")
        return 2

    manifest = write_manifest(out_dir, wheels_dir, binary_only=binary_only)
    count = len(manifest["files"])
    size_mb = manifest["totalBytes"] / 1024 / 1024
    if count == 0:
        _say("[offline] 没有下载到任何文件，请检查 requirements.lock.txt。")
        return 2
    _say(f"[offline] 已写入 {count} 个文件（{size_mb:.1f} MB）与 manifest.json")
    if not binary_only:
        _say("[offline] 注意：本次包含源码包，目标机器离线安装时可能需要编译器。")

    if not args.no_verify and not _verify_install(sys.executable, wheels_dir):
        return 3
    if not args.no_verify:
        _say("[offline] 离线安装自检通过：只靠 offline\\wheels 即可装齐锁定依赖。")

    if args.zip:
        target = make_zip(out_dir)
        _say(f"[offline] 已打包：{target}（{target.stat().st_size / 1024 / 1024:.1f} MB）")

    _say("[offline] 下一步：把 offline 目录（或 zip）随仓库一起拷到目标机器，运行 scripts\\bootstrap_env.cmd")
    return 0


def verify(args: argparse.Namespace) -> int:
    out_dir = Path(args.out).resolve()
    ready, reason = bundle_status(out_dir, full=not args.quick)
    if not ready:
        _say(f"[offline] 离线包不可用：{reason}")
        return 3
    _say(f"[offline] 离线包完整：{reason}")
    if not _verify_install(sys.executable, out_dir / WHEELS_DIRNAME):
        return 3
    _say("[offline] 离线安装自检通过。")
    return 0


def install(args: argparse.Namespace) -> int:
    if sys.version_info[:2] != (3, 12):
        _say(f"[offline] 需要 Python 3.12，当前为 {sys.version.split()[0]}。")
        return 1

    out_dir = Path(args.out).resolve()
    ready, reason = bundle_status(out_dir)
    offline = args.offline or (not args.online and ready)
    if args.offline and not ready:
        _say(f"[offline] 指定了离线安装，但离线包不可用：{reason}")
        return 3
    wheels_dir = out_dir / WHEELS_DIRNAME if offline else None
    _say(f"[offline] 安装模式：{'离线包' if offline else '联网 pip'}（{reason}）")

    target = venv_python()
    if not target.is_file():
        _say("[offline] 正在创建虚拟环境 .venv ...")
        created = _run([sys.executable, "-m", "venv", str(ROOT / ".venv")])
        if created.returncode != 0 or not target.is_file():
            _say("[offline] 虚拟环境创建失败，请检查 Python 3.12 安装。")
            return 2
    else:
        _say("[offline] 复用已有虚拟环境 .venv")

    for command in install_commands(str(target), wheels_dir=wheels_dir):
        _say(f"[offline] {' '.join(command)}")
        if _run(command).returncode != 0:
            _say("[offline] 依赖安装失败：" + ("离线包不完整" if offline else "检查网络或 pip 源"))
            return 3

    check = _run([str(target), str(ROOT / "scripts" / "check_env.py")], capture=True)
    output = ((check.stdout or "") + (check.stderr or "")).strip()
    if output:
        _say(output)
    if check.returncode != 0:
        _say("[offline] 依赖自检未通过，请看上面的输出。")
        return 3

    _say("[offline] 环境准备完成。")
    _say("[offline] 启动课堂：run_demo.cmd（会自动使用 .venv）")
    _say("[offline] 跑测试：" + str(venv_python()) + " -m pytest tests -q")
    return 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    parser = argparse.ArgumentParser(description="离线安装包构建与环境安装")
    subparsers = parser.add_subparsers(dest="command", required=True)

    build_parser = subparsers.add_parser("build", help="下载锁定依赖的 wheel 并写 manifest")
    build_parser.add_argument("--out", default=str(DEFAULT_OUT), help="离线包目录，默认 offline")
    build_parser.add_argument("--zip", action="store_true", help="额外打一个整包 zip")
    build_parser.add_argument("--force", action="store_true", help="先清空已有 wheels 目录")
    build_parser.add_argument("--allow-sdist", action="store_true", help="允许源码包（默认只要 wheel）")
    build_parser.add_argument("--index-url", default=None, help="指定 pip 源（默认用 pip 配置）")
    build_parser.add_argument("--no-verify", action="store_true", help="跳过离线安装自检")
    build_parser.set_defaults(func=build)

    verify_parser = subparsers.add_parser("verify", help="校验离线包完整性与可安装性")
    verify_parser.add_argument("--out", default=str(DEFAULT_OUT))
    verify_parser.add_argument("--quick", action="store_true", help="只核对文件大小，不算 sha256")
    verify_parser.set_defaults(func=verify)

    install_parser = subparsers.add_parser("install", help="创建 .venv 并安装依赖")
    install_parser.add_argument("--out", default=str(DEFAULT_OUT))
    install_parser.add_argument("--offline", action="store_true", help="强制走离线包")
    install_parser.add_argument("--online", action="store_true", help="强制联网安装")
    install_parser.set_defaults(func=install)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
