"""长方形结构判定：两条边分别用两个不同次数的重复，四角各转一个直角。

和正方形一样，这是"命名判据"而不是通用规则：长方形要求"两条边的步数不一样"，
用通用谓词表达不出"两个循环次数不同"，所以单独写一个只读检查器。

写法上认两种，摊平后是同一串「边 / 转」，因此共用一套规则：

- 平铺：`重复 a{前进} 转 重复 b{前进} 转 重复 a{前进} 转 重复 b{前进} 转`
- 嵌套：`重复 2{ 重复 a{前进} 转 重复 b{前进} 转 }`

嵌套是孩子把长方形看成"重复的半圈"时最自然的写法，积木也更少；早期版本把
"不能嵌套"写进了判据，结果提示语让孩子把两条边放进两个重复积木、判据又不认，
孩子照做也拿不到绿卡（见 docs/acceptance.md 第 35 节）。现在两种写法都算过。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from math import isfinite
from typing import Any

from backend.domain.program import (
    MOVE_KIND, REPEAT_KIND, TURN_KINDS, move_step_count, number_input_value, signed_turn_degrees,
)
from backend.runner.runtime_api import turn_heading

HARMLESS_KINDS = {"look.say", "text.print", "event.start"}

# 合法解摊平后正好 8 个记号（边、转各四个）。超过上限只可能是"边没写成一整条"。
MAX_TOKENS = 64

Token = tuple[str, int | float]


@dataclass
class RectangleReport:
    structure_met: bool = False
    lengths: tuple[int, ...] = ()
    loop_id: str | None = None
    turn_degrees: tuple[int | float, ...] = ()
    reasons: list[str] = field(default_factory=list)


class _Invalid(Exception):
    """摊平过程中就判不过：带上原因，外层直接记进 report。"""

    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


def _chain(node: dict[str, Any] | None, guard: int = 100) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    while isinstance(node, dict) and guard > 0:
        guard -= 1
        result.append(node)
        node = node.get("next")
    return result


def _whole_number(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not isfinite(value) or int(value) != value or value < 1:
        return None
    return int(value)


def _times(loop: dict[str, Any]) -> int:
    times = _whole_number(number_input_value((loop.get("inputs") or {}).get("times")))
    if times is None:
        raise _Invalid("edge_length")
    return times


def _steps(move: dict[str, Any]) -> int:
    steps = _whole_number(move_step_count(move))
    if steps is None:
        raise _Invalid("edge_length")
    return steps


def _turn_heading(turn: dict[str, Any]) -> int | float:
    kind = str(turn.get("kind") or "")
    amount = number_input_value((turn.get("inputs") or {}).get("degrees"))
    if isinstance(amount, bool) or not isinstance(amount, (int, float)) or not isfinite(amount):
        raise _Invalid("turn_degrees")
    return turn_heading(0, signed_turn_degrees(kind, amount))


def _expand(node: dict[str, Any] | None, budget: int) -> list[Token]:
    """按执行顺序摊平成「边 / 转」序列；重复体只有一条边时，重复次数直接算边长。"""
    tokens: list[Token] = []
    for item in _chain(node):
        kind = item.get("kind")
        if kind in HARMLESS_KINDS:
            continue
        if kind == REPEAT_KIND:
            times = _times(item)
            body = _expand_roots(item.get("body") or [], budget)
            if len(body) == 1 and body[0][0] == "edge":
                tokens.append(("edge", body[0][1] * times))
            else:
                # 先算长度再展开：嵌套多层的重复叠起来可以很大，别为判不过的程序分配内存。
                if len(tokens) + len(body) * times > budget:
                    raise _Invalid("program_too_long")
                tokens.extend(body * times)
        elif kind == MOVE_KIND:
            tokens.append(("edge", _steps(item)))
        elif kind in TURN_KINDS:
            tokens.append(("turn", _turn_heading(item)))
        else:
            # 判断、等待这类积木画不出边，位置和顺序都没法核对。
            raise _Invalid("unexpected_block")
        if len(tokens) > budget:
            raise _Invalid("program_too_long")
    return tokens


def _expand_roots(roots: list[dict[str, Any]], budget: int) -> list[Token]:
    tokens: list[Token] = []
    for entry in roots:
        tokens.extend(_expand(entry, budget))
        if len(tokens) > budget:
            raise _Invalid("program_too_long")
    return tokens


def inspect_rectangle(root: dict[str, Any] | list[dict[str, Any]] | None) -> RectangleReport:
    report = RectangleReport()
    roots = root if isinstance(root, list) else [root] if isinstance(root, dict) else []
    if not roots:
        report.reasons.append("empty_program")
        return report

    loops: list[dict[str, Any]] = []
    outside_moves = 0

    def walk(node: dict[str, Any] | None, depth: int = 0) -> None:
        nonlocal outside_moves
        for item in _chain(node):
            kind = item.get("kind")
            if kind == REPEAT_KIND:
                loops.append(item)
                for child in item.get("body") or []:
                    walk(child, depth + 1)
            elif kind == MOVE_KIND and depth == 0:
                outside_moves += 1

    for entry in roots:
        walk(entry)

    if len(loops) < 2:
        report.reasons.append("need_two_loops")
        return report
    if outside_moves:
        report.reasons.append("moves_outside_loop")
        return report

    try:
        tokens = _expand_roots(roots, MAX_TOKENS)
    except _Invalid as invalid:
        report.reasons.append(invalid.reason)
        return report

    # 顺序必须是「边、转」各四组：四条边各一个直角，且边与边之间不能多出动作。
    if [kind for kind, _ in tokens] != ["edge", "turn"] * 4:
        report.reasons.append("not_four_edges")
        return report

    edges = [value for kind, value in tokens if kind == "edge"]
    degrees = [value for kind, value in tokens if kind == "turn"]
    report.lengths = tuple(int(value) for value in edges)
    report.turn_degrees = tuple(degrees)
    # 锚点放在"直接装着前进"的那个重复上：嵌套写法要指到里面那条边，不是外层。
    report.loop_id = _move_loop_id(loops)
    if any(value not in (90, 270) for value in degrees):
        report.reasons.append("not_four_right_angles")
        return report
    if len(set(edges)) < 2:
        report.reasons.append("square_not_rectangle")
        return report
    # 长方形对边等长：a、b、a、b。别的顺序要么画不回起点，要么不是长方形。
    if edges[0] != edges[2] or edges[1] != edges[3]:
        report.reasons.append("not_alternating")
        return report
    report.structure_met = True
    return report


def _move_loop_id(loops: list[dict[str, Any]]) -> str | None:
    for loop in loops:
        for child in loop.get("body") or []:
            if isinstance(child, dict) and child.get("kind") == MOVE_KIND:
                return loop.get("blockId")
    return loops[0].get("blockId") if loops else None
