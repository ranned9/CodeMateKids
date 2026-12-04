"""辅导路由：对话回合的同源守卫、会话解析与响应包封。"""

from __future__ import annotations

from fastapi import APIRouter, Request

from backend.api.dto import TutorChatRequest
from backend.api.security import require_local_same_origin
from backend.api.student_context import classroom_session
from backend.infra.errors import ok
from backend.service.tutor_turn import TutorTurnDeps, create_tutor_turn

router = APIRouter(tags=["tutor"])


@router.post("/tutor/chat")
def create_chat(body: TutorChatRequest, request: Request) -> dict:
    require_local_same_origin(request)
    student_id, store = classroom_session(request)
    state = request.app.state
    deps = TutorTurnDeps(
        settings=state.settings,
        conversations=state.conversations,
        model_config=state.model_config,
        model_resolver=state.model_resolver,
        model_transport=state.model_transport,
        moderation=getattr(state, "moderation", None),
    )
    return ok(create_tutor_turn(deps, body, student_id, store))
