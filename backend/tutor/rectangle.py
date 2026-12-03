"""长方形结构判定：两条边分别用两个不同次数的重复，四角各转一个直角。

和正方形一样，这是"命名判据"而不是通用规则：长方形要求"两条边的步数不一样"，
用通用谓词表达不出"两个循环次数不同"，所以单独写一个只读检查器。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from math import isfinite
from typing import Any

from backend.domain.program import (
    MOVE_KIND, REPEAT_KIND, TURN_KINDS, number_input_value, signed_turn_degrees,
)
from backend.runner.runtime_api import turn_heading

HARMLESS_KINDS = {"look.say", "text.print", "event.start"}


@dataclass
class RectangleReport:
    structure_met: bool = False
    lengths: tuple[int, ...] = ()
    loop_id: str | None = None
    turn_degrees: tuple[int | float, ...] = ()
    reasons: list[str] = field(default_factory=list)


def _chain(node: dict[str, Any] | None, guard: int = 100) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    while isinstance(node, dict) and guard > 0:
        guard -= 1
        result.append(node)
        node = node.get("next")
    return result


def inspect_rectangle(root: dict[str, Any] | list[dict[str, Any]] | None) -> RectangleReport:
    report = RectangleReport()
    roots = root if isinstance(root, list) else [root] if isinstance(root, dict) else []
    if not roots:
        report.reasons.append("empty_program")
        return report

    loops: list[dict[str, Any]] = []
    turns: list[dict[str, Any]] = []
    outside_moves = 0
    nested = False

    def walk(node: dict[str, Any] | None, depth: int = 0) -> None:
        nonlocal outside_moves, nested
        for item in _chain(node):
            kind = item.get("kind")
            if kind == REPEAT_KIND:
                loops.append(item)
                if depth > 0:
                    nested = True
                for child in item.get("body") or []:
                    walk(child, depth + 1)
            elif kind == MOVE_KIND:
                if depth == 0:
                    outside_moves += 1
            elif kind in TURN_KINDS:
                turns.append(item)

    for entry in roots:
        walk(entry)

    if nested:
        report.reasons.append("nested_repeat")
    if outside_moves:
        report.reasons.append("moves_outside_loop")
    if len(loops) < 2:
        report.reasons.append("need_two_loops")
        return report

    lengths: list[int] = []
    for loop in loops:
        motions = [item for item in _chain_body(loop) if item.get("kind") not in HARMLESS_KINDS]
        if len(motions) != 1 or motions[0].get("kind") != MOVE_KIND:
            report.reasons.append("loop_body_not_edge")
            return report
        times = number_input_value((loop.get("inputs") or {}).get("times"))
        if not isinstance(times, (int, float)) or int(times) != times:
            report.reasons.append("edge_length")
            return report
        lengths.append(int(times))

    degrees: list[int | float] = []
    for turn in turns:
        amount = number_input_value((turn.get("inputs") or {}).get("degrees"))
        if type(amount) is not int and not (type(amount) is float and isfinite(amount)):
            report.reasons.append("turn_degrees")
            return report
        degrees.append(turn_heading(0, signed_turn_degrees(turn.get("kind"), amount)))

    report.lengths = tuple(lengths)
    report.turn_degrees = tuple(degrees)
    report.loop_id = loops[0].get("blockId")
    if len(turns) != 4 or any(value not in (90, 270) for value in degrees):
        report.reasons.append("not_four_right_angles")
        return report
    if len(set(lengths)) < 2:
        report.reasons.append("square_not_rectangle")
        return report
    report.structure_met = not (nested or outside_moves)
    return report


def _chain_body(loop: dict[str, Any]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for child in loop.get("body") or []:
        result.extend(_chain(child))
    return result
