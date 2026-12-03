"""条件分支的运行、单步和输入校验。"""

import threading

import pytest

from backend.domain.program import ProgramError, validate_program
from backend.runner.supervisor import run_program
from tests.helpers import drain, node, program, submit


LIMITS = {"wallTimeMs": 3000, "memoryMb": 128, "maxOutputBytes": 16384, "maxRecursionDepth": 200}
CROSSING = {"id": "m-crossing", "type": "marker", "kind": "路口", "name": "路口", "at": [1, 0]}


def condition_at(label: str = "路口", block_id: str = "at") -> dict:
    return node(block_id, "sense.at_label", {"label": label})


@pytest.mark.parametrize("steps,heading", [(0, 270), (1, 90)])
@pytest.mark.parametrize("debug", [False, True])
def test_only_the_matching_branch_runs(steps, heading, debug):
    condition = node("if", "control.if", {"condition": condition_at()}, body=[
        node("left", "motion.turn_left", {"degrees": 90}),
    ])
    fallback = node("else", "control.else", {}, body=[node("right", "motion.turn_right", {"degrees": 90})])
    repeat = node("loop", "control.repeat", {"times": 1}, body=[condition, fallback, node("last", "motion.move", {})])
    entry = node("first", "motion.move", {}, nxt=repeat) if steps else repeat
    payload = program(node("start", "event.start", {}, nxt=entry))
    frames = []
    pending = None

    def on_frame(frame):
        nonlocal pending
        frames.append(frame)
        if frame.get("kind") == "block_enter":
            pending = frame["seq"]

    def advance():
        nonlocal pending
        seq, pending = pending, None
        return seq

    result = run_program(payload, LIMITS, "run-branch", threading.Event(), on_frame,
                         take_step=advance if debug else None,
                         stage={"elements": [CROSSING]})
    assert result["status"] == "completed", result["error"]
    stage = result["objects"][0]
    assert (stage["moves"], stage["heading"], stage["y"]) == (steps + 1, heading, 1 if steps else -1)
    branch_entries = [frame["blockId"] for frame in frames
                      if frame.get("kind") == "block_enter" and frame["blockId"] in {"if", "else", "left", "right"}]
    assert branch_entries == (["if", "left"] if steps else ["if", "else", "right"])


def test_else_needs_if_at_same_level():
    root = node("if", "control.if", {"condition": condition_at()},
                body=[node("else", "control.else", {})])
    validate_program(program(root), enforce_runnable=False)
    with pytest.raises(ProgramError) as error:
        validate_program(program(root))
    assert error.value.block_id == "else"


def test_if_needs_a_condition():
    root = node("if", "control.if", {})
    with pytest.raises(ProgramError) as error:
        validate_program(program(root))
    assert error.value.block_id == "if"
    assert "判断积木" in error.value.message


def test_if_rejects_a_number_condition():
    root = node("if", "control.if", {"condition": node("num", "value.number", {"value": 1})})
    with pytest.raises(ProgramError) as error:
        validate_program(program(root))
    assert error.value.block_id == "if"


def test_legacy_step_condition_is_rejected():
    root = node("if", "control.if", {"operator": ">=", "threshold": 3})
    with pytest.raises(ProgramError) as error:
        validate_program(program(root))
    assert error.value.code == "PROGRAM_MIGRATION_FAILED"
    assert "「如果」" in error.value.message
    assert error.value.block_id == "if"


@pytest.mark.parametrize("attempt", ["correct", "unguarded", "early", "never_taken", "extra_turn"])
def test_crossroad_lesson_checks_route_and_executed_condition(client, attempt):
    task_id = "branch-crossroad"
    body = client.get("/api/v1/course").json()["data"]
    task = next(task for task in body["tasks"] if task["taskId"] == task_id)
    payload = task["initialProgram"]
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

    request_id = f"run-crossroad-{attempt}"
    assert submit(client, payload, request_id).status_code == 200
    _, result = drain(client, request_id)
    assert result["status"] == "completed"
    # 结果做到就算完成；"用没用分支/多转了几下"是教学目标，不挡完成。
    expected_success = attempt in ("correct", "unguarded", "extra_turn")
    assert result["success"] is expected_success
    learning = result["learning"]
    assert learning["traceQuality"] == "verified"
    assert learning["structureMet"] is (attempt in ("correct", "early", "never_taken"))
    if attempt in ("correct", "unguarded", "extra_turn"):
        stage = result["objects"][0]
        assert (stage["x"], stage["y"], stage["heading"], stage["moves"]) == (3, 2, 90, 5)
        assert learning["routeMet"] is True
    if attempt == "unguarded":
        assert result["failures"] == []
        assert result["teachingNotes"] == [task["executionCriteria"][0]["description"]]
        assert learning["pattern"] == "branch_not_used"
    if attempt == "extra_turn":
        assert result["failures"] == []
        assert result["teachingNotes"] == [task["executionCriteria"][0]["description"]]
