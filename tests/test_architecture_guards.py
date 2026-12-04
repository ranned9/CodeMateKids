"""架构守卫：三条“唯一真源”约定，任何一侧改动都会在这里先失败。

放在同一个文件里，是因为它们防的是同一类问题——同一条规则被抄成两份，然后各自漂移：

1. 沙箱内建名单：AST 门（`policy`）与运行时 globals（`runtime_api`）必须认同一份白名单；
2. 运行门禁：单条判定（`evaluate_run_gate`）与能力播报（`build_run_capability`）
   必须给出同一个原因码，否则“系统信息说能跑、点运行却被拦”；
3. 分层：`domain/`、`session/`、`runner/` 不得反向依赖上层。已有几处历史反向依赖
   登记在 `KNOWN_UPWARD_IMPORTS` 里，只许减少，不许新增。
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from backend.runner import policy, runtime_api
from backend.service.gate import build_run_capability, evaluate_run_gate

ROOT = Path(__file__).resolve().parents[1]


# --- 1. 沙箱名单 ---------------------------------------------------------

def test_sandbox_allowlists_agree() -> None:
    """策略层放行的调用，必须都能在运行时 globals 里找到同名实现。"""
    injected = set(runtime_api.make_globals(runtime_api.Stage(), lambda *args: None))
    # print 不是内建白名单的一员，它由 make_globals 单独注入成输出收集器。
    runtime_allowed = set(runtime_api.SAFE_BUILTIN_NAMES) | {"print"}

    assert "print" in injected, "make_globals 没有注入 print：策略层会放行一个运行时就 NameError 的调用"
    assert runtime_allowed == set(policy.ALLOWED_BUILTIN_CALLS), (
        "沙箱白名单两侧不一致：runtime_api.SAFE_BUILTIN_NAMES 与 policy.ALLOWED_BUILTIN_CALLS 必须逐项相同"
    )
    assert set(runtime_api.BANNED_BUILTIN_NAMES) == set(policy.BANNED_NAMES), (
        "禁用名单两侧不一致：runtime_api.BANNED_BUILTIN_NAMES 与 policy.BANNED_NAMES 必须逐项相同"
    )


# --- 2. 运行门禁 ---------------------------------------------------------

CHECK_ORDER = ("os", "python", "schema", "worker", "course")

# 环境检查名 → 预期原因码。两条路径必须对每一种失败给同一个答案。
GATE_LADDER = (
    ("os", "PYTHON_VERSION_MISMATCH"),
    ("python", "PYTHON_VERSION_MISMATCH"),
    ("schema", "COURSE_VERSION_UNSUPPORTED"),
    ("worker", "RUNNER_UNAVAILABLE"),
    ("course", "COURSE_VERSION_UNSUPPORTED"),
)


def _report(failing: str | None) -> dict:
    return {
        "checks": [
            {"name": name, "status": "failed" if name == failing else "passed"}
            for name in CHECK_ORDER
        ]
    }


@pytest.mark.parametrize("failing,expected", GATE_LADDER)
def test_run_gate_and_capability_agree(failing: str, expected: str) -> None:
    report = _report(failing)
    decision = evaluate_run_gate(report, "main", True)
    capability = build_run_capability(report, [], "1.8.0")

    assert decision.allowed is False
    assert decision.code == expected
    assert capability["canRun"] is False
    assert capability["reasonCode"] == expected, "门禁与能力播报对同一份报告给出了不同原因码"


def test_run_gate_allows_healthy_environment() -> None:
    report = _report(None)
    assert evaluate_run_gate(report, "main", True).allowed is True
    assert build_run_capability(report, [], "1.8.0")["canRun"] is True


def test_blocked_task_is_gate_only() -> None:
    """单个任务被挡是门禁的职责；能力播报只报环境，并按任务列表交给页面灰掉。"""
    report = _report(None)
    decision = evaluate_run_gate(report, "branch-obstacle", False)
    capability = build_run_capability(report, ["branch-obstacle"], "1.8.0")

    assert decision.code == "TASK_NOT_RUNNABLE"
    assert decision.check == "task:branch-obstacle"
    assert capability["canRun"] is True
    assert capability["blockedTaskIds"] == ["branch-obstacle"]


# --- 3. 分层 -------------------------------------------------------------

# 每层不得导入的包。方向是「上层依赖下层」，反过来就是反向依赖。
LAYER_RULES: dict[str, tuple[str, ...]] = {
    "domain": ("service", "session", "tutor", "runner", "api"),
    "session": ("service", "tutor", "api"),
    "runner": ("service", "tutor", "api"),
}

# 已知的历史反向依赖。修好一条就从这里删一条：本文件会提示你删。
KNOWN_UPWARD_IMPORTS: set[tuple[str, str]] = {
    # domain 复用辅导层的动作词表与回放分析，属于「领域层反向依赖」，理想位置是 domain/vocabulary.py。
    ("backend.domain.practice", "backend.tutor.engine"),
    ("backend.domain.practice", "backend.tutor.replay"),
    # 会话层用辅导层的 Support 词表标记支持等级。
    ("backend.session.store", "backend.tutor.enums"),
}


def _backend_imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
    return {name for name in found if name == "backend" or name.startswith("backend.")}


def _upward_imports() -> set[tuple[str, str]]:
    violations: set[tuple[str, str]] = set()
    for path in sorted((ROOT / "backend").rglob("*.py")):
        module = ".".join(path.relative_to(ROOT).with_suffix("").parts)
        parts = module.split(".")
        if len(parts) < 2:
            continue
        forbidden = LAYER_RULES.get(parts[1], ())
        if not forbidden:
            continue
        for imported in _backend_imports(path):
            imported_parts = imported.split(".")
            if len(imported_parts) >= 2 and imported_parts[1] in forbidden:
                violations.add((module, imported))
    return violations


def test_no_new_upward_imports() -> None:
    added = _upward_imports() - KNOWN_UPWARD_IMPORTS
    assert added == set(), (
        "新增了反向依赖："
        + "、".join(f"{module} → {imported}" for module, imported in sorted(added))
        + "。下层模块不应导入上层；把共用的词表下沉，或把消费方搬到上层。"
    )


def test_known_upward_imports_still_exist() -> None:
    fixed = KNOWN_UPWARD_IMPORTS - _upward_imports()
    assert fixed == set(), (
        "这些反向依赖已经不在了，请从 KNOWN_UPWARD_IMPORTS 里删掉："
        + "、".join(f"{module} → {imported}" for module, imported in sorted(fixed))
    )
