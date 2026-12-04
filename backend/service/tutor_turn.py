"""辅导对话回合编排：上下文派生、模型调用、账本与缓存收敛。

这里只做教学编排，不接触 HTTP 请求或响应包封；运行期依赖由路由显式注入，
便于单独构造与测试。
"""

from __future__ import annotations

import hashlib
import json
import re
import time
import uuid
from dataclasses import dataclass, replace
from typing import Any

from backend.domain.program import ProgramError, program_roots
from backend.infra.config import Settings
from backend.infra.errors import ApiError
from backend.infra.logging import write_log
from backend.infra.net_policy import validate_target
from backend.service.course import load_course
from backend.service.program_digest import digest_program
from backend.service.task_resolver import resolve
from backend.service.teaching import learning_key, structure_facts, teaching_anchor, validate_snapshot
from backend.tutor import chat_adapter, classroom
from backend.tutor.diagnosis import build_facts
from backend.tutor.engine import PERSONAL_TOKENS
from backend.tutor.model_config import ADAPTER_CHAT


def _selected_block_kind(program: dict[str, Any], block_id: str | None) -> str | None:
    """选中积木的种类；只用于描述，不参与任何改动。"""
    if not block_id:
        return None
    for root in program_roots(program):
        stack = [root]
        while stack:
            block = stack.pop()
            if block.get("blockId") == block_id:
                return block.get("kind")
            stack.extend(block.get("body") or [])
            stack.extend(value for value in (block.get("inputs") or {}).values() if isinstance(value, dict))
            if block.get("next"):
                stack.append(block["next"])
    return None


@dataclass(frozen=True)
class TutorTurnDeps:
    """一次对话回合需要的外部依赖；由路由从 app.state 装配。"""

    settings: Settings
    conversations: Any
    model_config: Any
    model_resolver: Any
    model_transport: Any
    moderation: Any = None


def create_tutor_turn(deps: TutorTurnDeps, body: Any, student_id: str | None, store: Any) -> dict[str, Any]:
    """处理一次课堂对话；body 为 TutorChatRequest，store 为该学生的会话存储。"""
    settings = deps.settings
    bundle = load_course(settings)
    task = resolve(settings, body.taskId, student_id=student_id, bundle=bundle).task
    learning = body.learningContext
    key = learning_key(learning.model_dump(), bundle, body.taskId)
    if not key:
        raise ApiError("PROGRAM_SCHEMA_INVALID")

    scope = (student_id, key)
    fingerprint = hashlib.sha256(
        json.dumps(body.model_dump(), sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()
    conversations = deps.conversations
    cached, history = conversations.begin(scope, learning.turnId, fingerprint)
    if cached is not None:
        return cached

    try:
        context = _scoped_context(body, bundle, store, key, task)
        _add_chat_context(context, body, task, store, key, history)
        points = task.get("teaching", {}).get("knowledgePointIds", [])
        context["memory"] = classroom.teaching_approach(store.learning_observations(bundle.course["courseId"], points))
        message = _classroom_answer(body.message, limit=300)
        message = _moderate_inbound(deps.moderation, message, settings)
        social = classroom.social_reply(message)
        reply = social if social and social.action == "stop_guidance" else None
        active = deps.model_config.active()
        origin = "mock"
        fallback = None
        signal = classroom.observation_signal(message)
        invite_back = False
        started = time.monotonic()
        if active.adapter == ADAPTER_CHAT and message and reply is None:
            try:
                candidate, observation, invite = _ask_classroom_model(deps, active, context, message)
                if deps.model_config.current_revision() != active.revision:
                    fallback = "configuration_changed"
                else:
                    reply, signal, origin = candidate, observation or signal, "model"
                    invite_back = invite
            except Exception as exc:  # The local reply remains usable if the model fails.
                fallback = chat_adapter.classify_error(exc)
        if reply is None:
            if not message:
                reply = classroom.Reply("我们可以聊聊你正在做的事。", "conversation")
            elif social:
                reply = social
            elif classroom.is_lesson_turn(message, context):
                reply = classroom.local_reply(message, context)
                if active.adapter != ADAPTER_CHAT:
                    fallback = "unconfigured"
            else:
                reply = classroom.Reply("你可以再多说一点吗？我想确认自己理解对了。", "conversation", awaiting=True)

        if origin == "model" and deps.moderation is not None:
            reply, signal, replaced = _moderate_outbound(
                deps.moderation, reply, message, context, settings, signal
            )
            if replaced:
                origin, fallback = "mock", replaced

        off_topic = context["off_topic"]
        if reply.action != "conversation":
            off_topic = {"turns": 0, "invited": False}
        elif not social and origin == "model":
            off_topic = {**off_topic, "turns": min(off_topic["turns"] + 1, 3)}
            if invite_back and off_topic["turns"] >= 3 and not off_topic["invited"]:
                reply = replace(reply, message=reply.message + "\n\n想接着试试刚才那道题吗？", awaiting=True)
                off_topic["invited"] = True

        request_id = f"tutor-{uuid.uuid4().hex}"
        level = classroom.HELP_LEVELS[reply.action]
        controls = _chat_controls(reply, context)
        response = {
            "requestId": request_id,
            "turnId": learning.turnId,
            "message": reply.message,
            "action": reply.action,
            "awaitingAnswer": reply.awaiting,
            "supportLevel": level,
            "hintId": request_id if level else None,
            "controls": controls,
            "mode": origin,
            "fallbackReason": fallback,
        }
        if level:
            store.teaching.issue_hint(key, request_id, {
                "level": level, "pattern": context["pattern"], "action": reply.action, "knowledgePoints": points,
            })
        if signal:
            store.observe(key, points, "chat", learning.turnId, "dialogue_signal", {"signal": signal})
        if not store.memory_available:
            response["memorySaved"] = False
        conversations.finish(scope, learning.turnId, fingerprint, message, response, {
            "programDigest": context["program_digest"], "runRequestId": context["run_id"], "offTopic": off_topic,
        })
        write_log(settings, {
            "event": "tutor_chat", "requestId": request_id, "durationMs": int((time.monotonic() - started) * 1000),
            "modelSource": origin, "modelRevision": active.revision, "modelCategory": fallback or origin,
            "appVersion": settings.app_version,
        })
        return response
    finally:
        conversations.abort(scope, learning.turnId)


def _moderation_log(settings: Settings, direction: str, verdict) -> None:
    """只记结论与类别；命中片段和待检原文都不进日志（spec 4.3.3、4.4.3）。"""
    write_log(settings, {
        "event": "tutor_safety",
        "safetyDirection": direction,
        "safetySuggestion": verdict.suggestion,
        "safetyLabels": ",".join(verdict.labels),
        "safetyDegraded": verdict.degraded,
        "category": verdict.error or "ok",
        "wordLibVersion": settings.moderation_wordlib_version,
        "appVersion": settings.app_version,
    })


def _moderate_inbound(moderation, message: str, settings: Settings) -> str:
    """孩子输入的第二道闸；命中时按空消息交给既有的中性分支。

    入站方向宁松：审核不可达就放行——本地规则已过滤，原文不落库，
    拦住反而会破坏离线可用（spec 4.2.1）。命中不新增错误码（spec 5.5.3）。
    """
    if moderation is None or not message:
        return message
    verdict = moderation.check(message)
    if verdict.degraded:
        _moderation_log(settings, "inbound", verdict)
        return message
    if verdict.blocking:
        _moderation_log(settings, "inbound", verdict)
        return ""
    return message


def _moderate_outbound(moderation, reply, message: str, context: dict, settings: Settings, signal):
    """模型回复的第三道闸；出站方向宁紧，审不了就不用未审内容。

    返回 (reply, signal, replaced)：replaced 为空表示放行，非空表示已换来源。
    """
    verdict = moderation.check(reply.message)
    if not verdict.degraded and not verdict.blocking:
        return reply, signal, ""
    _moderation_log(settings, "outbound", verdict)
    if verdict.blocking:
        return classroom.SAFE_REDIRECT_REPLY, None, "moderation_blocked"
    preset = classroom.local_reply(message, context) if message else classroom.SAFE_REDIRECT_REPLY
    return preset, None, "moderation_unavailable"


def _scoped_context(body, bundle, store, key: str, task: dict) -> dict:
    learning = body.learningContext
    program = learning.program
    digest = None
    invalid_block = None
    program_valid = getattr(body, "programValid", True)
    structure = {}
    if program is not None:
        try:
            validate_snapshot(program, bundle, body.taskId)
        except ProgramError as exc:
            invalid_block = exc.block_id
            program_valid = False
        else:
            digest = digest_program(program)
            structure = structure_facts(program_roots(program, runnable_only=True), task)
    previous = store.teaching.recent_runs(key)
    latest = previous[-1] if previous else None
    run = latest if (
        digest and latest and latest["requestId"] == learning.runRequestId and latest["programDigest"] == digest
    ) else None
    result = run["learning"] if run else {}
    pattern = "program_invalid" if not program_valid else result.get("pattern", "not_run")
    repeated = bool(
        run and len(previous) > 1
        and pattern in ("loop_count_mismatch", "move_steps_mismatch", "action_outside_loop", "square_loop_structure")
        and previous[-2]["learning"]["pattern"] == pattern
    )
    hints = store.confirm_teaching_hints(key, body.taskId, learning.seenHintIds)
    return {
        "enhanced": True,
        "pattern": pattern,
        "facts": result.get("facts", {}),
        "run_id": run["requestId"] if run else None,
        "goal_kind": task.get("teaching", {}).get("goalKind", "distance"),
        "hint_ladder": task["hintLadder"] if task.get("teaching", {}).get("useHintLadder") else [],
        "program_valid": program_valid,
        "last_run_status": run["status"] if run else None,
        "highest_hint": max((hint["level"] for hint in hints if hint["pattern"] == pattern), default=0),
        "repeated_pattern": repeated,
        "replay_available": bool(result.get("replay")),
        "replay": result.get("replay"),
        "outcome": result.get("outcome"),
        "block_targets": {ref: structure.get(name) for ref, name in (
            ("loopBlock", "loop_id"), ("moveBlock", "move_id"), ("outsideMoveBlock", "outside_move_id"),
            ("ifBlock", "if_id"), ("turnBlock", "turn_id"),
        ) if structure.get(name)},
        "program_digest": digest,
        "structure": structure,
        "prior_run": latest if latest and not run else None,
        "anchor": invalid_block or (run or {}).get("errorBlockId") or teaching_anchor(pattern, structure),
    }


def _add_chat_context(context, body, task, store, key, history) -> None:
    learning = body.learningContext
    selected_kind = None
    if context["program_digest"] and body.selectedBlockId:
        selected_kind = _selected_block_kind(learning.program, body.selectedBlockId)
        if selected_kind:
            context["block_targets"]["selectedBlock"] = body.selectedBlockId

    structure = context["structure"]
    static_facts = build_facts(
        run_status=None, program_valid=context["program_valid"], objects=None, task=task, structure=structure,
    ).as_dict()
    run_facts = context["facts"] if context["last_run_status"] == "completed" else {}
    context["facts"] = {**static_facts, **{name: value for name, value in run_facts.items() if value is not None}}
    context["repeated_pattern"] = bool(context["repeated_pattern"] and len({
        row["programDigest"] for row in store.teaching.recent_runs(key)
    }) > 1)
    actions = {action: [None] for action in classroom.HELP_LEVELS if action not in (
        "stop_guidance", "point_to_block", "show_execution",
    )}
    if context["block_targets"]:
        actions["point_to_block"] = list(context["block_targets"])
    if context["replay_available"]:
        actions["show_execution"] = ["verifiedReplay"]
    previous = history[-1]["snapshot"] if history else {}
    context.update(
        objective=task["objective"],
        history=history, selected_kind=selected_kind, actions=actions,
        linked_levels=classroom.linked_hint_levels(task, context["pattern"]),
        off_topic=previous.get("offTopic", {"turns": 0, "invited": False}),
        reply_to=next((turn for turn in reversed(history) if
                       turn["turnId"] == learning.replyToTurnId and turn["awaitingAnswer"]), None),
    )


def _chat_controls(reply, context) -> list[dict]:
    if reply.action == "point_to_block" and reply.target in context["block_targets"]:
        return [{"type": "locate_block", "blockId": context["block_targets"][reply.target]}]
    if reply.action == "show_execution" and context["replay_available"] and context["run_id"]:
        return [{"type": "replay", "runRequestId": context["run_id"]}]
    return []


def _ask_classroom_model(deps: TutorTurnDeps, active, context, message):
    budget = min(deps.settings.tutor_timeout_ms / 1000.0, 8.0)
    started = time.monotonic()

    def fetch():
        target = validate_target(active.base_url, resolver=deps.model_resolver)
        remaining = budget - (time.monotonic() - started)
        if remaining <= 0:
            raise chat_adapter.ChatAdapterError("timeout")
        messages = chat_adapter.classroom_messages(context, message)
        payload = chat_adapter.build_payload(active.model, messages, host=target.host, json_response=False)
        raw = deps.model_transport(payload, target, active.api_key, remaining)
        return chat_adapter.classroom_reply(chat_adapter.parse(raw), context)

    return chat_adapter.within_deadline(budget, fetch)


def _classroom_answer(message: str, *, limit: int = 160) -> str:
    value = message.strip()[:limit]
    if any(token in value for token in PERSONAL_TOKENS) or re.search(
        r"https?://|www\.|@|\d{4,}|sk-|地址|姓名|家住|我叫|微信|邮箱|我在.{0,18}小学", value, re.IGNORECASE,
    ):
        return ""
    return value
