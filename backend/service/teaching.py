"""教学增强编排（只读派生）：把摘要/结构/事实/回放收敛为 learning 附加数据。

任何异常一律 fail-open 返回 None，不阻塞运行与辅导主流程。
"""

from __future__ import annotations

from typing import Any

from backend.domain.program import (
    IF_KIND, TURN_KINDS, ProgramError, failing_structure_criteria, iter_blocks, program_roots,
    task_stage_elements, validate_program,
)
from backend.domain.practice import path_corners
from backend.infra.errors import ApiError
from backend.runner.protocol import MAX_EVENTS
from backend.service.program_digest import edit_digest
from backend.session.teaching_store import TeachingStore
from backend.tutor.diagnosis import build_facts, classify
from backend.tutor.enums import Outcome, Pattern, TraceQuality
from backend.tutor.replay import ReplayResult, analyze
from backend.tutor.square import inspect
from backend.tutor.rectangle import inspect_rectangle


def learning_key(context: dict[str, Any] | None, bundle, task_id: str) -> str | None:
    scope = (context or {}).get("scope") or {}
    if not scope:
        return None
    course_id = bundle.course["courseId"]
    if scope.get("contentVersion") not in (None, bundle.content_version):
        raise ApiError("COURSE_VERSION_UNSUPPORTED", message="课程内容有更新，请刷新课程再试。")
    if scope.get("taskId") not in (None, task_id) or scope.get("courseId") not in (None, course_id):
        raise ApiError("PROGRAM_SCHEMA_INVALID")
    if not scope.get("workspaceId") or not scope.get("contentVersion"):
        return None
    return TeachingStore.scope_key({**scope, "courseId": course_id, "taskId": task_id})


def validate_snapshot(program: dict[str, Any], bundle, task_id: str) -> None:
    validate_program(program, bundle.registry, expected_task_id=task_id)
    expected = {"courseId": bundle.course["courseId"], "version": bundle.course["version"], "taskId": task_id}
    if program["courseRef"] != expected:
        raise ProgramError("PROGRAM_SCHEMA_INVALID", "这组积木和当前课程对不上。")


def _action_cell(action: dict[str, Any]) -> tuple[Any, Any] | None:
    x, y = action.get("x"), action.get("y")
    if not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
        return None
    return (round(x), round(y))


def _element_cells(task: dict[str, Any], element_id: str) -> set[tuple[Any, Any]]:
    for element in task_stage_elements(task):
        if element.get("id") != element_id:
            continue
        if element.get("type") == "obstacle":
            return {
                (cell[0], cell[1]) for cell in element.get("cells") or []
                if isinstance(cell, list) and len(cell) == 2
            }
        at = element.get("at")
        return {(at[0], at[1])} if isinstance(at, list) and len(at) == 2 else set()
    return set()


def _label_cells(task: dict[str, Any], label: str) -> set[tuple[Any, Any]]:
    return {
        (element["at"][0], element["at"][1])
        for element in task_stage_elements(task)
        if element.get("type") == "marker" and element.get("kind") == label
        and isinstance(element.get("at"), list) and len(element["at"]) == 2
    }


def _check_matches(check: dict[str, Any], action: dict[str, Any], task: dict[str, Any]) -> bool:
    cell = _action_cell(action)
    if cell is None:
        return False
    if "atElement" in check:
        return cell in _element_cells(task, str(check["atElement"]))
    if "atKind" in check:
        return cell in _label_cells(task, str(check["atKind"]))
    return True


def _execution_causes(replay: ReplayResult, task: dict) -> list[dict[str, Any]]:
    """把执行条件的失败拆成两个维度：

    - `structure`：动作有没有放进指定容器、整轮次数对不对（写法，记教学目标）；
    - `timing`：动作有没有发生在指定的格子或标签上（行为，挡完成）。
    """
    causes: list[dict[str, Any]] = []
    for rule in task.get("executionCriteria", []):
        check = rule["check"]
        actions = [action for action in replay.actions if action["kind"] == check["kind"]]
        inside = [
            action for action in actions
            if check["inside"] in replay.ancestor_kinds.get(action["blockId"], set())
        ]
        placed = [action for action in inside if _check_matches(check, action, task)]
        repeated = bool(check.get("only")) and len(actions) != 1
        needs_timing = "atElement" in check or "atKind" in check
        timing_met = (
            not needs_timing
            or any(_check_matches(check, action, task) for action in actions)
        )
        structure_met = bool(inside) and not repeated
        anchor = placed or inside or actions
        block_id = anchor[0]["blockId"] if anchor else None
        # 动作一次都没执行时不判"放没放对容器"：那是行为问题，不是写法问题。
        if actions and not structure_met:
            causes.append({
                "code": rule.get("code"),
                "kind": check["kind"],
                "dimension": "structure",
                "reason": "repeated" if inside else "wrong_container",
                "blockId": block_id,
                "description": rule["description"],
            })
        if not timing_met:
            causes.append({
                "code": rule.get("code"),
                "kind": check["kind"],
                "dimension": "timing",
                "reason": "wrong_place" if actions else "missing",
                "blockId": block_id,
                "description": rule["description"],
            })
    return causes


def execution_causes(
    roots: list[dict[str, Any]], task: dict, result: dict
) -> list[dict[str, Any]] | None:
    """执行条件没满足的结构化原因。

    返回 `None` 表示轨迹不可核对：这不是"没原因"，而是判不了，调用方应按判不过处理。
    """
    if not task.get("executionCriteria") or result.get("status") != "completed":
        return []
    replay = analyze(
        roots, result.get("events"), result.get("objects"),
        max_actions=MAX_EVENTS, elements=task_stage_elements(task),
    )
    if not replay.replayable:
        return None
    return _execution_causes(replay, task)


def _trace_action_budget(task: dict[str, Any]) -> int:
    """回放要放得下这道题的动作：按目标路线的步数给预算，短题仍用 12。"""
    route = ((task.get("teaching") or {}).get("stageGoal") or {}).get("route") or []
    steps = 0
    if isinstance(route, list) and len(route) >= 2:
        steps = sum(
            abs(pair[1][0] - pair[0][0]) + abs(pair[1][1] - pair[0][1])
            for pair in zip(route, route[1:])
            if isinstance(pair[0], list) and isinstance(pair[1], list)
            and len(pair[0]) == 2 and len(pair[1]) == 2
        )
    return max(12, min(MAX_EVENTS, steps + 8))


PATH_MISMATCH_HINT = "沿着舞台上的目标路线画：起点、拐弯的位置和最后回到的格子都要对上。"


def path_failures(
    roots: list[dict[str, Any]], task: dict, result: dict
) -> list[str] | None:
    """路线判据：把回放拐点与 `stageGoal.route` 逐点比对。

    返回 `None` 表示轨迹不可核对（判不了，调用方按判不过处理）。
    """
    teaching = task.get("teaching") or {}
    if not teaching.get("pathCriteria") or result.get("status") != "completed":
        return []
    route = (teaching.get("stageGoal") or {}).get("route")
    expected = [
        [int(point[0]), int(point[1])]
        for point in route or []
        if isinstance(point, list) and len(point) == 2
    ]
    if len(expected) < 2:
        return []
    replay = analyze(
        roots, result.get("events"), result.get("objects"),
        max_actions=MAX_EVENTS, elements=task_stage_elements(task),
    )
    if not replay.replayable:
        return None
    observed = path_corners([
        {"point": [action["x"], action["y"]]} for action in replay.actions
    ])
    return [] if observed == expected else [PATH_MISMATCH_HINT]


def build_learning(
    *,
    program: dict[str, Any] | None,
    task: dict[str, Any],
    run_result: dict[str, Any] | None,
    structure: dict[str, Any] | None = None,
    max_actions: int | None = None,
) -> dict[str, Any] | None:
    try:
        result = run_result or {}
        status = str(result.get("status") or "") or None
        objects = result.get("objects") or []
        if max_actions is None:
            max_actions = _trace_action_budget(task)

        roots = program_roots(program, runnable_only=True) if program is not None else []
        report = structure if structure is not None else structure_facts(roots, task)
        replay = (
            analyze(
                roots, result.get("events") or [], objects,
                max_actions=max_actions, elements=task_stage_elements(task),
            )
            if status == "completed" else ReplayResult(TraceQuality.UNAVAILABLE.value)
        )
        teaching_structure = dict(report)
        teaching_structure["actual_steps"] = replay.steps if replay.quality == TraceQuality.VERIFIED else None
        if replay.quality != TraceQuality.VERIFIED or not report.get("simple_move_loop"):
            teaching_structure.update(repeat_times=None, steps_per_move=None)
        if replay.quality != TraceQuality.VERIFIED or not report.get("outside_move_id"):
            teaching_structure["outside_moves"] = 0
        facts = build_facts(
            run_status=status,
            program_valid=bool(program),
            objects=objects,
            task=task,
            structure=teaching_structure,
        )
        # 路线判据属于第一档证据：路线对不上、或轨迹判不了，都不能算「做到」。
        # 这步必须独立于 structureMet——否则「结构对、方向错」的镜像正方形会落成 goal_met，
        # 与 run.py 写进 failures 的路线失败自相矛盾。
        if status == "completed" and (task.get("teaching") or {}).get("pathCriteria"):
            path_missed = path_failures(roots, task, result)
            if path_missed is None or path_missed:
                facts.routeMet = False
        if facts.goalKind == "square" and facts.routeMet and not facts.structureMet:
            facts.routeMet = _verify_square_path(replay)
        pattern = classify(facts)
        goal_met = bool(result.get("success", facts.routeMet))
        outcome = _outcome(status, goal_met)
        actions = replay.actions
        if facts.goalKind == "distance" and report.get("simple_move_loop"):
            actions = [action for action in actions if action["round"] in (1, 2)]
        learning = {
            "outcome": outcome,
            "pattern": pattern,
            "facts": facts.as_dict(),
            "traceQuality": replay.quality,
            "replay": None
            if replay.quality != TraceQuality.VERIFIED.value or not actions
            else {
                "actions": actions,
                "rounds": replay.rounds,
                "hasMore": replay.has_more or len(actions) < len(replay.actions),
            },
        }
        if (facts.goalKind == "square" or task.get("programCriteria")
                or task.get("structureCriteria") or task.get("executionCriteria")):
            learning.update(routeMet=facts.routeMet, structureMet=facts.structureMet)
        return learning
    except Exception:  # noqa: BLE001 - 教学增强失败必须静默降级
        return None


def _outcome(status: str | None, route_met: bool | None) -> str:
    if status != "completed":
        return Outcome.RUN_INCOMPLETE.value
    return Outcome.GOAL_MET.value if route_met else Outcome.GOAL_MISSED.value


def _single_block_id(roots: list[dict[str, Any]], kinds: tuple[str, ...]) -> str | None:
    """整棵树里只有一块时才返回它的编号：锚点要唯一，多块就不指。"""
    matches = [
        node.get("blockId")
        for root in roots for node, _ in iter_blocks(root)
        if node.get("kind") in kinds
    ]
    return matches[0] if len(matches) == 1 else None


RECTANGLE_HINT = "两条边要分别放进两个重复积木，次数一个长一个短，四个角各转一个直角。"
SQUARE_HINT = "把前进和转弯放进同一个重复积木，重复几次就画几条边。"


def structure_facts(roots: list[dict[str, Any]], task: dict[str, Any]) -> dict[str, Any]:
    teaching = task.get("teaching") or {}
    square_task = "square_single_repeat" in task.get("programCriteria", [])
    rectangle_task = "rectangle_two_sides" in task.get("programCriteria", [])
    rules = task.get("structureCriteria") or []
    report = inspect(roots, teaching.get("suggestedStepsPerMove"))
    rectangle = inspect_rectangle(roots) if rectangle_task else None
    failed_rules = failing_structure_criteria(roots, rules)
    met_values: list[bool] = []
    structure_failures = [
        str(rule.get("description") or "再看看积木的摆放位置") for rule in failed_rules
    ]
    if square_task:
        met_values.append(report.structure_met)
        if not report.structure_met:
            # 题目自己写了「写法没达标」的话术就用它，别再退到通用句。
            structure_failures.append(
                (teaching.get("feedback") or {}).get("structureMissed") or SQUARE_HINT
            )
    if rectangle is not None:
        met_values.append(rectangle.structure_met)
        if not rectangle.structure_met:
            structure_failures.append(RECTANGLE_HINT)
    if rules:
        met_values.append(not failed_rules)
    patterns = [rule.get("pattern") for rule in failed_rules if isinstance(rule.get("pattern"), str)]
    return {
        "structure_met": all(met_values) if met_values else None,
        "structure_failures": structure_failures,
        "structure_pattern": patterns[0] if patterns else None,
        "simple_move_loop": report.simple_move_loop,
        "outside_moves": report.outside_moves,
        "repeat_times": report.repeat_times,
        "steps_per_move": report.steps_per_move,
        "loop_body_has_move": report.loop_body_has_move,
        "loop_id": report.loop_id or (rectangle.loop_id if rectangle is not None else None),
        "move_id": report.move_id,
        "outside_move_id": report.outside_move_id,
        "turn_id": _single_block_id(roots, TURN_KINDS),
        "if_id": _single_block_id(roots, (IF_KIND,)),
    }


def teaching_anchor(pattern: str, structure: dict[str, Any]) -> str | None:
    key = {
        Pattern.ACTION_OUTSIDE_LOOP: "outside_move_id",
        Pattern.LOOP_COUNT_MISMATCH: "loop_id",
        Pattern.MOVE_STEPS_MISMATCH: "move_id",
        Pattern.SQUARE_LOOP_STRUCTURE: "loop_id",
        Pattern.ROUTE_MISMATCH: "turn_id",
        Pattern.TURN_OFF_MARKER: "turn_id",
        Pattern.BRANCH_NOT_USED: "if_id",
    }.get(pattern)
    return structure.get(key) if key else None


def _verify_square_path(replay: ReplayResult) -> bool | None:
    if not replay.replayable or replay.has_more:
        return None
    edges = [action for action in replay.actions if action["kind"] == "motion.move"]
    if len(edges) != 4 or len({edge["steps"] for edge in edges}) != 1:
        return False
    headings = [edge["heading"] for edge in edges]
    angle = (headings[1] - headings[0]) % 360
    return angle in (90, 270) and headings == [(headings[0] + angle * i) % 360 for i in range(4)]


def edit_signatures(program: dict[str, Any], structure: dict[str, Any]) -> dict[str, tuple]:
    signatures = {}
    candidates = (
        ("repeat", structure["loop_id"], "times", structure["repeat_times"]),
        ("distance", structure["move_id"], "steps", structure["steps_per_move"]),
        ("placement", structure["outside_move_id"] or structure["move_id"], None, bool(structure["outside_move_id"])),
    )
    for name, block, parameter, value in candidates:
        if block and value is not None:
            if name == "placement" and not structure.get("simple_move_loop") and not structure.get("outside_move_id"):
                continue
            signatures[name] = (block, edit_digest(program, block, parameter), value)
    return signatures


def described_edit(before: dict[str, Any], after: dict[str, Any]) -> str | None:
    for key, text in (
        ("repeat", "这两次运行之间改了重复次数。"),
        ("distance", "这两次运行之间改了每次前进的步数。"),
        ("placement", "这两次运行之间调整了前进积木在循环中的位置。"),
    ):
        old, new = before.get(key), after.get(key)
        if old and new and old[:2] == new[:2] and old[2] != new[2]:
            return text
    return None
