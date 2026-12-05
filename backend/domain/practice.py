"""临时练习题：规格校验、编译成课包任务结构、判题期望与结构判定。

模型只产出「题面 + 声明路线 + 参考解」三样东西。判题条件既不由模型写，
也不在这里写死：`service.practice_verify` 用真实 Worker 跑一遍参考解，
从终态反推出舞台条件，用回放反推出动作期望，再用变异体验证题目能不能区分对错。
"""

from __future__ import annotations

import json
from copy import deepcopy
from typing import Any

from backend.domain.blocks import BlocksRegistry
from backend.domain.program import (
    ProgramError,
    program_roots,
    task_stage_elements,
    valid_stage_goal,
    validate_program,
)
from backend.tutor.engine import TUTOR_ACTIONS
from backend.tutor.replay import analyze

MAX_TITLE = 20
MAX_OBJECTIVE = 160
MAX_HINT_TEXT = 120
MAX_FEEDBACK_TEXT = 120
MAX_FAMILY = 32
MAX_ACTIONS = 200
SCENES = ("beach", "grid", "road")
FEEDBACK_KEYS = ("success", "retry", "structureMissed")
CONTAINER_KINDS = ("control.repeat", "control.if", "control.else")
# 这两个题型不看最后朝向：路线判据已经固定方向，画完再原地转两下不该判红。
HEADING_FREE_FAMILIES = ("square_turn", "rectangle_turn")
DEFAULT_STRUCTURE_HINT = "路线走对了。再看看能不能用「重复」和「如果」把动作组织起来。"
DEFAULT_RETRY_HINT = "沿路线看看，海龟有没有走到终点、朝向对不对。"
DEFAULT_SUCCESS_HINT = "海龟走到了终点，动作也按要求组织好了。"


class PracticeError(ValueError):
    """题目规格不合规；code/detail 只进开发日志，不给孩子看。"""

    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        self.detail = detail
        super().__init__(code)


def _short_text(value: Any, limit: int, code: str) -> str:
    if not isinstance(value, str):
        raise PracticeError(code)
    text = value.strip()
    if not text or len(text) > limit:
        raise PracticeError(code, f"长度 {len(text)}，上限 {limit}")
    return text


def _number(value: Any, minimum: int, maximum: int, code: str) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        raise PracticeError(code, str(value))
    return value


def program_block_kinds(root: dict[str, Any] | None) -> set[str]:
    kinds: set[str] = set()

    def walk(node: Any) -> None:
        if not isinstance(node, dict):
            return
        kind = node.get("kind")
        if isinstance(kind, str):
            kinds.add(kind)
        for value in (node.get("inputs") or {}).values():
            if isinstance(value, dict):
                walk(value)
        for child in node.get("body") or []:
            walk(child)
        walk(node.get("next"))

    walk(root)
    return kinds


def _program(practice_id: str, course_id: str, course_version: int, root: dict[str, Any] | None) -> dict[str, Any]:
    stamp = "2026-12-02T00:00:00Z"
    return {
        "format": "codematekids.program",
        "formatVersion": 1,
        "target": {"language": "python", "version": "3.12"},
        "courseRef": {"courseId": course_id, "version": course_version, "taskId": practice_id},
        "root": deepcopy(root),
        "metadata": {"createdAt": stamp, "updatedAt": stamp},
    }


def program_kinds(program: dict[str, Any]) -> set[str]:
    """程序里用到的积木种类：兼容单链 root 与多组 stacks。"""
    if program.get("formatVersion") == 2:
        roots = [stack.get("root") for stack in program.get("stacks") or []]
    else:
        roots = [program.get("root")]
    kinds: set[str] = set()
    for node in roots:
        kinds |= program_block_kinds(node)
    return kinds


def _hint_ladder(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list) or len(raw) < 3:
        raise PracticeError("hint_ladder")
    hints: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            raise PracticeError("hint_ladder")
        action = item.get("action")
        if action not in TUTOR_ACTIONS:
            raise PracticeError("hint_action", str(action))
        hints.append({
            "level": _number(item.get("level"), 1, 9, "hint_level"),
            "action": action,
            "promptText": _short_text(item.get("promptText"), MAX_HINT_TEXT, "hint_text"),
            "executableNextStep": _short_text(item.get("executableNextStep"), MAX_HINT_TEXT, "hint_step"),
        })
    levels = [item["level"] for item in hints]
    if levels != sorted(levels) or len(set(levels)) != len(levels):
        raise PracticeError("hint_level", "等级不递增")
    return hints


def _feedback(raw: Any) -> dict[str, str]:
    if not isinstance(raw, dict):
        raise PracticeError("feedback")
    unknown = set(raw) - set(FEEDBACK_KEYS)
    if unknown:
        raise PracticeError("feedback", ",".join(sorted(unknown)))
    feedback = {}
    for key, value in raw.items():
        feedback[key] = _short_text(value, MAX_FEEDBACK_TEXT, "feedback_text")
    feedback.setdefault("success", DEFAULT_SUCCESS_HINT)
    feedback.setdefault("retry", DEFAULT_RETRY_HINT)
    feedback.setdefault("structureMissed", DEFAULT_STRUCTURE_HINT)
    return feedback


def compile_task(
    spec: dict[str, Any],
    *,
    practice_id: str,
    course_id: str,
    course_version: int,
    content_version: str,
    source_task: dict[str, Any],
    knowledge_point_ids: list[str],
    registry: BlocksRegistry,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """把模型规格编译成课包任务结构，返回 (task, referenceProgram)。"""
    if not isinstance(spec, dict):
        raise PracticeError("spec")
    family = spec.get("family") or "custom"
    if not isinstance(family, str) or len(family) > MAX_FAMILY:
        raise PracticeError("family")
    difficulty = spec.get("difficulty", 2)
    if type(difficulty) is not int or difficulty not in (1, 2, 3):
        raise PracticeError("difficulty", str(difficulty))
    title = _short_text(spec.get("title"), MAX_TITLE, "title")
    objective = _short_text(spec.get("objective"), MAX_OBJECTIVE, "objective")
    scene = spec.get("stageScene", "road")
    if scene not in SCENES:
        raise PracticeError("scene", str(scene))
    stage_goal = {"scene": scene, "route": spec.get("route")}
    elements = spec.get("elements")
    if elements is not None:
        stage_goal["elements"] = elements
    if not valid_stage_goal(stage_goal):
        raise PracticeError("route", str(spec.get("route"))[:60])

    raw_kinds = spec.get("allowedBlockKinds")
    if not isinstance(raw_kinds, list) or not raw_kinds:
        raise PracticeError("allowed_block_kinds")
    allowed = []
    for item in raw_kinds:
        if not isinstance(item, str) or not registry.is_runnable(item):
            raise PracticeError("allowed_block_kinds", str(item))
        if item not in allowed:
            allowed.append(item)
    if "event.start" not in allowed:
        raise PracticeError("allowed_block_kinds", "缺少 event.start")

    initial_root = spec.get("initialRoot")
    if initial_root is not None and not isinstance(initial_root, dict):
        raise PracticeError("initial_program")
    reference_root = spec.get("referenceRoot")
    if not isinstance(reference_root, dict):
        raise PracticeError("reference_program")

    initial_program = _program(practice_id, course_id, course_version, initial_root)
    reference_program = _program(practice_id, course_id, course_version, reference_root)
    try:
        validate_program(initial_program, registry, expected_task_id=practice_id, enforce_runnable=False)
        validate_program(reference_program, registry, expected_task_id=practice_id, enforce_runnable=True)
    except ProgramError as exc:
        raise PracticeError(f"program_{exc.code.lower()}", exc.message) from exc

    extra = sorted(program_kinds(reference_program) - set(allowed))
    if extra:
        raise PracticeError("block_not_allowed", ",".join(extra))

    feedback = _feedback(spec.get("feedback") or {})
    task = {
        "taskId": practice_id,
        "type": "variant",
        "title": title,
        "objective": objective,
        "durationHint": "大约 3 分钟",
        "initialProgram": initial_program,
        "expectedBehavior": objective,
        "allowedBlockKinds": allowed,
        "successCriteria": [],
        "commonErrors": [
            {"errorPattern": "unknown", "linkedHintLevels": [1, 2, 3], "description": "路线或结构还没对上"},
            {"errorPattern": "program_invalid", "linkedHintLevels": [1], "description": "积木没有接好或参数没填"},
        ],
        "hintLadder": _hint_ladder(spec.get("hintLadder")),
        "ageNote": "相似题：换一组数字再练一次，不影响正式任务进度。",
        "reviewStatus": "draft",
        "nextTaskId": None,
        "variantOf": None,
        "teaching": _teaching(stage_goal, feedback, knowledge_point_ids, family),
        "practice": {
            "sourceTaskId": str(source_task["taskId"]),
            "family": family,
            "difficulty": difficulty,
            "contentVersion": content_version,
        },
    }
    if family == "rectangle_turn":
        # 长方形有命名判据：两条边用两个不同次数的重复。
        task["programCriteria"] = ["rectangle_two_sides"]
    elif family == "square_turn":
        # 正方形同样走命名判据，和课包里的「让海龟画正方形」一套口径。
        task["programCriteria"] = ["square_single_repeat"]
    return task, reference_program


def _teaching(stage_goal: dict[str, Any], feedback: dict[str, str],
              knowledge_point_ids: list[str], family: str) -> dict[str, Any]:
    """目标卡用的标签：正方形题显示形状，其余留给前端按步数显示。"""
    teaching: dict[str, Any] = {
        "goalKind": "route",
        "badge": "相似题",
        "stageGoal": stage_goal,
        # 生成题也画了目标路线：按路线判，镜像或换尺寸不算对。
        "pathCriteria": True,
        "knowledgePointIds": list(knowledge_point_ids),
        "feedback": feedback,
    }
    route = stage_goal.get("route") or []
    closed_square = len(route) == 5 and route[0] == route[-1]
    if family == "rectangle_turn":
        teaching["goalLabel"] = "长方形"
    elif closed_square or family == "square_turn":
        teaching["goalLabel"] = "正方形"
    return teaching


def task_signature(task: dict[str, Any]) -> str:
    """题目的指纹：用舞台路线判断「是不是同一道题」。

    连续出题时用它保证新题和上一道至少有一处不同（拐点或方向变了）。
    """
    route = (task.get("teaching") or {}).get("stageGoal", {}).get("route") or []
    return json.dumps(route, separators=(",", ":"), ensure_ascii=False)


def public_task(task: dict[str, Any]) -> dict[str, Any]:
    """发给浏览器的任务视图：去掉只给服务端用的判题期望。"""
    view = deepcopy(task)
    view.pop("practiceJudge", None)
    view["enterable"] = True
    view["blockedReason"] = ""
    view["programCriteria"] = view.get("programCriteria", [])
    view["structureCriteria"] = view.get("structureCriteria", [])
    view["executionCriteria"] = view.get("executionCriteria", [])
    return view


def derive_criteria(
    practice_id: str,
    stage: dict[str, Any],
    route: list[list[int]] | None = None,
    family: str | None = None,
) -> list[dict[str, Any]]:
    """从参考解终态反推舞台条件。

    只取路线结果（位置、朝向、前进次数）；前进次数是「动了几次」，不是隐藏的累计步数。
    描述是给孩子看的：完成标准与失败原因都用这些句子，不出现字段名。

    正方形与长方形不看最后朝向：路线判据已经固定了方向，画完再原地转两下不该判红。
    """
    criteria: list[dict[str, Any]] = []
    moves = stage.get("moves")
    if type(moves) is int:
        closed = bool(route) and list(route[0]) == [0, 0] and list(route[-1]) == [0, 0]
        description = (
            f"沿路线回到起点，一共向前走 {moves} 次" if closed else f"一共向前走 {moves} 次到达终点"
        )
        criteria.append(_criterion(practice_id, "moves", moves, description))
    fixed_x = bool(route) and len({point[0] for point in route}) == 1
    fixed_y = bool(route) and len({point[1] for point in route}) == 1
    skip_heading = family in HEADING_FREE_FAMILIES
    for field, describe, fixed in (
        ("x", _horizontal, fixed_x), ("y", _vertical, fixed_y), ("heading", _facing, False),
    ):
        if field == "heading" and skip_heading:
            continue
        value = stage.get(field)
        if type(value) in (int, float):
            criteria.append(_criterion(practice_id, field, value, describe(value, fixed)))
    return criteria


def _criterion(practice_id: str, field: str, value: Any, description: str) -> dict[str, Any]:
    return {
        "code": f"{practice_id}-{field}",
        "description": description,
        "check": {"object": "stage", "field": field, "op": "eq", "value": value},
    }


def _horizontal(value: int | float, fixed: bool = False) -> str:
    if fixed:
        if value == 0:
            return "没有左右偏移"
        return f"一直走在右边第 {int(value)} 格" if value > 0 else f"一直走在左边第 {int(-value)} 格"
    if value == 0:
        return "左右回到起点"
    return f"终点在右边第 {int(value)} 格" if value > 0 else f"终点在左边第 {int(-value)} 格"


def _vertical(value: int | float, fixed: bool = False) -> str:
    if fixed:
        if value == 0:
            return "没有上下偏移"
        return f"一直走上边第 {int(value)} 格" if value > 0 else f"一直走在下边第 {int(-value)} 格"
    if value == 0:
        return "上下回到起点"
    return f"终点在上边第 {int(value)} 格" if value > 0 else f"终点在下边第 {int(-value)} 格"


def _facing(value: int | float, fixed: bool = False) -> str:
    facing = {0: "朝右（开始的方向）", 90: "朝上", 180: "朝左", 270: "朝下"}
    return f"海龟最后{facing.get(int(value) % 360, f'朝向 {value}°')}"


def stage_snapshot(result: dict[str, Any]) -> dict[str, Any] | None:
    return next(
        (item for item in (result.get("objects") or []) if isinstance(item, dict) and item.get("id") == "stage"),
        None,
    )


def trace_expectation(
    program: dict[str, Any], result: dict[str, Any], task: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """把一次运行压成「动作序列 + 所在容器 + 循环轮数」，作为结构判定基准。"""
    if result.get("status") != "completed":
        return None
    roots = program_roots(program, runnable_only=True)
    replay = analyze(
        roots, result.get("events") or [], result.get("objects") or [],
        max_actions=MAX_ACTIONS, elements=task_stage_elements(task) if task else None,
    )
    if not replay.replayable:
        return None
    actions = [
        {
            "kind": action["kind"],
            "param": action.get("steps", action.get("degrees")),
            "point": [action["x"], action["y"]],
            "containers": sorted(
                kind for kind in replay.ancestor_kinds.get(action["blockId"], set()) if kind in CONTAINER_KINDS
            ),
        }
        for action in replay.actions
    ]
    return {"rounds": replay.rounds, "actions": actions}


def structure_failures(task: dict[str, Any], program: dict[str, Any], result: dict[str, Any]) -> list[str] | None:
    """结构判定：None 表示证据不足无法判断，[] 表示通过，非空表示未通过。"""
    if task.get("programCriteria"):
        # 有命名判据的生成题（正方形/长方形）由命名判据负责这一档。这里的容器比对只认
        # 参考解那一种写法，会把「两条边放进两个重复、整体再重复 2 次」这类等价写法
        # 误判成没省力，而提示语又正好让孩子这么写（见 docs/acceptance.md 第 35 节）。
        return []
    expected = (task.get("practiceJudge") or {}).get("trace")
    if not expected:
        return None
    observed = trace_expectation(program, result, task)
    if observed is None:
        return None
    if observed["rounds"] == expected["rounds"] and \
            [(item["kind"], item["containers"]) for item in observed["actions"]] == \
            [(item["kind"], item["containers"]) for item in expected["actions"]]:
        return []
    feedback = (task.get("teaching") or {}).get("feedback") or {}
    return [str(feedback.get("structureMissed") or DEFAULT_STRUCTURE_HINT)]


def path_corners(actions: list[dict[str, Any]]) -> list[list[int]]:
    """把逐步轨迹压成拐点，与课包 stageGoal.route 的写法对齐。"""
    points: list[list[int]] = [[0, 0]]
    for action in actions:
        point = list(action.get("point") or [])
        if len(point) == 2 and point != points[-1]:
            points.append(point)
    if len(points) <= 2:
        return points
    kept = [points[0]]
    for index in range(1, len(points) - 1):
        prev, cur, nxt = points[index - 1], points[index], points[index + 1]
        if (cur[0] - prev[0], cur[1] - prev[1]) != (nxt[0] - cur[0], nxt[1] - cur[1]):
            kept.append(cur)
    kept.append(points[-1])
    return kept
