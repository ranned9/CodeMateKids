"""正方形结构判定纯函数：只回答"有没有用循环表达一条边"，不接 success 门控。

写法门槛只有一条：存在一个重复积木，重复次数大于 1，循环体（含嵌套）里同时有
前进和转弯。角度、尺寸、方向、顺序、是否唯一循环都由舞台与路线判据负责（见
docs/acceptance.md 第 36 节）。`single_repeat`、`body_ok` 等字段仍保留，用来描述
"教科书形状"和给提示定位，不再决定 structure_met。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from math import isfinite
from typing import Any

from backend.domain.program import (
    FACE_KIND, MOVE_KIND, REPEAT_KIND, TURN_KINDS, move_step_count, signed_turn_degrees,
)
from backend.domain.program import number_input_value as _number
from backend.runner.runtime_api import turn_heading

HARMLESS_KINDS = {"look.say", "text.print", "event.start"}
TURN_LIKE = {*TURN_KINDS, FACE_KIND}


@dataclass
class SquareReport:
    structure_met: bool = False
    single_repeat: bool = False
    body_ok: bool = False
    edge_loop: bool = False
    outside_moves: int = 0
    repeat_times: int | None = None
    steps_per_move: int | None = None
    turn_degrees: int | float | None = None
    loop_id: str | None = None
    move_id: str | None = None
    outside_move_id: str | None = None
    loop_body_has_move: bool | None = None
    simple_move_loop: bool = False
    reasons: list[str] = field(default_factory=list)


def _chain(node: dict[str, Any] | None) -> list[dict[str, Any]]:
    result = []
    guard = 0
    while isinstance(node, dict) and guard < 100:
        guard += 1
        result.append(node)
        node = node.get("next")
    return result


def inspect(root: dict[str, Any] | list[dict[str, Any]] | None, suggested_steps_per_move: int | None = 2) -> SquareReport:
    report = SquareReport()
    roots = root if isinstance(root, list) else [root] if isinstance(root, dict) else []
    if not roots:
        report.reasons.append("empty_program")
        return report

    repeats: list[dict[str, Any]] = []
    outside_moves = 0
    outside_move_ids = []
    inside_move_ids = []
    nested_repeat = False

    def walk(node: dict[str, Any] | None, inside_repeat: bool = False) -> None:
        nonlocal outside_moves, nested_repeat
        for item in _chain(node):
            kind = item.get("kind")
            if kind == REPEAT_KIND:
                repeats.append(item)
                if inside_repeat:
                    nested_repeat = True
                for child in item.get("body") or []:
                    walk(child, True)
            elif kind in (MOVE_KIND, FACE_KIND, *TURN_KINDS):
                if not inside_repeat:
                    outside_moves += 1
                if kind == MOVE_KIND:
                    (inside_move_ids if inside_repeat else outside_move_ids).append(item.get("blockId"))

    for entry in roots:
        walk(entry)
    report.outside_moves = outside_moves
    report.outside_move_id = outside_move_ids[0] if len(outside_move_ids) == 1 else None
    report.loop_body_has_move = bool(inside_move_ids)
    report.single_repeat = len(repeats) == 1 and not nested_repeat

    if not repeats:
        report.reasons.append("no_repeat")
        return report

    loop = repeats[0]
    report.loop_id = loop.get("blockId") if report.single_repeat else None
    times = _number((loop.get("inputs") or {}).get("times"))
    report.repeat_times = int(times) if isinstance(times, (int, float)) else None
    body = _flat_body(loop)
    moves = [item for item in body if item.get("kind") == MOVE_KIND]
    turns = [item for item in body if item.get("kind") in TURN_KINDS]
    if len(moves) == 1:
        steps = move_step_count(moves[0])
        report.steps_per_move = int(steps) if isinstance(steps, (int, float)) else None
        report.move_id = moves[0].get("blockId")
    if len(turns) == 1:
        degrees = _number((turns[0].get("inputs") or {}).get("degrees"))
        if type(degrees) is int or (type(degrees) is float and isfinite(degrees)):
            report.turn_degrees = turn_heading(0, signed_turn_degrees(turns[0].get("kind"), degrees))

    motion = [item.get("kind") for item in body if item.get("kind") not in HARMLESS_KINDS]
    report.simple_move_loop = report.single_repeat and outside_moves == 0 and motion == [MOVE_KIND]
    report.body_ok = (
        len(moves) == 1
        and len(turns) == 1
        and report.steps_per_move is not None
        and (suggested_steps_per_move is None or report.steps_per_move == suggested_steps_per_move)
        and report.turn_degrees in (90, 270)
        and report.repeat_times == 4
        and len(motion) == 2
        and motion[0] == MOVE_KIND
        and motion[1] in TURN_KINDS
    )

    # 写法门槛只看「有没有在重复一条边」：重复次数大于 1，循环体里前进和转弯都有。
    # 角度、尺寸、顺序、是否嵌套、是否唯一循环都交给舞台与路线判，不在这里拦。
    report.edge_loop = any(_loop_expresses_edge(item) for item in repeats)
    report.structure_met = report.edge_loop
    if not report.edge_loop:
        report.reasons.append(_edge_loop_reason(repeats))
    return report


def _edge_loop_reason(repeats: list[dict[str, Any]]) -> str:
    """没达标时给一条具体原因：次数没到 2、循环里没有前进、或循环里没有转弯。"""
    if not any(_repeat_times(loop) > 1 for loop in repeats):
        return "loop_times_once"
    if not any(_repeat_times(loop) > 1 and MOVE_KIND in _loop_kinds(loop) for loop in repeats):
        return "loop_without_move"
    return "loop_without_turn"


def _repeat_times(loop: dict[str, Any]) -> int | float:
    times = _number((loop.get("inputs") or {}).get("times"))
    if isinstance(times, bool) or not isinstance(times, (int, float)):
        return 0
    return times


def _loop_kinds(loop: dict[str, Any]) -> set[str]:
    kinds: set[str] = set()
    for child in loop.get("body") or []:
        kinds |= _body_kinds(child)
    return kinds


def _body_kinds(node: dict[str, Any] | None) -> set[str]:
    kinds: set[str] = set()
    for item in _chain(node):
        kinds.add(str(item.get("kind")))
        for child in item.get("body") or []:
            kinds |= _body_kinds(child)
    return kinds


def _loop_expresses_edge(loop: dict[str, Any]) -> bool:
    """这条重复是否在「重复一条边」：次数大于 1，循环体（含嵌套）里前进和转弯都在。"""
    if _repeat_times(loop) <= 1:
        return False
    kinds = _loop_kinds(loop)
    return MOVE_KIND in kinds and bool(TURN_LIKE & kinds)


def _flat_body(loop: dict[str, Any]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for child in loop.get("body") or []:
        result.extend(_chain(child))
    return result
