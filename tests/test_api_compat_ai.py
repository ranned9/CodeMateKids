"""阶段 0 契约：DTO 可选字段、旧请求兼容、课程与辅导 Schema 增量。"""

from __future__ import annotations

import copy
import json
import shutil
from dataclasses import replace
from pathlib import Path

import pytest
from pydantic import ValidationError
from fastapi.testclient import TestClient

from backend.api.dto import (
    LearningContext,
    LearningScope,
    RunSubmitRequest,
)
from backend.app import create_app
from backend.service.course import validate_course
from tests.helpers import drain, simple_program, submit
from tests.helpers_schema import validate

ROOT = Path(__file__).resolve().parent.parent


def _json(relative: str) -> dict:
    return json.loads((ROOT / relative).read_text(encoding="utf-8"))


def _course() -> dict:
    return _json("content/demo-loop/course.json")


def _two_task_course() -> dict:
    course = copy.deepcopy(_course())
    course.pop("transferTaskId", None)
    course["tasks"] = course["tasks"][:2]
    for task in course["tasks"]:
        task.pop("teaching", None)
        task.pop("nextTaskId", None)
        # 没有舞台元素的任务不能留「如果」：判断积木无处可取。
        task["allowedBlockKinds"] = [
            kind for kind in task["allowedBlockKinds"] if not kind.startswith(("control.if", "control.else", "sense."))
        ]
    return course


def test_learning_context_is_optional_and_validates_identifiers() -> None:
    context = LearningContext(
        scope=LearningScope(contentVersion="1.2.1", taskId="main", workspaceId="ws-1"),
        seenHintIds=["h-1"],
        workspaceSource="task",
        runRequestId="run-1",
    )
    assert context.scope.workspaceId == "ws-1"
    with pytest.raises(ValidationError):
        LearningScope(workspaceId="bad workspace id")
    with pytest.raises(ValidationError):
        LearningScope(contentVersion="1.2")
    with pytest.raises(ValidationError):
        LearningScope(contentVersion="1.2.1", unexpected=True)
    with pytest.raises(ValidationError):
        LearningContext(seenHintIds=[f"h-{index}" for index in range(9)])


def test_run_and_hint_accept_optional_learning_context() -> None:
    context = {"scope": {"contentVersion": "1.2.1", "workspaceId": "ws-1"}}
    run = RunSubmitRequest(
        requestId="run-1",
        cancelToken="token-1",
        target={"language": "python", "version": "3.12"},
        program={"format": "codematekids.program"},
        courseRef={"courseId": "demo-loop", "version": 1},
        taskId="main",
        learningContext=context,
    )
    assert run.learningContext is not None


def test_old_summary_shape_unchanged(tmp_path, settings) -> None:
    course_dir = tmp_path / "legacy-course"
    shutil.copytree(ROOT / "content" / "demo-loop", course_dir)
    (course_dir / "course.json").write_text(json.dumps(_two_task_course(), ensure_ascii=False), encoding="utf-8")
    with TestClient(create_app(replace(settings, course_dir=course_dir))) as client:
        data = client.get("/api/v1/session/summary").json()["data"]
    assert "transfer" not in data
    for key in (
        "concepts",
        "completedTasks",
        "independentThings",
        "toVerify",
        "nextStep",
        "missing",
        "skippedTasks",
        "variantAvailable",
        "mainCompleted",
        "variantCompleted",
        "note",
        "taskCount",
    ):
        assert key in data


def test_old_run_request_allowed_without_learning_context(client) -> None:
    course = client.get("/api/v1/course/demo-loop").json()["data"]
    main = next(task for task in course["tasks"] if task["taskId"] == "main")
    body = {
        "protocolVersion": 1,
        "requestId": "run-ai-compat",
        "cancelToken": "token-ai-compat",
        "target": {"language": "python", "version": "3.12"},
        "program": main["initialProgram"],
        "courseRef": main["initialProgram"]["courseRef"],
        "taskId": "main",
        "mode": "demo",
    }
    response = client.post("/api/v1/runs", json=body)
    assert response.status_code == 200


def test_course_schema_accepts_legacy_two_task_pack() -> None:
    schema = _json("schemas/course.v1.json")
    legacy = _two_task_course()
    assert validate(legacy, schema) == []
    validate_course(legacy)
    legacy["tasks"][0]["nextTaskId"] = None
    validate_course(legacy)
    assert schema["properties"]["tasks"]["minItems"] == 2


def test_course_schema_rejects_unknown_teaching_values() -> None:
    schema = _json("schemas/course.v1.json")
    broken = copy.deepcopy(_course())
    broken["tasks"][0]["teaching"] = {"goalKind": "diagonal"}
    assert validate(broken, schema)

    broken = copy.deepcopy(_course())
    broken["tasks"][0]["programCriteria"] = ["unknown_criterion"]
    assert validate(broken, schema)

    broken = copy.deepcopy(_course())
    broken["tasks"][0]["nextTaskId"] = "main"
    assert validate(broken, schema) == [], "Schema 只校验类型，自引用由加载器校验"

    broken = copy.deepcopy(_course())
    broken["tasks"][0]["nextTaskId"] = 42
    assert validate(broken, schema)


def test_course_schema_accepts_current_pack() -> None:
    schema = _json("schemas/course.v1.json")
    assert validate(_course(), schema) == []


def test_course_schema_enforces_unique_items_and_length_limits() -> None:
    """helper 曾漏实现 uniqueItems/minLength/maxLength，这些坏数据过去会被断成通过。"""
    schema = _json("schemas/course.v1.json")

    duplicated = copy.deepcopy(_course())
    duplicated["tasks"][0]["teaching"]["knowledgePointIds"] = ["kp.loop", "kp.loop"]
    assert validate(duplicated, schema), "uniqueItems 必须拒绝重复的知识点"

    blank_title = copy.deepcopy(_course())
    blank_title["title"] = ""
    assert validate(blank_title, schema), "minLength 必须拒绝空标题"

    long_title = copy.deepcopy(_course())
    long_title["title"] = "超" * 21
    assert validate(long_title, schema), "maxLength 必须拒绝超长标题"


def test_legacy_example_content_pack_loads_and_runs(settings, tmp_path) -> None:
    pack = tmp_path / "legacy-example-pack"
    shutil.copytree(ROOT / "content" / "demo-loop", pack)
    course = _course()
    course["tasks"][1]["hintLadder"][2]["action"] = "partial_example"
    (pack / "course.json").write_text(json.dumps(course, ensure_ascii=False), encoding="utf-8")
    with TestClient(create_app(replace(settings, course_dir=pack))) as legacy:
        data = legacy.get("/api/v1/course/demo-loop").json()["data"]
        assert len(data["tasks"]) == 4
        assert all(task["enterable"] for task in data["tasks"])
        assert all(item["action"] != "partial_example" for task in data["tasks"] for item in task["hintLadder"])
        response = submit(legacy, simple_program("main"), "run-legacy-example")
        assert response.status_code == 200
        _, result = drain(legacy, "run-legacy-example")
        assert result["status"] == "completed"
