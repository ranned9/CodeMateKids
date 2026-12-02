"""临时练习出题：模型提案、本地兜底、编译与验题编排。

模型在这里只做“提案”：给题面、声明路线、参考解。是否成立由
`practice_verify` 决定。模型不可用、超时、提案不合规或验题不过时，
退回本地生成器换一组参数重试；两次都不成立才向孩子报错。
"""

from __future__ import annotations

import json
import random
import re
import time
from typing import Any

from backend.domain.practice import PracticeError, compile_task, task_signature
from backend.infra.net_policy import validate_target
from backend.service.practice_verify import verify
from backend.tutor import chat_adapter
from backend.tutor.model_config import ADAPTER_CHAT

MAX_SPEC_CHARS = 8000
DIFFICULTY_RANGE = (1, 3)
_JSON_OBJECT = re.compile(r"\{.*\}", re.S)


class PracticeUnavailable(Exception):
    """两次提案都没通过验题；携带可以进开发日志的拒绝原因。"""

    def __init__(self, rejects: list[dict[str, Any]]) -> None:
        self.rejects = rejects
        super().__init__("practice_unavailable")


def _hint(level: int, action: str, prompt: str, step: str) -> dict[str, Any]:
    return {"level": level, "action": action, "promptText": prompt, "executableNextStep": step}


def _move(block_id: str, nxt: dict | None = None) -> dict[str, Any]:
    node = {"blockId": block_id, "kind": "motion.move", "inputs": {}}
    if nxt is not None:
        node["next"] = nxt
    return node


def _turn(block_id: str, degrees: int, nxt: dict | None = None) -> dict[str, Any]:
    """带符号角度落到新积木上：逆时针（正）用「左转」，顺时针（负）用「右转」，都不超过 180 度。"""
    signed = (degrees + 180) % 360 - 180
    kind = "motion.turn_left" if signed > 0 else "motion.turn_right"
    node = {"blockId": block_id, "kind": kind, "inputs": {"degrees": abs(signed)}}
    if nxt is not None:
        node["next"] = nxt
    return node


def _repeat(block_id: str, times: int, body: list[dict]) -> dict[str, Any]:
    return {"blockId": block_id, "kind": "control.repeat", "inputs": {"times": times}, "body": body}


def _start(block_id: str, nxt: dict) -> dict[str, Any]:
    return {"blockId": block_id, "kind": "event.start", "inputs": {}, "next": nxt}


def _loop_spec(tag: str, steps: int) -> dict[str, Any]:
    root = _start(f"{tag}-start", _repeat(f"{tag}-loop", steps, [_move(f"{tag}-move")]))
    return {
        "family": "loop_move",
        "title": f"走 {steps} 步",
        "objective": f"让海龟走到终点。这次要走 {steps} 步，想想重复几次能走完。",
        "stageScene": "beach",
        "route": [[0, 0], [steps, 0]],
        "allowedBlockKinds": [
            "event.start", "control.repeat", "motion.move", "motion.turn_left", "motion.turn_right",
        ],
        "referenceRoot": root,
        "hintLadder": [
            _hint(1, "ask_question", "目标要往前走几步？先数一数相同动作出现了几次。", "数一数要走的步数"),
            _hint(2, "hint", f"每次向前走一步，重复 {steps} 次就能走完。", "改一改重复次数，运行后数一数"),
            _hint(3, "show_execution", "运行后看看舞台上的累计步数，和目标比一比。", "运行一次，核对累计步数"),
        ],
        "feedback": {
            "success": f"海龟走了 {steps} 步，用的还是循环。",
            "retry": "看看舞台上的累计步数，和目标一样吗？",
            "structureMissed": "路线对了。试试把前进放进重复积木里。",
        },
    }


def _square_spec(tag: str, degrees: int, laps: int) -> dict[str, Any]:
    unit = [[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]] if degrees == 90 else [[0, 0], [1, 0], [1, -1], [0, -1], [0, 0]]
    route = [list(unit[0])]
    for _ in range(laps):
        route.extend(point[:] for point in unit[1:])
    root = _start(f"{tag}-start", _repeat(
        f"{tag}-loop", 4 * laps, [_move(f"{tag}-move"), _turn(f"{tag}-turn", degrees)],
    ))
    circle = "一圈" if laps == 1 else f" {laps} 圈"
    return {
        "family": "square_turn",
        "title": "再画一个正方形" if laps == 1 else f"再画{laps}圈正方形",
        "objective": f"让海龟沿四条边走{circle}回到起点。每条边走一步再转一个直角，两个动作放进同一个重复。",
        "stageScene": "grid",
        "route": route,
        "allowedBlockKinds": [
            "event.start", "control.repeat", "motion.move", "motion.turn_left", "motion.turn_right",
        ],
        "referenceRoot": root,
        "hintLadder": [
            _hint(1, "ask_question", "走完一条边后，海龟要怎么面向下一条边？", "找一找能转弯的积木"),
            _hint(2, "point_to_block", "哪两个动作每条边都要做一次？", "看看重复积木的里面"),
            _hint(3, "break_down", "把一条边拆成两个动作：先向前走，再转弯。", "把这两个动作接在一起，再放进重复积木"),
        ],
        "feedback": {
            "success": f"海龟走完四条边{circle}回到起点，前进和转弯在同一个循环里。",
            "retry": "看看海龟有没有沿四条边回到起点。",
            "structureMissed": "路线对了。把前进和转弯按顺序放进同一个重复积木。",
        },
    }


def _crossroad_spec(tag: str, before: int, after: int, degrees: int) -> dict[str, Any]:
    total = before + after
    root = _start(f"{tag}-start", _repeat(f"{tag}-loop", total, [
        _move(f"{tag}-move", {
            "blockId": f"{tag}-if", "kind": "control.if",
            "inputs": {"operator": "==", "threshold": before},
            "body": [_turn(f"{tag}-turn", degrees)],
        }),
    ]))
    dy = after if degrees > 0 else -after
    return {
        "family": "crossroad_turn",
        "title": f"走 {before} 步再转弯",
        "objective": f"先直走 {before} 步到路口，用「如果」判断走过的步数，再沿新方向走 {after} 步。",
        "stageScene": "road",
        "route": [[0, 0], [before, 0], [before, dy]],
        "allowedBlockKinds": [
            "event.start", "control.repeat", "motion.move", "motion.turn_left", "motion.turn_right",
            "control.if", "control.else",
        ],
        "referenceRoot": root,
        "hintLadder": [
            _hint(1, "ask_question", "海龟走到第几步时刚好到路口？", "数一数要走几步才到路口"),
            _hint(2, "explain", "走完一步再比较累计步数。「等于」只在数值正好相同时成立。", "在前进后面接上「如果」，试试「等于」"),
            _hint(3, "break_down", "把转弯放进「如果」里面，条件成立时才转弯。", "运行一次，核对拐角是不是在路口"),
        ],
        "feedback": {
            "success": f"海龟走了 {before} 步才在「如果」里面转弯，接着沿新方向走完 {after} 步。",
            "retry": "沿路线找找拐角，海龟是在路口转弯的吗？",
            "structureMissed": "海龟到了终点。再用「如果」决定转弯的时机。",
        },
    }


LOOP_STEPS = (2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12)
CROSS_BEFORE = (1, 2, 3, 4)
CROSS_AFTER = (1, 2, 3, 4)
SQUARE_VARIANTS = ((90, 1), (270, 1), (90, 2), (270, 2), (90, 3), (270, 3))


def _route_key(route: list[list[int]]) -> str:
    return json.dumps(route, separators=(",", ":"), ensure_ascii=False)


def route_total(route: list[list[int]] | None) -> int | None:
    """路线一共走几步：用来让下一道题只改路口位置、不改总步数。"""
    if not route or len(route) < 2:
        return None
    return sum(abs(bx - ax) + abs(by - ay) for (ax, ay), (bx, by) in zip(route, route[1:]))


def _same_total_crossroads(total: int) -> list[tuple[int, int, int]]:
    """总步数不变时所有「路口位置 × 方向」组合，孩子只需要改一个数字。"""
    options = []
    for before in range(1, total):
        for sign in (1, -1):
            options.append((before, total - before, 90 * sign))
    return options


def _candidate(goal: str, level: int, rng: random.Random) -> dict[str, Any]:
    tag = f"p{rng.randrange(1, 9999):04d}"
    if goal == "square":
        degrees, laps = SQUARE_VARIANTS[rng.randrange(len(SQUARE_VARIANTS))] if level >= 3 \
            else SQUARE_VARIANTS[rng.randrange(4)]
        return _square_spec(tag, degrees, laps)
    if goal == "route":
        before = rng.choice(CROSS_BEFORE[: 2 + level])
        after = rng.choice(CROSS_AFTER[: 1 + level])
        return _crossroad_spec(tag, before, after, 90 if rng.random() < 0.6 else -90)
    low, high = {1: (3, 5), 2: (4, 8), 3: (6, 12)}[level]
    steps = rng.choice([value for value in LOOP_STEPS if low <= value <= high])
    return _loop_spec(tag, steps)


def local_spec(
    source_task: dict[str, Any],
    difficulty: int,
    seed: int,
    avoid_routes: set[str] | None = None,
    previous_route: list[list[int]] | None = None,
) -> dict[str, Any]:
    """本地生成器：与模型共用同一份规格，也用于模型不可用时的兜底。

    avoid_routes 是上一道相似题的路线，新题必须换一处；
    previous_route 给出上一道题的步数，路口题据此保持总步数不变，只换路口位置或方向。
    """
    avoid = avoid_routes or set()
    level = difficulty if difficulty in DIFFICULTY_RANGE else 2
    goal = (source_task.get("teaching") or {}).get("goalKind", "distance")
    rng = random.Random(seed)

    if goal == "route":
        total = route_total(previous_route)
        if total and total >= 2:
            options = _same_total_crossroads(total)
            rng.shuffle(options)
            for before, after, degrees in options:
                spec = _crossroad_spec(f"p{rng.randrange(1, 9999):04d}", before, after, degrees)
                if _route_key(spec["route"]) not in avoid:
                    return spec

    fallback = None
    for attempt in range(24):
        spec = _candidate(goal, level, random.Random(seed + attempt * 977))
        fallback = spec
        if _route_key(spec["route"]) not in avoid:
            return spec
    return fallback


def _model_prompt(bundle, source_task: dict[str, Any], difficulty: int) -> list[dict[str, str]]:
    vocabulary = [
        {
            "kind": definition.kind,
            "fields": [{"name": field["name"], "type": field["valueType"], **(
                {"choices": field["choices"]} if field.get("choices") else {}
            )} for field in definition.fields],
            "hasBody": any(port.get("portType") == "statement-body" for port in definition.ports),
        }
        for definition in bundle.registry.blocks.values() if definition.runnable
    ]
    instruction = {
        "task": "给小学生出一道用积木做的编程练习。",
        "sourceObjective": source_task.get("objective"),
        "difficulty": difficulty,
        "blockVocabulary": vocabulary,
        "output": {
            "family": "loop_move | square_turn | crossroad_turn | 自定义短标识",
            "title": "不超过 20 字",
            "objective": "给孩子看的一句话目标，不超过 160 字，不要写出答案",
            "stageScene": "beach | grid | road",
            "route": "从 [0,0] 开始的横平竖直拐点序列，例如 [[0,0],[3,0],[3,2]]",
            "allowedBlockKinds": "本题允许的积木 kind 列表",
            "initialRoot": "起始积木树，通常 null",
            "referenceRoot": "一份一定能通过的积木树，必须以 event.start 开头",
            "hintLadder": "3 条分级提示，字段 level/action/promptText/executableNextStep，action 取 ask_question/hint/explain/break_down/show_execution/point_to_block",
            "feedback": "success/retry/structureMissed 三句短句",
        },
        "rules": [
            "只输出一个 JSON 对象，不要解释。",
            "积木节点字段：blockId（唯一字符串）、kind、inputs、body（仅容器积木）、next。",
            "motion.move 每次走 1 步；control.repeat 用 inputs.times；motion.turn_left / motion.turn_right 用 inputs.degrees（0 到 180）；",
            "control.if 用 inputs.operator（>= == <）与 inputs.threshold，比较的是累计步数。",
            "只在需要一次转弯时用「==」，用「>=」会在每一轮都触发。",
            "route 必须与 referenceRoot 实际走出的拐点完全一致。",
            "题面不要出现 blockId、字段名或做法答案。",
        ],
    }
    return [
        {
            "role": "system",
            "content": "你是少儿编程课出题助手。只返回严格 JSON，不返回 Markdown。",
        },
        {"role": "user", "content": json.dumps(instruction, ensure_ascii=False)},
    ]


def _parse_spec(text: str) -> dict[str, Any] | None:
    if not text or len(text) > MAX_SPEC_CHARS:
        return None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        match = _JSON_OBJECT.search(text)
        if not match:
            return None
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError:
            return None
    return data if isinstance(data, dict) else None


def model_spec(deps, bundle, source_task: dict[str, Any], difficulty: int) -> dict[str, Any] | None:
    """一次模型提案；任何失败都返回 None，由本地生成器接手。"""
    active = deps.model_config.active()
    if active is None or active.adapter != ADAPTER_CHAT or not active.model:
        return None
    budget = min(deps.settings.practice_timeout_ms / 1000.0, 12.0)
    started = time.monotonic()

    def fetch() -> dict[str, Any] | None:
        target = validate_target(active.base_url, resolver=deps.model_resolver)
        remaining = budget - (time.monotonic() - started)
        if remaining <= 0:
            return None
        messages = _model_prompt(bundle, source_task, difficulty)
        payload = chat_adapter.build_payload(active.model, messages, 900, host=target.host, json_response=True)
        raw = deps.model_transport(payload, target, active.api_key, remaining)
        parsed = chat_adapter.parse(raw)
        return _parse_spec(parsed.text)

    return chat_adapter.within_deadline(budget, fetch)


def build_practice(
    *,
    bundle,
    source_task: dict[str, Any],
    difficulty: int,
    practice_id: str,
    model_deps=None,
    seed: int | None = None,
    avoid_routes: set[str] | None = None,
    previous_route: list[list[int]] | None = None,
    verify_fn=verify,
) -> dict[str, Any]:
    """返回 {task, report, origin, rejects}；两次都没过验题时抛 PracticeUnavailable。

    avoid_routes 是这一串题已经用过的路线，新题必须与每一道都不同；
    previous_route 让路口题保持总步数不变，只换路口位置或方向。
    """
    rejects: list[dict[str, Any]] = []
    avoid = avoid_routes or set()
    base_seed = seed if seed is not None else random.randrange(1, 1_000_000)
    knowledge_points = list((source_task.get("teaching") or {}).get("knowledgePointIds") or [])
    proposals: list[tuple[str, dict[str, Any]]] = []
    if model_deps is not None:
        try:
            proposed = model_spec(model_deps, bundle, source_task, difficulty)
        except Exception as exc:  # noqa: BLE001 - 模型失败必须可降级
            rejects.append({"stage": "model", "reason": type(exc).__name__})
            proposed = None
        if proposed:
            proposals.append(("model", proposed))
    proposals.append(("local", local_spec(source_task, difficulty, base_seed, avoid, previous_route)))
    proposals.append(("local", local_spec(source_task, difficulty, base_seed + 7919, avoid, previous_route)))

    for origin, spec in proposals:
        try:
            task, reference = compile_task(
                spec,
                practice_id=practice_id,
                course_id=bundle.course["courseId"],
                course_version=int(bundle.course["version"]),
                content_version=bundle.content_version,
                source_task=source_task,
                knowledge_point_ids=knowledge_points,
                registry=bundle.registry,
            )
        except PracticeError as exc:
            rejects.append({"stage": "compile", "origin": origin, "code": exc.code, "detail": exc.detail})
            continue
        signature = task_signature(task)
        if signature in avoid:
            rejects.append({"stage": "duplicate", "origin": origin, "code": "same_route"})
            continue
        report = verify_fn(task, reference, registry=bundle.registry)
        if report.get("ok"):
            task["successCriteria"] = report["criteria"]
            task["practiceJudge"] = {"trace": report["trace"], "signature": signature}
            return {"task": task, "report": report, "origin": origin, "rejects": rejects}
        rejects.append({
            "stage": "verify", "origin": origin, "code": report.get("reason"),
            "detail": report.get("detail") or "",
        })
    raise PracticeUnavailable(rejects)
