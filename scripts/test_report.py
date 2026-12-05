"""按第九章的九个分组统计后端回归：用例数、通过、失败、跳过与用例耗时。

用法（在仓库根目录，用启动 Demo 的同一个 Python 3.12）：

    python scripts/test_report.py                  # 全量跑一遍，打印 markdown 表
    python scripts/test_report.py --collect-only   # 只收集，不执行（秒级）
    python scripts/test_report.py tests/test_policy.py tests/test_program.py
    python scripts/test_report.py --json logs/test-report.json

退出码：全量执行无失败为 0；有失败或收集错误为 1（`--collect-only` 只看收集成败）。

为什么要这个脚本：详细方案第九章表 9-1 的分组用例数与耗时是手写的，代码一改就失真，
而项目自己的基线只记在 `docs/run.md` 的「当前基线」一节。这里把「分组 → 测试文件」的
映射固定成代码，数字由 pytest 自己产出，改完测试重跑即可复核，不必再手抄一遍。

分组口径与表 9-1 的九行一一对应；语音、启动、架构守卫、能力矩阵等不在这九行里的测试
归入「其他」并单列文件清单，避免"总数对不上"被悄悄抹平。
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = ROOT / "tests"
COURSE_PATH = ROOT / "content" / "demo-loop" / "course.json"

UNGROUPED = "其他（不在第九章九分组内）"

# 分组 → 测试文件。新增测试文件必须先在归组表里登记，否则会落进「其他」，
# `tests/test_test_report.py` 会因此失败——这是有意的：数字漂移要当场可见。
GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "编译器与 AST 校验",
        (
            "test_program.py",
            "test_program_expression.py",
            "test_program_digest.py",
            "test_policy.py",
            "test_turn_blocks.py",
            "test_preview_parity.py",
        ),
    ),
    (
        "独立 Worker 与熔断",
        (
            "test_runner_limits.py",
            "test_runner_soak.py",
            "test_supervisor_handshake.py",
            "test_supervisor_stderr.py",
            "test_run_recovery.py",
            "test_run_ids.py",
            "test_run_gate.py",
            "test_run_debug.py",
            "test_launcher.py",
        ),
    ),
    (
        "课包 Schema 与完整性",
        (
            "test_course.py",
            "test_course_admission.py",
            "test_course_structure.py",
            "test_course_refresh.py",
            "test_course_initial_program.py",
            "test_course_dnd_0_2_0.py",
        ),
    ),
    (
        "三维判题与 9 例反例",
        (
            "test_square_path.py",
            "test_square_structure.py",
            "test_rectangle.py",
            "test_run_branch.py",
            "test_run_obstacle.py",
            "test_execution_cause.py",
            "test_negative_cases.py",
            "test_teaching.py",
        ),
    ),
    (
        "错因诊断与三级提示",
        (
            "test_diagnosis.py",
            "test_error_text.py",
            "test_classroom_chat.py",
            "test_redline_baseline_0_7_0.py",
            "test_redline_baseline_0_8_0.py",
            "test_api_compat_ai.py",
        ),
    ),
    (
        "受控动作与本地回退",
        (
            "test_model_config.py",
            "test_model_dto_compat.py",
            "test_model_probe_report.py",
            "test_replay_events.py",
        ),
    ),
    (
        "参数化迁移与八步验题",
        ("test_practice.py",),
    ),
    (
        "SQLite 存储与隔离",
        (
            "test_learning_memory.py",
            "test_session.py",
            "test_tab_isolation.py",
            "test_project_roundtrip.py",
            "test_run_snapshot.py",
            "test_smoke.py",
        ),
    ),
    (
        "内容审核与脱敏日志",
        (
            "test_moderation_config.py",
            "test_moderation_check.py",
            "test_moderation_call_sites.py",
            "test_practice_moderation.py",
            "test_logging.py",
            "test_net_policy.py",
            "test_model_logging.py",
        ),
    ),
)

_FILE_TO_GROUP: dict[str, str] = {
    name: group for group, names in GROUPS for name in names
}

# 明确不属于第九章九分组的测试：启动、语音、架构守卫、能力矩阵、离线安装，
# 以及本脚本自己的守卫。
# 名单显式列出，新文件落进来必须先选择「归组」还是「登记为其他」，不允许悄悄滑进合计。
OUT_OF_SCOPE: tuple[str, ...] = (
    "test_startup.py",
    "test_startup_elapsed.py",
    "test_speech_config.py",
    "test_speech_peek.py",
    "test_speech_recognize.py",
    "test_speech_synthesize.py",
    "test_architecture_guards.py",
    "test_matrix_doc.py",
    "test_offline_env.py",
    "test_test_report.py",
)

_PYTEST_BASE = (sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider")


@dataclass
class Stat:
    """一个分组的统计结果。collect-only 模式下 through/skipped 为 None。"""

    name: str
    files: list[str] = field(default_factory=list)
    total: int = 0
    passed: int = 0
    failed: int = 0
    skipped: int = 0
    seconds: float = 0.0

    @property
    def file_count(self) -> int:
        return len(self.files)


def discover_test_files() -> list[str]:
    """仓库里实际存在的后端测试文件（`tests/test_*.py`）。"""
    return sorted(path.name for path in TESTS_DIR.glob("test_*.py"))


def unregistered_files() -> list[str]:
    """既没归组、也没登记为「其他」的测试文件——新加测试会在这里冒出来。"""
    known = set(_FILE_TO_GROUP) | set(OUT_OF_SCOPE)
    return [name for name in discover_test_files() if name not in known]


def group_of(filename: str) -> str:
    """文件名所属分组；没登记过的算「其他」。"""
    return _FILE_TO_GROUP.get(filename, UNGROUPED)


def summarize(records: list[dict]) -> list[Stat]:
    """把逐条用例记录聚合成分组统计，末尾总是带上「其他」。"""
    stats = {name: Stat(name=name) for name, _ in GROUPS}
    stats[UNGROUPED] = Stat(name=UNGROUPED)
    for record in records:
        name = Path(str(record.get("file") or "")).name
        stat = stats[group_of(name)]
        if name not in stat.files:
            stat.files.append(name)
        stat.total += 1
        status = record.get("status")
        if status == "passed":
            stat.passed += 1
        elif status == "skipped":
            stat.skipped += 1
        elif status is None:
            continue  # --collect-only：只数用例，不判通过与否
        else:
            stat.failed += 1
        stat.seconds += float(record.get("time") or 0.0)
    return [stats[name] for name, _ in GROUPS] + [stats[UNGROUPED]]


def _case_file(case: ET.Element) -> str:
    """用例所属文件：junit 有时只给 classname（`tests.test_course`），没有 `file` 属性。"""
    declared = case.get("file")
    if declared:
        return declared
    classname = case.get("classname") or ""
    if not classname:
        return ""
    return classname.replace(".", "/") + ".py"


def _parse_junit(path: Path) -> list[dict]:
    tree = ET.parse(path)
    records: list[dict] = []
    for case in tree.iter("testcase"):
        status = "passed"
        for child in case:
            if child.tag in ("failure", "error"):
                status = "failed"
                break
            if child.tag == "skipped":
                status = "skipped"
                break
        records.append(
            {
                "file": _case_file(case),
                "name": case.get("name") or "",
                "status": status,
                "time": float(case.get("time") or 0.0),
            }
        )
    return records


def _collect_records(targets: list[str], basetemp: str | None = None) -> list[dict]:
    """`--collect-only` 模式：只解析用例节点，不执行。"""
    command = [*_PYTEST_BASE, "--collect-only", *targets]
    if basetemp:
        command.append(f"--basetemp={basetemp}")
    output = subprocess.run(
        command, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if output.returncode not in (0, 5):  # 5 = 没收集到用例
        sys.stderr.write(output.stdout[-4000:] + output.stderr[-4000:])
        raise SystemExit(output.returncode)
    records: list[dict] = []
    for line in output.stdout.splitlines():
        line = line.strip()
        if "::" not in line or " " in line.split("::")[0]:
            continue
        records.append({"file": line.split("::")[0], "name": line, "status": None, "time": 0.0})
    return records


def _run_records(targets: list[str], junit_path: Path, basetemp: str | None = None) -> tuple[int, list[dict]]:
    command = [*_PYTEST_BASE, f"--junitxml={junit_path}"]
    if basetemp:
        Path(basetemp).mkdir(parents=True, exist_ok=True)
        command.append(f"--basetemp={basetemp}")
    command.extend(targets)
    completed = subprocess.run(
        command, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if not junit_path.exists():
        sys.stderr.write(completed.stdout[-4000:] + completed.stderr[-4000:])
        raise SystemExit(completed.returncode or 1)
    return completed.returncode, _parse_junit(junit_path)


def _course_version() -> str:
    try:
        return str(json.loads(COURSE_PATH.read_text(encoding="utf-8")).get("contentVersion") or "-")
    except (OSError, json.JSONDecodeError):
        return "-"


def _commit() -> str:
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        return completed.stdout.strip() or "-"
    except OSError:
        return "-"


def render(stats: list[Stat], *, mode: str, commit: str, content_version: str) -> str:
    """markdown 表：一行一个分组，末尾合计。"""
    executed = mode == "run"
    lines = [
        "| 分组 | 测试文件 | 用例数 | 通过 | 失败 | 跳过 | 用例耗时(s) |",
        "|---|---|---|---|---|---|---|",
    ]
    for stat in stats:
        middle = f"{stat.passed} | {stat.failed} | {stat.skipped}" if executed else "— | — | —"
        lines.append(
            f"| {stat.name} | {stat.file_count} | {stat.total} | {middle} | {stat.seconds:.1f} |"
        )
    if executed:
        total_middle = (
            f"**{sum(s.passed for s in stats)}** | **{sum(s.failed for s in stats)}** "
            f"| **{sum(s.skipped for s in stats)}**"
        )
    else:
        total_middle = "**—** | **—** | **—**"
    lines.append(
        f"| **合计** | **{sum(s.file_count for s in stats)}** | **{sum(s.total for s in stats)}** "
        f"| {total_middle} | **{sum(s.seconds for s in stats):.1f}** |"
    )
    header = (
        f"口径：提交 `{commit}` · contentVersion `{content_version}` · "
        f"{'全量执行' if executed else '仅收集不执行'} · "
        f"{datetime.now().astimezone().strftime('%Y-%m-%d %H:%M:%S')}"
    )
    return "\n".join([header, ""] + lines)


def as_dict(stats: list[Stat], *, mode: str, commit: str, content_version: str) -> dict:
    return {
        "mode": mode,
        "commit": commit,
        "contentVersion": content_version,
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "groups": [
            {
                "name": stat.name,
                "files": stat.files,
                "tests": stat.total,
                "passed": stat.passed,
                "failed": stat.failed,
                "skipped": stat.skipped,
                "seconds": round(stat.seconds, 3),
            }
            for stat in stats
        ],
        "totals": {
            "files": sum(stat.file_count for stat in stats),
            "tests": sum(stat.total for stat in stats),
            "passed": sum(stat.passed for stat in stats),
            "failed": sum(stat.failed for stat in stats),
            "skipped": sum(stat.skipped for stat in stats),
            "seconds": round(sum(stat.seconds for stat in stats), 3),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="按第九章九分组统计后端回归结果")
    parser.add_argument("targets", nargs="*", help="只统计这些路径（默认 tests）")
    parser.add_argument("--collect-only", action="store_true", help="只收集，不执行")
    parser.add_argument("--json", metavar="PATH", help="把结果写成 JSON")
    parser.add_argument(
        "--basetemp",
        metavar="PATH",
        help="透传给 pytest 的 --basetemp；系统临时目录不可写时用（默认由 pytest 决定）",
    )
    args = parser.parse_args(argv)

    targets = args.targets or ["tests"]
    commit = _commit()
    content_version = _course_version()

    if args.collect_only:
        records = _collect_records(targets, args.basetemp)
        mode = "collect"
        exit_code = 0
    else:
        junit_path = Path(
            os.environ.get("CMK_TEST_REPORT_XML")
            or Path(tempfile.gettempdir()) / "cmk-test-report.xml"
        )
        junit_path.parent.mkdir(parents=True, exist_ok=True)
        exit_code, records = _run_records(targets, junit_path, args.basetemp)
        mode = "run"

    stats = summarize(records)
    print(render(stats, mode=mode, commit=commit, content_version=content_version))

    if args.json:
        payload = as_dict(stats, mode=mode, commit=commit, content_version=content_version)
        Path(args.json).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8",
        )

    ungrouped = unregistered_files()
    if ungrouped:
        print("\n未归组也未登记为「其他」（请先在 scripts/test_report.py 里处理）：")
        for name in ungrouped:
            print(f"- {name}")

    failures = sum(stat.failed for stat in stats)
    if failures:
        print(f"\n失败 {failures} 项，见上方表；明细用 pytest 重跑对应文件。")
    return exit_code if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
