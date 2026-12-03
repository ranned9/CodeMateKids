"""舞台元素：障碍物挡住前进、标签可以被判断；旧「如果」不能再打开。"""

from __future__ import annotations

import json
import threading

import pytest

from backend.domain.program import ProgramError, validate_program
from backend.runner.compiler import CompilationError, compile_program
from backend.runner.runtime_api import Stage, StageBlocked
from backend.runner.supervisor import run_program
from tests.helpers import drain, node, program, submit

LIMITS = {"wallTimeMs": 3000, "memoryMb": 128, "maxOutputBytes": 16384, "maxRecursionDepth": 200}
ROCK = {"id": "rock", "type": "obstacle", "name": "石头", "look": "rock", "cells": [[2, 0]]}
CROSSING = {"id": "crossing", "type": "marker", "kind": "路口", "name": "路口", "at": [3, 0]}


def run(root: dict, elements: list[dict], request_id: str = "run-elements") -> dict:
    return run_program(
        program(root), LIMITS, request_id, threading.Event(), lambda frame: None,
        stage={"elements": elements},
    )


def straight(times: int = 3) -> dict:
    return node("start", "event.start", {}, nxt=node(
        "loop", "control.repeat", {"times": times}, body=[node("move", "motion.move", {})],
    ))


def test_turtle_stops_when_it_hits_the_rock() -> None:
    result = run(straight(3), [ROCK])
    assert result["status"] == "failed", "撞上就结束这次运行"
    assert result["error"]["code"] == "PYTHON_RUNTIME_ERROR"
    assert "障碍物" in result["error"]["messageForChild"]
    stage = result["objects"][0]
    assert (stage["x"], stage["y"]) == (1, 0), "海龟停在石头前面那一格"
    assert stage["moves"] == 1
    assert stage["blocked"] == 1
    assert result["error"]["blockId"] == "move"


def test_stage_without_elements_never_blocks() -> None:
    stage = run(straight(3), [])["objects"][0]
    assert (stage["x"], stage["moves"], stage["blocked"]) == (3, 3, 0)


def test_front_obstacle_predicate() -> None:
    stage = Stage([ROCK])
    assert stage.front_obstacle() is False
    with pytest.raises(StageBlocked):
        stage.move(2)
    assert (stage.x, stage.blocked, stage.moves) == (1, 1, 1)
    assert stage.front_obstacle() is True


def test_at_label_predicate() -> None:
    stage = Stage([CROSSING])
    assert stage.at_label("路口") is False
    stage.move(3)
    assert stage.at_label("路口") is True
    assert stage.at_label("岔路") is False


def test_front_obstacle_needs_axis_aligned_heading() -> None:
    # 先转 45°，再看前面：没有唯一的前方格子，运行时应报错而不是猜一个答案。
    root = node("start", "event.start", {}, nxt=node(
        "turn", "motion.turn_left", {"degrees": 45}, nxt=node(
            "if", "control.if",
            {"condition": node("front", "sense.front_obstacle", {})},
            body=[node("say", "look.say", {"text": "前面有东西"})],
        ),
    ))
    result = run(root, [ROCK])
    assert result["status"] == "failed"
    assert result["error"]["code"] == "PYTHON_RUNTIME_ERROR"


def test_obstacle_lesson_solves_with_repeat_until(client) -> None:
    body = client.get("/api/v1/course").json()["data"]
    task = next(item for item in body["tasks"] if item["taskId"] == "branch-obstacle")
    assert task["teaching"]["stageGoal"]["elements"][0]["type"] == "obstacle"
    # 一直走到石头前面 → 左转绕上一格 → 右转 → 向右走到终点。
    solution = program(node(
        "s", "event.start", {}, nxt=node(
            "until", "control.repeat_until",
            {"condition": node("front", "sense.front_obstacle", {})},
            body=[node("m1", "motion.move", {})],
            nxt=node("left", "motion.turn_left", {"degrees": 90}, nxt=node(
                "m2", "motion.move", {}, nxt=node(
                    "right", "motion.turn_right", {"degrees": 90}, nxt=node(
                        "m3", "motion.move", {}, nxt=node(
                            "m4", "motion.move", {}, nxt=node("m5", "motion.move", {}),
                        ),
                    ),
                ),
            )),
        ),
    ), "branch-obstacle")
    assert submit(client, solution, "run-obstacle-lesson").status_code == 200
    _, result = drain(client, "run-obstacle-lesson")
    assert result["status"] == "completed"
    stage = result["objects"][0]
    assert (stage["x"], stage["y"], stage["heading"], stage["moves"], stage["blocked"]) == (5, 1, 0, 6, 0)
    assert result["success"] is True, result.get("failures")


def test_blocking_route_task_stops_on_the_first_hit(client) -> None:
    body = client.get("/api/v1/course").json()["data"]
    assert any(item["taskId"] == "branch-obstacle" for item in body["tasks"])
    straight_run = program(straight(5), "branch-obstacle")
    assert submit(client, straight_run, "run-obstacle-straight").status_code == 200
    _, result = drain(client, "run-obstacle-straight")
    assert result["status"] == "failed"
    assert "障碍物" in result["error"]["messageForChild"]
    stage = result["objects"][0]
    # 石头在第 3 格：走到第 2 格再往前就撞上，这次运行当场结束。
    assert (stage["x"], stage["blocked"]) == (2, 1)
    assert result["success"] is False


def test_reaching_the_end_without_the_loop_explains_why(client) -> None:
    """用写死的步数走到终点，但没用「重复执行直到」：判题不过，必须给出原因。"""
    body = client.get("/api/v1/course").json()["data"]
    task = next(item for item in body["tasks"] if item["taskId"] == "branch-obstacle")
    fixed_steps = program(node(
        "s", "event.start", {}, nxt=node(
            "m1", "motion.move", {}, nxt=node(
                "m2", "motion.move", {}, nxt=node(
                    "left", "motion.turn_left", {"degrees": 90}, nxt=node(
                        "m3", "motion.move", {}, nxt=node(
                            "right", "motion.turn_right", {"degrees": 90}, nxt=node(
                                "m4", "motion.move", {}, nxt=node(
                                    "m5", "motion.move", {}, nxt=node("m6", "motion.move", {}),
                                ),
                            ),
                        ),
                    ),
                ),
            ),
        ),
    ), "branch-obstacle")
    assert submit(client, fixed_steps, "run-obstacle-fixed").status_code == 200
    _, result = drain(client, "run-obstacle-fixed")
    assert result["status"] == "completed"
    stage = result["objects"][0]
    assert (stage["x"], stage["y"], stage["heading"], stage["moves"], stage["blocked"]) == (5, 1, 0, 6, 0)
    # 结果做到就算完成；"有没有用「重复执行直到」"改成教学目标提示。
    assert result["success"] is True
    assert result["failures"] == []
    assert result["teachingNotes"], "没用循环必须留下结构提示"
    assert "重复执行直到" in result["teachingNotes"][0]
    assert result["teachingNotes"][0] in task["executionCriteria"][0]["description"]


def test_negative_judgement_blocks() -> None:
    """判断积木有肯定和否定两种写法：前面不是障碍物 / 不在标签上。"""
    clear_root = node("s", "event.start", {}, nxt=node(
        "loop", "control.repeat", {"times": 2}, body=[node(
            "if", "control.if",
            {"condition": node("clear", "sense.front_clear", {})},
            body=[node("m", "motion.move", {})],
        )],
    ))
    compiled = compile_program(program(clear_root))
    assert "not stage.front_obstacle()" in compiled.source
    stage = run(clear_root, [ROCK])["objects"][0]
    # (0,0) 前面是空的走一步；(1,0) 前面是石头，条件不成立就不走，所以也没撞上。
    assert (stage["x"], stage["moves"], stage["blocked"]) == (1, 1, 0)

    not_label_root = node("s", "event.start", {}, nxt=node(
        "loop", "control.repeat", {"times": 5}, body=[node(
            "if", "control.if",
            {"condition": node("notat", "sense.not_at_label", {"label": "路口"})},
            body=[node("m", "motion.move", {})],
        )],
    ))
    assert 'not stage.at_label("路口")' in compile_program(program(not_label_root)).source
    stopped = run(not_label_root, [CROSSING])["objects"][0]
    assert (stopped["x"], stopped["moves"]) == (3, 3), "走到路口就不再往前走"


def until(condition: dict, body: list[dict] | None = None) -> dict:
    steps = [node("m", "motion.move", {})] if body is None else body
    return node(
        "s", "event.start", {}, nxt=node(
            "until", "control.repeat_until", {"condition": condition}, body=steps,
        ),
    )


def test_repeat_until_stops_before_the_obstacle() -> None:
    compiled = compile_program(program(until(node("front", "sense.front_obstacle", {}))))
    assert "while not stage.front_obstacle():" in compiled.source
    stage = run(until(node("front", "sense.front_obstacle", {})), [ROCK])["objects"][0]
    # 一直走到石头前面那一格，条件成立就退出，不会撞上。
    assert (stage["x"], stage["moves"], stage["blocked"]) == (1, 1, 0)


def test_repeat_until_stops_on_the_marker() -> None:
    root = until(node("at", "sense.at_label", {"label": "路口"}))
    stage = run(root, [CROSSING])["objects"][0]
    assert (stage["x"], stage["moves"]) == (3, 3)


def test_repeat_until_needs_a_condition_and_a_body() -> None:
    empty_condition = node("s", "event.start", {}, nxt=node(
        "until", "control.repeat_until", {}, body=[node("m", "motion.move", {})],
    ))
    with pytest.raises(ProgramError) as error:
        validate_program(program(empty_condition))
    assert error.value.block_id == "until"
    assert "重复执行直到" in error.value.message

    empty_body = until(node("front", "sense.front_obstacle", {}), body=[])
    with pytest.raises(CompilationError) as body_error:
        compile_program(program(empty_body))
    assert body_error.value.block_id == "until"
    assert "动作" in body_error.value.message


def test_legacy_if_cannot_be_opened(client) -> None:
    legacy = program(node("s", "event.start", {}, nxt=node(
        "if", "control.if", {"operator": "==", "threshold": 3},
        body=[node("left", "motion.turn_left", {"degrees": 90})],
    )))
    with pytest.raises(ProgramError) as error:
        validate_program(legacy)
    assert error.value.code == "PROGRAM_MIGRATION_FAILED"
    reply = client.post("/api/v1/projects/load", json={"fileText": json.dumps(legacy, ensure_ascii=False)})
    assert reply.status_code == 422
    payload = reply.json()
    assert payload["error"]["code"] == "PROGRAM_MIGRATION_FAILED"
    assert "「如果」" in payload["error"]["messageForChild"]
