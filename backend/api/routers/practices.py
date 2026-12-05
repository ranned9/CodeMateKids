"""临时练习路由：出题与题卡打开。"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from typing import Any

from fastapi import APIRouter, Request

from backend.api.dto import PracticeCreateRequest
from backend.api.security import require_local, require_local_same_origin
from backend.api.student_context import classroom_session
from backend.domain.practice import public_task
from backend.infra.errors import ApiError, ok
from backend.infra.logging import write_log
from backend.service.course import load_course
from backend.service.practice_agent import PracticeUnavailable, build_practice
from backend.service.task_resolver import resolve
from backend.session.practice_store import PRACTICE_STORE
from backend.tutor.model_config import ADAPTER_CHAT

router = APIRouter(tags=["practice"])


@dataclass(frozen=True)
class ModelDeps:
    settings: Any
    model_config: Any
    model_resolver: Any
    model_transport: Any


def _model_deps(request: Request) -> ModelDeps | None:
    state = request.app.state
    active = state.model_config.active()
    if active is None or active.adapter != ADAPTER_CHAT or not active.model:
        return None
    return ModelDeps(state.settings, state.model_config, state.model_resolver, state.model_transport)


def _chain(owner: str | None, source_task: dict[str, Any]) -> list[dict[str, Any]]:
    """这道来源题已经出过的相似题，用来保证新题与之前每一道都不同。"""
    return PRACTICE_STORE.history(owner, str(source_task["taskId"]))


@router.post("/practices")
def create_practice(body: PracticeCreateRequest, request: Request) -> dict:
    require_local_same_origin(request)
    student_id, _ = classroom_session(request)
    settings = request.app.state.settings
    if not settings.practice_enabled:
        raise ApiError("PRACTICE_UNAVAILABLE")
    bundle = load_course(settings)
    resolved = resolve(settings, body.taskId, student_id=student_id, bundle=bundle)
    source_task = resolved.task if not resolved.is_practice else bundle.tasks.get(resolved.source_task_id or "")
    if not source_task:
        raise ApiError("PROGRAM_SCHEMA_INVALID")

    difficulty = body.difficulty or 2
    practice_id = f"practice-{uuid.uuid4().hex[:10]}"
    chain = _chain(student_id, source_task)
    source_route = ((source_task.get("teaching") or {}).get("stageGoal") or {}).get("route")
    started = time.monotonic()
    try:
        built = build_practice(
            bundle=bundle,
            source_task=source_task,
            difficulty=difficulty,
            practice_id=practice_id,
            model_deps=_model_deps(request),
            moderation=getattr(request.app.state, "moderation", None),
            avoid_routes={item["signature"] for item in chain},
            previous_route=chain[-1]["route"] if chain else source_route,
        )
    except PracticeUnavailable as exc:
        write_log(settings, {
            "event": "practice_rejected", "requestId": practice_id,
            "durationMs": int((time.monotonic() - started) * 1000),
            "category": str((exc.rejects[-1] if exc.rejects else {}).get("code") or "unknown"),
            "contentVersion": bundle.content_version,
            "stderrSummary": " ".join(
                f"{item.get('stage')}:{item.get('code')}" for item in exc.rejects
            )[:160],
            "appVersion": settings.app_version,
        })
        raise ApiError("PRACTICE_UNAVAILABLE")

    task = built["task"]
    report = built["report"]
    moderation_rejects = [item for item in built["rejects"] if item.get("stage") == "moderation"]
    if moderation_rejects:
        # 模型题被审核拦下、改由本地生成器出题；只记结论，不记题面原文。
        write_log(settings, {
            "event": "practice_moderation", "requestId": practice_id,
            "category": str(moderation_rejects[-1].get("code") or "unknown"),
            "level": "warn", "appVersion": settings.app_version,
        })
    PRACTICE_STORE.put(
        practice_id,
        task=task,
        owner=student_id,
        source_task_id=str(source_task["taskId"]),
        difficulty=difficulty,
        family=str(task["practice"]["family"]),
        report=report,
    )
    record = PRACTICE_STORE.get(practice_id, student_id=student_id, touch=False)
    route = ((task.get("teaching") or {}).get("stageGoal") or {}).get("route") or []
    PRACTICE_STORE.remember(
        practice_id,
        owner=student_id,
        source_task_id=str(source_task["taskId"]),
        route=route,
        signature=str(task["practiceJudge"]["signature"]),
    )
    elapsed = int((time.monotonic() - started) * 1000)
    write_log(settings, {
        "event": "practice_created", "requestId": practice_id,
        "durationMs": elapsed, "category": built["origin"],
        # 端到端耗时含查重、编译与重试；验题单独计时，文档里的「单题验题 X 秒」按这两个字段复核。
        "verifyElapsedMs": int(report.get("elapsedMs") or 0),
        "verifyRuns": int(report.get("runs") or 0),
        "practiceAttempts": int(built.get("attempts") or 1),
        "contentVersion": bundle.content_version,
        "appVersion": settings.app_version,
    })
    return ok({
        "practiceId": practice_id,
        "status": "ready",
        "mode": built["origin"],
        "elapsedMs": elapsed,
        "offer": {
            "practiceId": practice_id,
            "title": task["title"],
            "summary": task["objective"],
            "expiresAt": PRACTICE_STORE.expires_at(record) if record else None,
            "difficulty": difficulty,
            "family": task["practice"]["family"],
            "sourceTaskId": task["practice"]["sourceTaskId"],
        },
    })


@router.get("/practices/{practice_id}")
def open_practice(practice_id: str, request: Request) -> dict:
    require_local(request)
    student_id, _ = classroom_session(request)
    record = PRACTICE_STORE.get(practice_id, student_id=student_id)
    if record is None:
        raise ApiError("RUN_NOT_FOUND")
    return ok({
        "practiceId": practice_id,
        "sourceTaskId": record["sourceTaskId"],
        "expiresAt": PRACTICE_STORE.expires_at(record),
        "task": public_task(record["task"]),
    })
