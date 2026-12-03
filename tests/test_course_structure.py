"""静态结构判据：只看程序树写法，不看运行结果。"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from backend.domain.program import evaluate_structure_criteria, iter_blocks
from backend.infra.errors import ApiError
from backend.service.course import load_course, validate_course
from tests.helpers import drain, node, program, submit

ROOT = Path(__file__).resolve().parents[1]


def _loop_move(times: int = 4) -> dict:
    return node(
        "b-start", "event.start", {},
        nxt=node("b-repeat", "control.repeat", {"times": times}, body=[node("b-move", "motion.move", {})]),
    )


def _straight_moves(count: int = 4) -> dict:
    current = node(f"b-move-{count}", "motion.move", {})
    for index in reversed(range(count - 1)):
        current = node(f"b-move-{index}", "motion.move", {}, nxt=current)
    return node("b-start", "event.start", {}, nxt=current)


RULE = {
    "code": "loop_wraps_move",
    "description": "把「向前走」放进重复积木里",
    "check": {"kind": "motion.move", "inside": "control.repeat", "only": True},
}


def test_iter_blocks_reports_ancestors() -> None:
    pairs = dict((item["blockId"], ancestors) for item, ancestors in iter_blocks(_loop_move()))
    assert pairs["b-repeat"] == frozenset()
    assert pairs["b-move"] == frozenset({"control.repeat"})


def test_structure_rule_requires_the_container() -> None:
    assert evaluate_structure_criteria([_loop_move()], [RULE]) == []
    assert evaluate_structure_criteria([_straight_moves()], [RULE]) == [RULE["description"]]


def test_structure_rule_only_counts_the_whole_tree() -> None:
    """循环里有一块前进、循环外还有一块：仍然算「没限定在一块积木里」。"""
    mixed = node(
        "b-start", "event.start", {},
        nxt=node(
            "b-repeat", "control.repeat", {"times": 3}, body=[node("b-inside", "motion.move", {})],
            nxt=node("b-outside", "motion.move", {}),
        ),
    )
    assert evaluate_structure_criteria([mixed], [RULE]) == [RULE["description"]]


def test_structure_rule_without_only_accepts_extra_blocks() -> None:
    balanced = node(
        "b-start", "event.start", {},
        nxt=node(
            "b-until", "control.repeat_until", {"condition": node("c", "sense.at_label", {})},
            body=[node("b-inside", "motion.move", {})],
            nxt=node("b-outside", "motion.move", {}),
        ),
    )
    rule = {"code": "c", "description": "d", "check": {"kind": "motion.move", "inside": "control.repeat_until"}}
    assert evaluate_structure_criteria([balanced], [rule]) == []


def test_empty_roots_fail_every_rule() -> None:
    assert evaluate_structure_criteria([], [RULE]) == [RULE["description"]]
    assert evaluate_structure_criteria([None], [RULE]) == [RULE["description"]]


def test_course_payload_exposes_structure_criteria(client) -> None:
    body = client.get("/api/v1/course").json()["data"]
    main = next(item for item in body["tasks"] if item["taskId"] == "main")
    assert main["structureCriteria"][0]["check"]["inside"] == "control.repeat"


def test_invalid_structure_rule_rejected(settings) -> None:
    course = json.loads((ROOT / "content" / "demo-loop" / "course.json").read_text(encoding="utf-8"))
    broken = copy.deepcopy(course)
    broken["tasks"][0]["structureCriteria"][0]["check"]["kind"] = "class"
    with pytest.raises(ApiError) as excinfo:
        validate_course(broken)
    assert excinfo.value.code == "COURSE_VERSION_UNSUPPORTED"
    assert load_course(settings).content_version


def test_straight_line_completes_but_keeps_the_structure_note(client) -> None:
    """四次直排前进能到第 4 格：算完成，但结构目标没达成，要给出提示。"""
    body = client.get("/api/v1/course").json()["data"]
    main = next(item for item in body["tasks"] if item["taskId"] == "main")
    description = main["structureCriteria"][0]["description"]
    flat = program(_straight_moves(4), "main")
    assert submit(client, flat, "run-structure-flat").status_code == 200
    _, result = drain(client, "run-structure-flat")
    assert result["status"] == "completed"
    assert result["objects"][0]["x"] == 4
    assert result["success"] is True, "结果对就算完成，写法问题不挡完成"
    assert result["failures"] == []
    assert description in result["teachingNotes"]
    assert result["learning"]["structureMet"] is False
    assert result["learning"]["pattern"] == "action_outside_loop"


def test_loop_program_still_passes_the_first_task(client) -> None:
    looped = program(_loop_move(4), "main")
    assert submit(client, looped, "run-structure-loop").status_code == 200
    _, result = drain(client, "run-structure-loop")
    assert result["status"] == "completed"
    assert result["success"] is True
    assert result["learning"]["structureMet"] is True
    assert result["learning"]["pattern"] == "goal_met"


def test_square_task_keeps_its_own_named_criterion(client) -> None:
    """命名判据不变：正方形仍然走 inspect()，结构失败给正方形话术。"""
    body = client.get("/api/v1/course").json()["data"]
    square = next(item for item in body["tasks"] if item["taskId"] == "transfer-square")
    assert square["programCriteria"] == ["square_single_repeat"]
    assert square["structureCriteria"] == []
