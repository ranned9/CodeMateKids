"""循环课程的可用积木集合与内容版本。"""

from __future__ import annotations

import json
import re
from pathlib import Path

from backend.domain.blocks import load_blocks

ROOT = Path(__file__).resolve().parents[1]
COURSE_PATH = ROOT / "content" / "demo-loop" / "course.json"
LOOP_KINDS = {
    "event.start",
    "control.repeat",
    "control.repeat_until",
    "motion.move",
    "motion.turn_left",
    "motion.turn_right",
    "motion.face",
    "control.if",
    "control.else",
    "sense.front_obstacle",
    "sense.front_clear",
    "sense.at_label",
    "sense.not_at_label",
}
# 判断积木是标准工具，每道题都在积木箱里；任务之间的差别在舞台元素和判题，不在工具箱。
EXPECTED_KINDS = {
    "main": LOOP_KINDS,
    "transfer-square": LOOP_KINDS,
    "branch-crossroad": LOOP_KINDS,
    "branch-obstacle": LOOP_KINDS,
}


def course() -> dict:
    return json.loads(COURSE_PATH.read_text(encoding="utf-8"))


def tasks() -> list[dict]:
    return course()["tasks"]


def test_toolbox_has_branches_and_omits_display_and_calculation() -> None:
    for task in tasks():
        assert set(task["allowedBlockKinds"]) == EXPECTED_KINDS[task["taskId"]], task["taskId"]


def test_allowed_kinds_all_runnable() -> None:
    registry = load_blocks(ROOT / "schemas" / "blocks.v1.json")
    for task in tasks():
        for kind in task["allowedBlockKinds"]:
            definition = registry.get(kind)
            assert definition is not None, kind
            assert definition.runnable, kind


def test_content_version_incremented() -> None:
    value = course()["contentVersion"]
    assert re.match(r"^\d+\.\d+\.\d+$", value)
    parts = tuple(int(item) for item in value.split("."))
    assert parts > (1, 1, 0)


def test_value_blocks_definition_retained() -> None:
    registry = load_blocks(ROOT / "schemas" / "blocks.v1.json")
    number = registry.get("value.number")
    calc = registry.get("value.calc")
    assert number is not None and number.output_type == "expression"
    assert calc is not None and calc.output_type == "expression"
    assert {field["name"] for field in number.fields} == {"value"}
    assert {field["name"] for field in calc.fields} == {"left", "op", "right"}
