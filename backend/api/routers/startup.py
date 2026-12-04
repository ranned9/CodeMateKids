"""启动校验路由。"""

from __future__ import annotations

from fastapi import APIRouter, Request

from backend.infra.errors import ok

router = APIRouter(tags=["startup"])


@router.get("/startup/check")
def startup_check(request: Request, refresh: bool = False) -> dict:
    from backend.service.startup import check_startup

    settings = request.app.state.settings
    report = check_startup(settings, refresh=refresh)
    speech = getattr(request.app.state, "speech", None)
    moderation = getattr(request.app.state, "moderation", None)
    return ok({
        **report,
        "tutorMode": request.app.state.model_config.snapshot().effectiveMode,
        "tutorSpeechEnabled": bool(speech and speech.available),
        "tutorModerationEnabled": bool(moderation and moderation.available),
        "tutorMemoryEnabled": bool(getattr(request.app.state, "local_profile_id", None)),
    })
