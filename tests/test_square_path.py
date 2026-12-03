"""正方形路线判据：方向也要对上，镜像和放大都不是这道题的答案。"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from backend.infra.errors import ApiError
from backend.service.course import load_course, validate_course
from backend.service.teaching import PATH_MISMATCH_HINT, path_failures
from tests.helpers import drain, node, program, submit

ROOT = Path(__file__).resolve().parents[1]


def _square(turn_kind: str = "motion.turn_left", degrees: int = 90, steps: int | None = None) -> dict:
    inputs = {} if steps is None else {"steps": steps}
    return node(
        "start", "event.start", {}, nxt=node(
            "loop", "control.repeat", {"times": 4}, body=[
                node("move", "motion.move", inputs),
                node("turn", turn_kind, {"degrees": degrees}),
            ],
        ),
    )


def _run(client, root: dict, request_id: str) -> dict:
    payload = program(root, "transfer-square")
    assert submit(client, payload, request_id).status_code == 200
    _, result = drain(client, request_id)
    assert result is not None
    return result


def test_square_task_has_path_criteria(client) -> None:
    body = client.get("/api/v1/course").json()["data"]
    square = next(item for item in body["tasks"] if item["taskId"] == "transfer-square")
    assert square["teaching"]["pathCriteria"] is True
    assert square["teaching"]["stageGoal"]["route"] == [[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]


def test_intended_square_passes(client) -> None:
    result = _run(client, _square(), "run-square-path-ok")
    assert result["status"] == "completed"
    assert result["success"] is True, result["failures"]
    assert result["failures"] == []
    assert result["learning"]["structureMet"] is True


def test_mirrored_square_is_rejected(client) -> None:
    """逆时针画同样大的正方形：终点一样，但方向和目标路线相反。"""
    result = _run(client, _square("motion.turn_right", 90), "run-square-mirror")
    assert result["status"] == "completed"
    assert result["success"] is False
    assert result["failures"] == [PATH_MISMATCH_HINT]


def test_bigger_square_is_rejected(client) -> None:
    """旧作品里的 steps=2 画 2×2：路线对不上目标轮廓。"""
    result = _run(client, _square(steps=2), "run-square-big")
    assert result["status"] == "completed"
    assert result["success"] is False
    assert result["failures"] == [PATH_MISMATCH_HINT]


def test_unrolled_square_completes_with_a_note(client) -> None:
    """不用循环但路线对：算完成，写法记成教学目标。"""
    chain = None
    for index in range(4):
        turn = node(f"turn-{index}", "motion.turn_left", {"degrees": 90}, nxt=chain)
        chain = node(f"move-{index}", "motion.move", {}, nxt=turn)
    result = _run(client, node("start", "event.start", {}, nxt=chain), "run-square-unrolled")
    assert result["success"] is True
    assert result["learning"]["structureMet"] is False
    assert result["teachingNotes"]


def test_path_criteria_off_by_default(client) -> None:
    """其它任务没声明 pathCriteria：路线不影响判题。"""
    body = client.get("/api/v1/course").json()["data"]
    for task in body["tasks"]:
        if task["taskId"] != "transfer-square":
            assert "pathCriteria" not in task["teaching"] or not task["teaching"]["pathCriteria"]


def test_unverifiable_trace_cannot_pass(settings) -> None:
    """轨迹不可核对时判不了，返回 None（调用方按判不过处理）。"""
    task = load_course(settings).tasks["transfer-square"]
    assert path_failures([_square()], task, {"status": "completed", "objects": [], "events": []}) is None


def test_path_criteria_must_be_boolean() -> None:
    course = json.loads((ROOT / "content" / "demo-loop" / "course.json").read_text(encoding="utf-8"))
    broken = copy.deepcopy(course)
    square = next(item for item in broken["tasks"] if item["taskId"] == "transfer-square")
    square["teaching"]["pathCriteria"] = "yes"
    with pytest.raises(ApiError) as excinfo:
        validate_course(broken)
    assert excinfo.value.code == "COURSE_VERSION_UNSUPPORTED"
