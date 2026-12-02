"""课程闭环：单主题、任务可用性、预测前置与成功标准。"""

from __future__ import annotations

from dataclasses import replace
import json
import shutil

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.domain.blocks import load_blocks
from backend.domain.program import evaluate_criteria, valid_stage_goal
from backend.service.course import _task_block_reason
from tests.helpers import ROOT, drain, simple_program, submit


def _valid_program(client) -> dict:
    course = client.get("/api/v1/course/demo-loop").json()["data"]
    main = next(task for task in course["tasks"] if task["taskId"] == "main")
    return main["initialProgram"]


def test_course_shape_and_single_theme(client) -> None:
    response = client.get("/api/v1/course/demo-loop")
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["course"]["courseId"] == "demo-loop"
    assert data["course"]["reviewStatus"] == "reviewed"
    assert 1 <= len(data["course"]["learningObjectives"]) <= 3
    assert [task["taskId"] for task in data["tasks"]] == ["main", "transfer-square", "branch-crossroad", "branch-obstacle"]
    assert data["tasks"][0]["nextTaskId"] == "transfer-square"
    assert data["tasks"][1]["nextTaskId"] == "branch-crossroad"
    assert all(task["enterable"] for task in data["tasks"])
    assert all(task["initialProgram"]["root"] is None for task in data["tasks"][:2])
    assert data["tasks"][2]["initialProgram"]["root"]["next"]["kind"] == "control.repeat"
    assert {theme["status"] for theme in data["otherThemes"]} == {"coming_soon"}


def test_unknown_course_rejected(client) -> None:
    response = client.get("/api/v1/course/condition")
    assert response.status_code == 409
    payload = response.json()
    assert payload["ok"] is False
    assert payload["error"]["code"] == "COURSE_VERSION_UNSUPPORTED"


def test_configured_pack_owns_course_identity_and_task_progression(settings, tmp_path) -> None:
    source = ROOT / "content" / "demo-loop"
    course = json.loads((source / "course.json").read_text(encoding="utf-8"))
    main, variant = course["tasks"][:2]
    course.update(courseId="my-course", tasks=[variant, main], transferTaskId="try-next")
    main.update(taskId="begin", nextTaskId="try-next")
    main.pop("variantTaskId")
    variant.update(taskId="try-next", variantOf="begin", nextTaskId=None)
    for task in course["tasks"]:
        task["initialProgram"]["courseRef"].update(courseId="my-course", taskId=task["taskId"])
    pack = tmp_path / "pack"
    pack.mkdir()
    (pack / "course.json").write_text(json.dumps(course, ensure_ascii=False), encoding="utf-8")
    (pack / "blocks.used.json").write_bytes((source / "blocks.used.json").read_bytes())
    with TestClient(create_app(replace(settings, course_dir=pack))) as other:
        report = other.get("/api/v1/startup/check").json()["data"]
        assert report["courseId"] == "my-course"
        data = other.get("/api/v1/course").json()["data"]
        assert other.get("/api/v1/course/my-course").json()["data"] == data
        assert other.get("/api/v1/course/demo-loop").status_code == 409
        assert data["entryTaskId"] == "begin"
        summary = other.get("/api/v1/session/summary").json()["data"]
        assert summary["nextTaskId"] == "begin"
        assert summary["transfer"]["title"] == variant["title"]

        attempt = simple_program("begin")
        attempt["courseRef"]["courseId"] = "my-course"
        attempt["root"]["next"]["inputs"]["times"] = 4
        assert submit(other, attempt, "alt-course-run").status_code == 200
        _, result = drain(other, "alt-course-run")
        assert result["success"] is True
        assert other.get("/api/v1/session/summary").json()["data"]["nextTaskId"] == "try-next"


def test_run_submits_without_session_history(client) -> None:
    program = _valid_program(client)
    body = {
        "protocolVersion": 1,
        "requestId": "run-no-history",
        "cancelToken": "token-1",
        "target": {"language": "python", "version": "3.12"},
        "program": program,
        "courseRef": program["courseRef"],
        "taskId": "main",
        "mode": "demo",
    }
    response = client.post("/api/v1/runs", json=body)
    assert response.status_code == 200
    frames, result = drain(client, "run-no-history")
    assert sum(name == "result" for name, _ in frames) == 1
    assert result["status"] == "completed"


def test_task_blocked_when_kind_not_registered() -> None:
    registry = load_blocks()
    task = {
        "allowedBlockKinds": ["motion.move", "future.block"],
        "initialProgram": {"root": None},
    }
    assert _task_block_reason(task, registry) == "这节课需要的积木暂不支持"


def test_success_criteria_evaluation() -> None:
    task = {
        "successCriteria": [
            {
                "code": "moves",
                "description": "角色一共向前走了 4 次",
                "check": {"object": "stage", "field": "moves", "op": "eq", "value": 4},
            }
        ]
    }
    okay, failures = evaluate_criteria(task, [{"id": "stage", "moves": 4}])
    assert okay is True
    assert failures == []
    bad, bad_failures = evaluate_criteria(task, [{"id": "stage", "moves": 2}])
    assert bad is False
    assert bad_failures


def test_stage_elements_are_validated() -> None:
    goal = {"scene": "grid", "route": [[0, 0], [1, 0], [1, 1]]}
    assert valid_stage_goal(goal) is True
    rock = {"id": "rock", "type": "obstacle", "name": "石头", "cells": [[2, 0]]}
    assert valid_stage_goal({**goal, "elements": [rock]}) is True
    # 障碍物压在目标路线上（哪怕只是中间某一格），这道题本身不成立。
    assert valid_stage_goal({**goal, "elements": [{**rock, "cells": [[1, 0]]}]}) is False
    # 起点不能被占。
    assert valid_stage_goal({**goal, "elements": [{**rock, "cells": [[0, 0]]}]}) is False
    # 两个元素占同一格。
    marker = {"id": "c1", "type": "marker", "kind": "路口", "name": "路口", "at": [2, 0]}
    assert valid_stage_goal({**goal, "elements": [rock, marker]}) is False
    # 标签名字只认封闭词表。
    assert valid_stage_goal({**goal, "elements": [{**marker, "kind": "商店"}]}) is False
    # id 必须唯一。
    assert valid_stage_goal({**goal, "elements": [marker, marker]}) is False
    # 未知字段不许混进来。
    assert valid_stage_goal({**goal, "elements": [{**marker, "look": "rock"}]}) is False
    # 标签可以立在路线的拐点上：那正是「在路口吗」要用的位置。
    corner = {**marker, "at": [1, 0]}
    assert valid_stage_goal({**goal, "elements": [corner]}) is True



def test_common_errors_and_hint_ladder_complete(client) -> None:
    data = client.get("/api/v1/course/demo-loop").json()["data"]
    for task in data["tasks"]:
        assert len(task["commonErrors"]) >= 2
        assert len(task["hintLadder"]) >= 3
        levels = [item["level"] for item in task["hintLadder"]]
        assert levels == sorted(levels)
        assert len(task["successCriteria"]) >= 1
