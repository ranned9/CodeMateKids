"""临时练习验题流水线：结构校验、真跑参考解、反推判题、意图一致性、变异体、错因终审。

模型给出的“参考解”不是权威，只是待验证的候选：
判题条件从它的真实终态反推，再用自动派生的错误程序反向检验这道题能不能区分对错。
派生错解不仅要被判不过，还要能被归因到唯一主错因与真实存在的锚点积木，海龟老师才接得上。
任一步不通过，这道题就不进课堂。
"""

from __future__ import annotations

import threading
import time
from copy import deepcopy
from typing import Any, Callable

from backend.domain.practice import (
    derive_criteria,
    path_corners,
    stage_snapshot,
    trace_expectation,
)
from backend.domain.program import (
    MARKER_KINDS, TURN_KINDS, ProgramError, evaluate_criteria, program_roots, task_stage_elements,
    validate_program,
)
from backend.runner.supervisor import run_program
from backend.service.teaching import build_learning, structure_facts, teaching_anchor

VERIFY_LIMITS = {"wallTimeMs": 1200, "memoryMb": 64, "maxOutputBytes": 8192, "maxRecursionDepth": 60}
DEFAULT_BUDGET_S = 12.0
MAX_MUTANTS = 5
# 判不过却被判成“达到了”：与反向证伪自相矛盾，一定是题目或判题口径错了。
CONTRADICTORY_PATTERN = "goal_met"
UNATTRIBUTED_PATTERN = "unknown"


class VerifyBudgetExceeded(RuntimeError):
    pass


def _noop(_: dict[str, Any]) -> None:
    return None


def _run(
    program: dict[str, Any],
    runner: Callable[..., dict[str, Any]],
    tag: str,
    elements: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return runner(
        program, dict(VERIFY_LIMITS), f"verify-{tag}", threading.Event(), _noop,
        stage={"elements": elements or []},
    )


def _nodes(root: dict[str, Any] | None) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []

    def walk(node: Any) -> None:
        while isinstance(node, dict):
            found.append(node)
            for child in node.get("body") or []:
                walk(child)
            for value in (node.get("inputs") or {}).values():
                if isinstance(value, dict):
                    walk(value)
            node = node.get("next")

    walk(root)
    return found


def _program_block_ids(program: dict[str, Any]) -> set[str]:
    """程序里真实存在的积木 ID：锚点必须落在这些 ID 上，前端才定位得到。"""
    ids: set[str] = set()
    for root in program_roots(program, runnable_only=True):
        ids.update(str(node.get("blockId")) for node in _nodes(root) if node.get("blockId"))
    return ids


def _mutant_diagnosis(
    task: dict[str, Any], program: dict[str, Any], result: dict[str, Any]
) -> tuple[str | None, str | None, bool]:
    """变异体被判不过时实际得到的错因、锚点，以及轨迹是否可核对。"""
    roots = program_roots(program, runnable_only=True)
    structure = structure_facts(roots, task)
    learning = build_learning(program=program, task=task, run_result=result, structure=structure)
    if not isinstance(learning, dict):
        return None, None, False
    pattern = learning.get("pattern")
    anchor = teaching_anchor(str(pattern), structure) if pattern else None
    if not anchor:
        anchor = (result.get("error") or {}).get("blockId")
    return pattern, anchor, learning.get("traceQuality") == "verified"


def _attribution(
    task: dict[str, Any],
    program: dict[str, Any],
    result: dict[str, Any],
    *,
    structure_only: bool = False,
) -> tuple[str | None, str]:
    """错因终审：(失败原因, 说明)；原因为 None 表示通过。

    判不过的错解必须能归因到唯一主错因，且锚点是程序里真实存在的积木，海龟老师才接得上。
    只有写法不达标的错解在错因词表里没有独立项，这一条不据此否掉整道题；
    但轨迹本身不可核对时仍算归因失败——那时连事实都拿不到。
    """
    pattern, anchor, verified = _mutant_diagnosis(task, program, result)
    if not pattern:
        return "diagnosis_unavailable", "学习结论为空"
    if str(pattern) == CONTRADICTORY_PATTERN:
        return "diagnosis_goal_met", "判不过却归因到 goal_met"
    if str(pattern) == UNATTRIBUTED_PATTERN and not (structure_only and verified):
        return "diagnosis_unknown", "有证据但归不到具体错因"
    if anchor and anchor not in _program_block_ids(program):
        return "anchor_not_in_program", str(anchor)
    if str(pattern) == UNATTRIBUTED_PATTERN:
        return None, "写法独有缺陷，错因词表无对应项"
    return None, "主错因与锚点一致"


def _verdict(
    task: dict[str, Any],
    criteria: list[dict[str, Any]],
    program: dict[str, Any],
    result: dict[str, Any],
    expected: dict[str, Any],
) -> dict[str, Any]:
    """路线（舞台终态）+ 结构（动作序列、容器、循环轮数）两条独立结论。"""
    stage = stage_snapshot(result)
    criteria_ok, _ = evaluate_criteria({"successCriteria": criteria}, result.get("objects") or [])
    route_met = result.get("status") == "completed" and stage is not None and bool(criteria_ok)
    observed = trace_expectation(program, result, task)
    structure_met = bool(
        observed
        and observed["rounds"] == expected["rounds"]
        and [(item["kind"], item["containers"]) for item in observed["actions"]]
        == [(item["kind"], item["containers"]) for item in expected["actions"]]
    )
    return {"routeMet": route_met, "structureMet": structure_met, "stage": stage}


def _mutants(task: dict[str, Any], reference: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """派生“典型错误写法”；每个都必须被判不过，否则说明这道题判不出对错。"""
    nodes = _nodes(reference.get("root"))
    variants: list[tuple[str, dict[str, Any]]] = []

    repeat = next((node for node in nodes if node.get("kind") == "control.repeat"), None)
    if repeat is not None:
        times = (repeat.get("inputs") or {}).get("times")
        if type(times) is int:
            mutated = deepcopy(reference)
            target = next(node for node in _nodes(mutated["root"]) if node.get("blockId") == repeat.get("blockId"))
            target.setdefault("inputs", {})["times"] = times - 1 if times > 1 else times + 1
            variants.append(("重复次数 -1", mutated))

    condition = next((node for node in nodes if node.get("kind") == "control.if"), None)
    if condition is not None:
        inputs = condition.get("inputs") or {}
        boolean = inputs.get("condition")
        if isinstance(boolean, dict) and boolean.get("kind") == "sense.at_label":
            current = (boolean.get("inputs") or {}).get("label")
            another = next((item for item in MARKER_KINDS if item != current), None)
            if another:
                mutated = deepcopy(reference)
                target = next(node for node in _nodes(mutated["root"]) if node.get("blockId") == condition.get("blockId"))
                nested = (target.get("inputs") or {}).get("condition")
                if isinstance(nested, dict):
                    nested.setdefault("inputs", {})["label"] = another
                variants.append(("条件换一个地方", mutated))
        body = condition.get("body") or []
        first = body[0] if body else None
        if isinstance(first, dict) and first.get("kind") in TURN_KINDS:
            mutated = deepcopy(reference)
            target = next(node for node in _nodes(mutated["root"]) if node.get("blockId") == condition.get("blockId"))
            turn = (target.get("body") or [None])[0]
            if isinstance(turn, dict):
                target["body"] = []
                turn["next"] = target.get("next")
                target["next"] = turn
                variants.append(("把转弯移出「如果」", mutated))

    if len(variants) < 1 or len(nodes) > 1:
        mutated = deepcopy(reference)
        roots = _nodes(mutated.get("root"))
        for node in roots:
            if node.get("next") is not None:
                node["next"] = None
                variants.append(("少做最后一个动作", mutated))
                break
    return variants[:MAX_MUTANTS]


def verify(
    task: dict[str, Any],
    reference_program: dict[str, Any],
    *,
    registry,
    budget_s: float = DEFAULT_BUDGET_S,
    runner: Callable[..., dict[str, Any]] = run_program,
    clock: Callable[[], float] = time.monotonic,
) -> dict[str, Any]:
    started = clock()
    deadline = started + budget_s
    steps: list[dict[str, Any]] = []
    runs = {"count": 0}

    def fail(reason: str, detail: str = "") -> dict[str, Any]:
        return {
            "ok": False, "reason": reason, "steps": steps,
            "elapsedMs": int((clock() - started) * 1000), "runs": runs["count"],
            "detail": detail,
        }

    def execute(program: dict[str, Any], tag: str) -> dict[str, Any]:
        if clock() > deadline:
            raise VerifyBudgetExceeded(tag)
        runs["count"] += 1
        return _run(program, runner, tag, task_stage_elements(task))

    try:
        validate_program(reference_program, registry, expected_task_id=task["taskId"])
    except ProgramError as exc:
        steps.append({"name": "结构校验", "ok": False, "detail": exc.code})
        return fail("reference_invalid", exc.code)
    steps.append({"name": "结构校验", "ok": True, "detail": "通过"})

    try:
        reference_run = execute(reference_program, "ref")
    except Exception as exc:  # noqa: BLE001 - 验题失败一律不发布
        steps.append({"name": "参考解运行", "ok": False, "detail": type(exc).__name__})
        return fail("reference_run_failed", type(exc).__name__)
    if reference_run.get("status") != "completed":
        steps.append({"name": "参考解运行", "ok": False, "detail": str(reference_run.get("status"))})
        return fail("reference_not_completed", str(reference_run.get("status")))
    steps.append({"name": "参考解运行", "ok": True, "detail": "completed"})

    stage = stage_snapshot(reference_run)
    route = (task.get("teaching") or {}).get("stageGoal", {}).get("route")
    family = (task.get("practice") or {}).get("family")
    criteria = derive_criteria(task["taskId"], stage or {}, route, family)
    if not criteria:
        steps.append({"name": "反推判题", "ok": False, "detail": "没有读到舞台终态"})
        return fail("stage_missing")
    steps.append({"name": "反推判题", "ok": True, "detail": f"{len(criteria)} 条舞台条件"})

    expected = trace_expectation(reference_program, reference_run, task)
    if expected is None:
        steps.append({"name": "动作回放", "ok": False, "detail": "回放不可用"})
        return fail("trace_unavailable")
    steps.append({"name": "动作回放", "ok": True, "detail": f"{len(expected['actions'])} 个动作"})

    declared = (task.get("teaching") or {}).get("stageGoal", {}).get("route")
    observed_route = path_corners(expected["actions"])
    if [list(point) for point in declared] != observed_route:
        steps.append({"name": "意图一致性", "ok": False, "detail": f"{declared} != {observed_route}"})
        return fail("intent_mismatch", f"{declared} != {observed_route}")
    steps.append({"name": "意图一致性", "ok": True, "detail": str(observed_route)})

    self_verdict = _verdict(task, criteria, reference_program, reference_run, expected)
    if not (self_verdict["routeMet"] and self_verdict["structureMet"]):
        steps.append({"name": "参考解自检", "ok": False, "detail": str(self_verdict)})
        return fail("self_check_failed")
    steps.append({"name": "参考解自检", "ok": True, "detail": "路线与结构都成立"})

    candidates = _mutants(task, reference_program)
    if not candidates:
        steps.append({"name": "变异体", "ok": False, "detail": "没有可派生的错误写法"})
        return fail("no_mutants")
    # 判题条件要等验题通过才写进 task，这里先给归因用一份带条件的视图。
    judge_task = {**task, "successCriteria": criteria}
    checked = 0
    for name, mutated in candidates:
        try:
            validate_program(mutated, registry, expected_task_id=task["taskId"])
        except ProgramError:
            steps.append({"name": f"变异体/{name}", "ok": True, "detail": "结构校验即拒绝"})
            continue
        try:
            mutated_run = execute(mutated, f"mutant-{len(steps)}")
        except Exception as exc:  # noqa: BLE001 - 运行失败同样视为被拒绝
            steps.append({"name": f"变异体/{name}", "ok": True, "detail": type(exc).__name__})
            continue
        verdict = _verdict(task, criteria, mutated, mutated_run, expected)
        rejected = not (verdict["routeMet"] and verdict["structureMet"])
        steps.append({
            "name": f"变异体/{name}", "ok": rejected,
            "detail": f"route={verdict['routeMet']} structure={verdict['structureMet']}",
        })
        if not rejected:
            return fail("mutant_passed", name)

        # 反向证伪只证明“判不过”；这一步确认海龟老师接得住：能归因、锚点真实存在。
        reason, detail = _attribution(
            judge_task, mutated, mutated_run,
            structure_only=bool(verdict["routeMet"] and not verdict["structureMet"]),
        )
        checked += 1
        steps.append({"name": f"错因终审/{name}", "ok": reason is None, "detail": detail})
        if reason is not None:
            return fail(reason, f"{name}:{detail}")

    return {
        "ok": True, "reason": "",
        "steps": steps,
        "criteria": criteria,
        "trace": expected,
        "elapsedMs": int((clock() - started) * 1000),
        "runs": runs["count"],
        "attributedMutants": checked,
        "detail": "",
    }
