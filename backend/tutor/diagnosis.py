"""教学事实与错因判定：按固定优先级取首个匹配项，证据不足时返回 unknown。

判定顺序就是 `classify()` 里从上到下的返回顺序（首个命中即返回；`unknown` 出现两处：
一处是证据不足的早退，一处是兜底），别再在别处维护第二份清单：

1. `program_invalid`             程序不合法
2. `not_run`                     本轮没有运行结果
3. `run_incomplete`              运行中断（崩溃、熔断、未完成）
4. `unknown`                     运行完成但读不到动作步数，无法归因
5. `square_loop_structure`       正方形路线达标但结构不成立
6. 执行条件（`branch_not_used` / `turn_off_marker` / `action_outside_loop`）
7. 课包声明的结构错因（`structurePattern`）
8. `action_outside_loop`         走步题：动作全在循环外
9. `loop_count_mismatch` / `move_steps_mismatch`
10. `route_mismatch`              路线没走到目标路线（步数/容器/时机都没给出更具体原因）
11. `goal_met`                   路线与结构都成立
12. `unknown`                    其余情形

错因词表由 `tests/test_diagnosis.py` 的基线钉住（12 项）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from backend.domain.program import TURN_KINDS, evaluate_criteria
from backend.tutor.enums import Pattern


@dataclass
class Facts:
    runStatus: str | None = None
    programValid: bool = True
    targetSteps: int | None = None
    actualSteps: int | None = None
    moves: int | None = None
    repeatTimes: int | None = None
    stepsPerMove: int | None = None
    suggestedStepsPerMove: int | None = None
    goalKind: str = "distance"
    routeMet: bool | None = None
    structureMet: bool | None = None
    outsideMoves: int = 0
    loopBodyHasMove: bool | None = None
    structurePattern: str | None = None
    executionCauses: list[dict[str, Any]] = field(default_factory=list)
    extras: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "targetSteps": self.targetSteps,
            "actualSteps": self.actualSteps,
            "moves": self.moves,
            "repeatTimes": self.repeatTimes,
            "stepsPerMove": self.stepsPerMove,
            "goalKind": self.goalKind,
            "routeMet": self.routeMet,
            "structureMet": self.structureMet,
        }


def build_facts(
    *,
    run_status: str | None,
    program_valid: bool,
    objects: list[dict[str, Any]] | None,
    task: dict[str, Any],
    structure: dict[str, Any] | None = None,
) -> Facts:
    stage = next(
        (item for item in (objects or []) if isinstance(item, dict) and item.get("id") == "stage"),
        None,
    )
    target = _target_steps(task)
    moves = stage.get("moves") if isinstance(stage, dict) else None
    teaching = task.get("teaching") or {}
    goal_kind = str(teaching.get("goalKind") or "distance")
    report = structure or {}
    actual = report.get("actual_steps")
    repeat_times = report.get("repeat_times")
    steps_per_move = report.get("steps_per_move")
    suggested = teaching.get("suggestedStepsPerMove")
    route_met = None
    if run_status == "completed" and stage is not None:
        route_met, _ = evaluate_criteria(task, objects or [])
    return Facts(
        runStatus=run_status,
        programValid=program_valid,
        targetSteps=target,
        actualSteps=int(actual) if isinstance(actual, (int, float)) else None,
        moves=int(moves) if isinstance(moves, (int, float)) else None,
        repeatTimes=int(repeat_times) if isinstance(repeat_times, (int, float)) else None,
        stepsPerMove=int(steps_per_move) if isinstance(steps_per_move, (int, float)) else None,
        suggestedStepsPerMove=int(suggested) if isinstance(suggested, (int, float)) else None,
        goalKind=goal_kind,
        routeMet=route_met,
        structureMet=report.get("structure_met"),
        outsideMoves=int(report.get("outside_moves") or 0),
        loopBodyHasMove=report.get("loop_body_has_move"),
        structurePattern=report.get("structure_pattern"),
        executionCauses=list(report.get("execution_causes") or []),
    )


def classify(facts: Facts) -> str:
    """按模块 docstring 的顺序取第一个匹配的错因。"""
    if not facts.programValid:
        return Pattern.PROGRAM_INVALID.value
    if not facts.runStatus:
        return Pattern.NOT_RUN.value
    if facts.runStatus != "completed":
        return Pattern.RUN_INCOMPLETE.value
    if facts.actualSteps is None:
        return Pattern.UNKNOWN.value

    if facts.goalKind == "square" and facts.routeMet and facts.structureMet is False:
        return Pattern.SQUARE_LOOP_STRUCTURE.value

    # 执行条件没满足：原因比"步数差多少"更具体，先按它归因。
    if facts.executionCauses:
        reasons = {str(cause.get("reason")) for cause in facts.executionCauses}
        kinds = {str(cause.get("kind")) for cause in facts.executionCauses}
        turns = bool(kinds & set(TURN_KINDS))
        if "wrong_container" in reasons:
            return Pattern.BRANCH_NOT_USED.value if turns else Pattern.ACTION_OUTSIDE_LOOP.value
        if turns:
            return Pattern.TURN_OFF_MARKER.value
        return Pattern.ACTION_OUTSIDE_LOOP.value

    # 目标到了但结构没成立：由课包在结构条件上声明的错因决定教法。
    if facts.structureMet is False and facts.routeMet and facts.structurePattern:
        return facts.structurePattern

    # 动作全在循环外，不管走几格都是同一个教法：把它挪进重复积木。
    if (
        facts.goalKind == "distance" and facts.routeMet and facts.structureMet is False
        and facts.outsideMoves >= 1 and facts.loopBodyHasMove is False
    ):
        return Pattern.ACTION_OUTSIDE_LOOP.value

    if facts.goalKind == "distance" and facts.targetSteps is not None and facts.actualSteps != facts.targetSteps:
        if facts.outsideMoves >= 1 and facts.loopBodyHasMove is False:
            return Pattern.ACTION_OUTSIDE_LOOP.value
        suggested = facts.suggestedStepsPerMove
        if facts.repeatTimes is not None and suggested:
            current_steps = facts.stepsPerMove
            if suggested == 1 and current_steps and facts.targetSteps % current_steps == 0:
                return Pattern.LOOP_COUNT_MISMATCH.value
            expected_rounds = facts.targetSteps / suggested
            if facts.repeatTimes != expected_rounds:
                if facts.stepsPerMove == suggested:
                    return Pattern.LOOP_COUNT_MISMATCH.value
            elif facts.stepsPerMove is not None and facts.stepsPerMove != suggested:
                return Pattern.MOVE_STEPS_MISMATCH.value


    # 路线没走到目标路线：步数、容器与时机都排除了更具体的原因后，按“路线不符”归因。
    if facts.routeMet is False:
        return Pattern.ROUTE_MISMATCH.value

    if facts.routeMet and facts.structureMet is not False:
        return Pattern.GOAL_MET.value
    return Pattern.UNKNOWN.value


def _target_steps(task: dict[str, Any]) -> int | None:
    """目标一共走几步：优先看路线长度，没有路线时退回前进次数目标。

    每个「向前走」默认走一格，所以「前进几次」和「走几格」在常规题里是同一个数。
    """
    route = ((task.get("teaching") or {}).get("stageGoal") or {}).get("route") or []
    if len(route) >= 2:
        total = sum(abs(b[0] - a[0]) + abs(b[1] - a[1]) for a, b in zip(route, route[1:]))
        if total:
            return total
    values = set()
    for item in task.get("successCriteria") or []:
        check = item.get("check") or {}
        if check.get("object") == "stage" and check.get("field") == "moves":
            if check.get("op") != "eq":
                return None
            value = check.get("value")
            if not isinstance(value, (int, float)):
                return None
            values.add(int(value))
    if len(values) == 1:
        return values.pop()
    return None
