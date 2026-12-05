"""二次白名单：拒绝类/导入，错误优先级与 blockId 定位。"""

from __future__ import annotations

import ast
import threading

import pytest

from backend.domain.program import ProgramError, validate_program
from backend.runner import worker as worker_mod
from backend.runner.compiler import CompiledProgram, TARGET_FILENAME, compile_program
from backend.runner.policy import check_module, check_source
from tests.helpers import simple_program


def test_class_definition_rejected() -> None:
    violations = check_source("class Sneaky:\n    pass\n")
    assert violations
    assert violations[0].node_type == "ClassDef"


def test_import_and_from_import_rejected() -> None:
    assert check_source("import os\n")[0].node_type == "Import"
    assert check_source("from os import path\n")[0].node_type == "ImportFrom"


@pytest.mark.parametrize(
    ("source", "node_type"),
    [
        ("def f():\n    pass\n", "FunctionDef"),
        ("f = lambda x: x\n", "Lambda"),
        ("items = [i for i in range(3)]\n", "ListComp"),
        ("items = {i for i in range(3)}\n", "SetComp"),
        ("items = {i: i for i in range(3)}\n", "DictComp"),
        ("items = (i for i in range(3))\n", "GeneratorExp"),
        ("with print(1):\n    pass\n", "With"),
        ("try:\n    print(1)\nexcept Exception:\n    pass\n", "Try"),
    ],
)
def test_function_comprehension_and_handler_nodes_rejected(source: str, node_type: str) -> None:
    """函数、推导式、上下文管理与异常处理都不是积木课需要的语法，进沙箱前就拦掉。"""
    violations = check_source(source)
    assert violations
    assert violations[0].node_type == node_type


def test_while_loop_for_repeat_until_is_still_allowed() -> None:
    """「重复执行直到」编译成 while，白名单不能把它一起拒了。"""
    assert check_source("while not stage.front_obstacle():\n    stage.move(1)\n") == []


def test_dangerous_builtin_rejected() -> None:
    violations = check_source("exec('print(1)')\n")
    assert violations
    assert violations[0].node_type == "Call"


def test_compiled_loop_is_clean() -> None:
    compiled = compile_program(simple_program())
    assert compiled.source
    assert check_module(compiled.module, compiled.line_map) == []


@pytest.mark.parametrize(
    ("source", "node_type"),
    [
        ("stage.x = 99\n", "Assign"),
        ("stage.moves = 5\n", "Assign"),
        ("x = 1\n", "Assign"),
        ("x = 1\nx += 1\n", "AugAssign"),
        ("x: int = 1\n", "AnnAssign"),
        ("(y := 3)\n", "NamedExpr"),
    ],
)
def test_assignment_nodes_rejected(source: str, node_type: str) -> None:
    """编译器不产出赋值；放行赋值等于允许伪造 stage.x/stage.moves 这类判题字段。"""
    violations = check_source(source)
    assert any(item.node_type == node_type for item in violations), [item.node_type for item in violations]


def test_direct_stage_attribute_write_is_blocked_before_execution() -> None:
    """即便伪造编译产物，写 stage.x 也进不到 Worker。"""
    module = ast.parse("stage.x = 99\n", filename=TARGET_FILENAME)
    violations = check_module(module, {1: "b-forge"})
    assert [item.node_type for item in violations] == ["Assign"]
    assert violations[0].block_id == "b-forge"


def test_all_course_initial_programs_stay_policy_clean(settings) -> None:
    """课包里的四道初始画布都必须过白名单；新增赋值拦截后不能误伤正常作品。"""
    from backend.service.course import load_course

    bundle = load_course(settings)
    assert bundle.tasks
    for task_id, task in bundle.tasks.items():
        program = task.get("initialProgram")
        if not program:
            continue
        compiled = compile_program(program)
        assert check_module(compiled.module, compiled.line_map) == [], task_id


def test_violation_carries_block_id() -> None:
    module = ast.parse("class Sneaky:\n    pass\n", filename=TARGET_FILENAME)
    violations = check_module(module, {1: "b-evil"})
    assert violations[0].block_id == "b-evil"


@pytest.mark.parametrize(
    "source",
    ["class Sneaky:\n    pass\n", "def f():\n    pass\n", "f = lambda x: x\n", "stage.x = 99\n"],
)
def test_worker_blocks_fake_compiled_source(monkeypatch, source: str) -> None:
    fake = CompiledProgram(
        source=source,
        module=ast.parse(source, filename=TARGET_FILENAME),
        line_map={1: "b-evil"},
        block_lines={"b-evil": (1, 2)},
    )
    monkeypatch.setattr(worker_mod, "compile_program", lambda program, registry=None: fake)
    frame = {
        "type": "run",
        "protocolVersion": 1,
        "requestId": "run-policy",
        "program": simple_program(),
        "limits": {"wallTimeMs": 3000, "memoryMb": 128, "maxOutputBytes": 16384, "maxRecursionDepth": 200},
        "target": {"language": "python", "version": "3.12"},
    }
    result = worker_mod.execute(frame, threading.Event())
    assert result["status"] == "failed"
    assert result["error"]["code"] == "PYTHON_FEATURE_BLOCKED"
    assert result["error"]["blockId"] == "b-evil"


def test_validation_error_priority(monkeypatch) -> None:
    called = {"value": False}

    def should_not_run(program, registry=None):
        called["value"] = True
        raise AssertionError("策略校验不应在模型校验之前执行")

    monkeypatch.setattr(worker_mod, "compile_program", should_not_run)
    broken = simple_program()
    broken["root"]["next"]["inputs"]["times"] = "两个"
    frame = {
        "type": "run",
        "protocolVersion": 1,
        "requestId": "run-priority",
        "program": broken,
        "limits": {"wallTimeMs": 3000, "memoryMb": 128, "maxOutputBytes": 16384, "maxRecursionDepth": 200},
        "target": {"language": "python", "version": "3.12"},
    }
    result = worker_mod.execute(frame, threading.Event())
    assert result["status"] == "failed"
    assert result["error"]["code"] == "PROGRAM_SCHEMA_INVALID"
    assert called["value"] is False


def test_validate_program_raises_before_policy() -> None:
    broken = simple_program()
    broken["target"] = {"language": "python", "version": "3.11"}
    with pytest.raises(ProgramError) as exc:
        validate_program(broken)
    assert exc.value.code == "PYTHON_VERSION_MISMATCH"

def test_run_request_with_source_code_is_rejected(client) -> None:
    program = simple_program()
    program["sourceCode"] = "print('hello')"
    body = {
        "protocolVersion": 1,
        "requestId": "run-source-code",
        "cancelToken": "token-source",
        "target": {"language": "python", "version": "3.12"},
        "program": program,
        "courseRef": program["courseRef"],
        "taskId": "main",
        "mode": "demo",
    }
    response = client.post("/api/v1/runs", json=body)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "PROGRAM_SCHEMA_INVALID"
