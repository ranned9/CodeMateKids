"""执行条件的结构化错因：缺、放错容器、时机不对要说成不同的话。"""

from __future__ import annotations

from backend.service.course import load_course
from backend.service.teaching import teaching_anchor
from backend.tutor.classroom import linked_hint_levels
from tests.helpers import drain, node, program, submit


def condition_at(label: str = "路口", block_id: str = "at") -> dict:
    return node(block_id, "sense.at_label", {"label": label})


def _crossroad(client, attempt: str) -> dict:
    body = client.get("/api/v1/course").json()["data"]
    payload = next(item for item in body["tasks"] if item["taskId"] == "branch-crossroad")["initialProgram"]
    loop = payload["root"]["next"]
    turn = node("corner-turn", "motion.turn_left", {"degrees": 90})
    if attempt == "unguarded":
        loop["inputs"]["times"] = 3
        loop["next"] = {**turn, "next": node("after-corner", "control.repeat", {"times": 2}, body=[
            node("after-corner-move", "motion.move", {}),
        ])}
    else:
        label = {"early": "岔路", "never_taken": "终点"}.get(attempt, "路口")
        loop["body"].append(node("at-corner", "control.if", {"condition": condition_at(label, "corner-at")}, body=[turn]))
        if attempt == "extra_turn":
            loop["next"] = node(
                "extra-spin", "motion.turn_left", {"degrees": 180},
                nxt=node("extra-spin-back", "motion.turn_left", {"degrees": 180}),
            )
    request_id = f"run-cause-{attempt}"
    assert submit(client, payload, request_id).status_code == 200
    _, result = drain(client, request_id)
    assert result["status"] == "completed"
    return result


def test_correct_branch_run_stays_goal_met(client) -> None:
    result = _crossroad(client, "correct")
    assert result["success"] is True
    assert result["learning"]["pattern"] == "goal_met"


def test_turn_outside_the_branch_passes_but_keeps_a_note(client) -> None:
    """结果对了、只是没用「如果」：算完成，但记成教学目标没达成。"""
    result = _crossroad(client, "unguarded")
    assert result["success"] is True
    assert result["learning"]["pattern"] == "branch_not_used"
    assert result["teachingNotes"], "写法提示不能悄悄丢掉"
    assert result["learning"]["structureMet"] is False


def test_turn_at_the_wrong_place_still_blocks(client) -> None:
    result = _crossroad(client, "early")
    assert result["success"] is False
    assert result["failures"], "行为没做到要挡完成"
    assert result["learning"]["pattern"] == "turn_off_marker"


def test_extra_turns_pass_but_keep_a_note(client) -> None:
    """多转两下又转回来：终点没变，属于"不够省力"，不挡完成。"""
    result = _crossroad(client, "extra_turn")
    assert result["success"] is True
    assert result["teachingNotes"]
    assert result["learning"]["pattern"] == "turn_off_marker"


def test_move_outside_the_until_loop_passes_but_keeps_a_note(client) -> None:
    """写死步数绕到终点、没用「重复执行直到」：完成，但结构提示要给出。"""
    fixed = node(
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
    )
    payload = program(fixed, "branch-obstacle")
    assert submit(client, payload, "run-cause-obstacle").status_code == 200
    _, result = drain(client, "run-cause-obstacle")
    assert result["status"] == "completed"
    assert result["success"] is True
    assert result["teachingNotes"]
    assert result["learning"]["pattern"] == "action_outside_loop"


def test_linked_hint_levels_come_from_the_course(settings) -> None:
    task = load_course(settings).tasks["branch-crossroad"]
    assert linked_hint_levels(task, "branch_not_used") == [2, 3]
    assert linked_hint_levels(task, "turn_off_marker") == [1, 2]
    assert linked_hint_levels(task, "not_run") == [], "没登记的错因不限制提示等级"


def test_new_patterns_point_at_real_blocks() -> None:
    structure = {"turn_id": "t-1", "if_id": "if-1"}
    assert teaching_anchor("turn_off_marker", structure) == "t-1"
    assert teaching_anchor("branch_not_used", structure) == "if-1"
    assert teaching_anchor("turn_off_marker", {"turn_id": None, "if_id": "if-1"}) is None
