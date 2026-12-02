"""转向与面向积木：注册表、程序校验、编译产物与运行时共用同一份角度约束。"""

from __future__ import annotations

import pytest

from backend.domain.blocks import load_blocks
from backend.domain.program import (
    FACE_KIND, MAX_FACE_DEGREES, MAX_TURN_DEGREES, TURN_KINDS, ProgramError, validate_program,
)
from backend.runner.compiler import compile_program
from backend.runner.runtime_api import Stage, make_globals
from tests.helpers import node, program

SUGGESTIONS = [30, 45, 60, 90, 120, 135, 150, 180]


def test_turn_blocks_share_one_limited_degrees_field() -> None:
    registry = load_blocks()
    assert TURN_KINDS == ("motion.turn_left", "motion.turn_right")
    assert registry.get("motion.turn") is None
    for kind in TURN_KINDS:
        definition = registry.get(kind)
        assert definition is not None and definition.runnable
        field = definition.field("degrees")
        assert field["range"] == {"min": 0, "max": MAX_TURN_DEGREES}
        assert field["suggestions"] == SUGGESTIONS
        assert field["defaultValue"] in SUGGESTIONS


@pytest.mark.parametrize(("kind", "heading"), [("motion.turn_left", 90), ("motion.turn_right", 270)])
def test_stage_turns_opposite_ways(kind, heading) -> None:
    stage = Stage()
    getattr(stage, kind.removeprefix("motion."))(90)
    assert stage.heading == heading


@pytest.mark.parametrize("degrees", [-1, 181, 360, float("nan"), float("inf"), "90", True])
def test_stage_rejects_degrees_outside_the_block_limit(degrees) -> None:
    with pytest.raises(ValueError):
        Stage().turn_left(degrees)


@pytest.mark.parametrize(("kind", "degrees"), [("motion.turn_left", 181), ("motion.turn_right", -1)])
def test_program_rejects_turns_over_180_or_negative(kind, degrees) -> None:
    root = node("b-start", "event.start", {}, nxt=node("b-turn", kind, {"degrees": degrees}))
    with pytest.raises(ProgramError) as error:
        validate_program(program(root))
    assert error.value.block_id == "b-turn"


def test_compiler_emits_one_stage_method_per_direction() -> None:
    root = node(
        "b-start",
        "event.start",
        {},
        nxt=node(
            "b-left",
            "motion.turn_left",
            {"degrees": 30},
            nxt=node("b-right", "motion.turn_right", {"degrees": 45}),
        ),
    )
    source = compile_program(program(root)).source
    assert "stage.turn_left(30)" in source
    assert "stage.turn_right(45)" in source


def test_face_block_covers_the_full_circle_from_the_right() -> None:
    definition = load_blocks().get(FACE_KIND)
    assert definition is not None and definition.runnable
    assert definition.display_name == "面向方向"
    field = definition.field("degrees")
    assert field["range"] == {"min": 0, "max": MAX_FACE_DEGREES}
    assert field["suggestions"] == [0, 90, 180, 270]
    assert field["defaultValue"] == 0


@pytest.mark.parametrize(("degrees", "heading"), [
    (0, 0), (90, 90), (180, 180), (270, 270), (360, 0), (22.5, 22.5),
])
def test_stage_face_sets_the_absolute_heading(degrees, heading) -> None:
    stage = Stage()
    stage.turn_left(45)
    stage.face(degrees)
    assert stage.heading == heading


@pytest.mark.parametrize("degrees", [-1, 361, float("nan"), float("inf"), "90", True])
def test_stage_face_rejects_directions_outside_the_block_limit(degrees) -> None:
    with pytest.raises(ValueError):
        Stage().face(degrees)


@pytest.mark.parametrize("degrees", [-1, 361])
def test_program_rejects_face_outside_0_to_360(degrees) -> None:
    root = node("b-start", "event.start", {}, nxt=node("b-face", FACE_KIND, {"degrees": degrees}))
    with pytest.raises(ProgramError) as error:
        validate_program(program(root))
    assert error.value.block_id == "b-face"


def test_face_then_move_walks_toward_the_faced_direction() -> None:
    root = node(
        "b-start",
        "event.start",
        {},
        nxt=node("b-face", FACE_KIND, {"degrees": 90}, nxt=node("b-move", "motion.move", {"steps": 2})),
    )
    compiled = compile_program(program(root))
    assert "stage.face(90)" in compiled.source
    stage = Stage()
    exec(compile(compiled.source, "<test>", "exec"), make_globals(stage, lambda *args: None))
    assert (stage.x, stage.y, stage.heading, stage.moves) == (0, 2, 90, 1)
