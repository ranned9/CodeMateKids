"""DV-AI-06：正方形结构判定（不含 success 门控）。"""

from __future__ import annotations

import pytest

from backend.tutor.square import inspect
from tests.helpers import node


def _square(times=4, steps=2, degrees=90, kind="motion.turn_left", body_extra=None) -> dict:
    body = [node("b-move", "motion.move", {"steps": steps}), node("b-turn", kind, {"degrees": degrees})]
    body.extend(body_extra or [])
    return node(
        "b-start",
        "event.start",
        {},
        nxt=node("b-repeat", "control.repeat", {"times": times}, body=body),
    )


def test_correct_loop_structure_met() -> None:
    report = inspect(_square())
    assert report.structure_met is True
    assert report.single_repeat is True
    assert report.repeat_times == 4
    assert report.steps_per_move == 2
    assert report.turn_degrees == 90
    assert report.outside_moves == 0


@pytest.mark.parametrize(("kind", "degrees", "normalized"), [
    ("motion.turn_left", 90, 90),
    ("motion.turn_right", 90, 270),
    ("motion.turn_left", 180, 180),
    ("motion.turn_left", 90.5, 90.5),
    ("motion.turn_right", 90.5, 269.5),
])
def test_turn_structure_uses_the_same_angle_as_the_stage(kind, degrees, normalized) -> None:
    """角度只记录，不再挡写法：转错了画不出正方形，路线判据会判红。"""
    report = inspect(_square(kind=kind, degrees=degrees))
    assert report.turn_degrees == normalized
    assert report.structure_met is True


def test_removing_turn_breaks_structure() -> None:
    root = node(
        "b-start",
        "event.start",
        {},
        nxt=node("b-repeat", "control.repeat", {"times": 4}, body=[node("b-move", "motion.move", {"steps": 2})]),
    )
    report = inspect(root)
    assert report.structure_met is False
    assert "loop_without_turn" in report.reasons


def test_four_handwritten_moves_are_not_structure_met() -> None:
    chain = None
    for index in range(4):
        chain = node(f"b-move-{index}", "motion.move", {"steps": 2}, nxt=chain)
        chain = node(f"b-turn-{index}", "motion.turn_left", {"degrees": 90}, nxt=chain)
    root = node("b-start", "event.start", {}, nxt=chain)
    report = inspect(root)
    assert report.structure_met is False
    assert "no_repeat" in report.reasons
    assert report.outside_moves == 8


def test_numeric_blocks_and_clockwise_turn_are_supported() -> None:
    root = node(
        "b-start",
        "event.start",
        {},
        nxt=node(
            "b-repeat",
            "control.repeat",
            {"times": node("b-times", "value.number", {"value": 4})},
            body=[
                node("b-move", "motion.move", {"steps": node("b-steps", "value.number", {"value": 2})}),
                node("b-turn", "motion.turn_right", {"degrees": 90}),
            ],
        ),
    )
    report = inspect(root)
    assert report.structure_met is True
    assert report.repeat_times == 4
    assert report.steps_per_move == 2
    assert report.turn_degrees == 270


def test_harmless_outside_actions_do_not_break_structure() -> None:
    root = node(
        "b-start",
        "event.start",
        {},
        nxt=node(
            "b-repeat",
            "control.repeat",
            {"times": 4},
            body=[
                node("b-move", "motion.move", {"steps": 2}),
                node("b-turn", "motion.turn_left", {"degrees": 90}),
            ],
        ),
    )
    root["next"]["next"] = node("b-say", "look.say", {"text": "你好"})
    report = inspect(root)
    assert report.outside_moves == 0
    assert report.structure_met is True


def test_move_outside_loop_does_not_take_the_loop_credit_away() -> None:
    """循环里确实是"一条边"就算用了循环；循环外多走一步会让路线错，由路线判据判红。"""
    root = _square()
    root["next"]["next"] = node("b-extra", "motion.move", {"steps": 2})
    report = inspect(root)
    assert report.outside_moves == 1
    assert report.structure_met is True


def test_loop_without_turn_is_not_structure_met() -> None:
    """重复体里只有前进、转弯在外面：画不出四点闭合，写法也不算用了循环。"""
    root = node(
        "b-start",
        "event.start",
        {},
        nxt=node(
            "b-repeat",
            "control.repeat",
            {"times": 2},
            body=[node("b-move", "motion.move", {"steps": 1})],
        ),
    )
    root["next"]["next"] = node("b-turn", "motion.turn_left", {"degrees": 90})
    report = inspect(root)
    assert report.structure_met is False
    assert "loop_without_turn" in report.reasons


def test_repeat_once_is_not_used_as_a_decoration() -> None:
    """`重复 1{…}` 只是把动作包了一层：次数不到 2，不算真的用了循环。"""
    body = []
    for index in range(4):
        body.append(node(f"b-move-{index}", "motion.move", {"steps": 1}))
        body.append(node(f"b-turn-{index}", "motion.turn_left", {"degrees": 90}))
    root = node(
        "b-start", "event.start", {},
        nxt=node("b-repeat", "control.repeat", {"times": 1}, body=body),
    )
    report = inspect(root)
    assert report.structure_met is False
    assert "loop_times_once" in report.reasons


def test_nested_loops_count_as_used_loop() -> None:
    """嵌套写法不再扣分：内层重复一条边、外层再重复一遍，算用了循环。"""
    inner = node(
        "b-inner", "control.repeat", {"times": 2},
        body=[node("b-move", "motion.move", {"steps": 2}), node("b-turn", "motion.turn_left", {"degrees": 90})],
    )
    root = node(
        "b-start", "event.start", {},
        nxt=node("b-outer", "control.repeat", {"times": 2}, body=[inner]),
    )
    report = inspect(root)
    assert report.structure_met is True


def test_extra_repeat_does_not_block_the_edge_loop() -> None:
    root = _square()
    root["next"]["next"] = node(
        "b-repeat-2",
        "control.repeat",
        {"times": 2},
        body=[node("b-move-2", "motion.move", {"steps": 1})],
    )
    report = inspect(root)
    assert report.structure_met is True
    assert report.single_repeat is False


def test_empty_program_is_not_structure_met() -> None:
    assert inspect(None).structure_met is False
    assert inspect(None).reasons == ["empty_program"]
