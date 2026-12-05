"""FastAPI 应用工厂与同源静态托管。"""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.types import Scope

from backend.api.routers import build_router
from backend.api.security import require_local_same_origin
from backend.api.student_context import StudentSessions
from backend.infra.config import BASE_DIR, Settings, load_settings
from backend.infra.errors import ApiError, fail
from backend.infra.logging import write_log
from backend.service.run import RunManager
from backend.service.moderation import DISABLED_REASONS as MODERATION_DISABLED_REASONS
from backend.service.moderation import ModerationService
from backend.service.speech import DISABLED_REASONS, SpeechService
from backend.session.store import SessionStore
from backend.session.conversations import ConversationStore
from backend.session.learning_store import LearningStore
from backend.session.practice_store import PRACTICE_STORE
from backend.tutor.model_config import ModelConfigStore
from backend.tutor.chat_adapter import send as send_model_request

FRONTEND_DIR = BASE_DIR / "frontend"


class FrontendFiles(StaticFiles):
    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-store"
        return response


def _ensure_local_profile(settings: Settings, learning: LearningStore) -> str | None:
    """取本机默认档案；存储不可用时返回 None，课堂照常但学习观察不落库。"""
    try:
        return str(learning.ensure_local_profile()["studentId"])
    except ApiError as exc:
        write_log(settings, {"event": "learning_profile_unavailable", "category": exc.code})
        return None


@asynccontextmanager
async def _lifespan(app: FastAPI):
    """档案与记忆在服务启动时绑定；只构造 app（如导入模块）不触碰数据库。"""
    _bind_local_profile(app, app.state.settings)
    _log_speech_state(app)
    _log_moderation_state(app)
    _log_model_env_state(app)
    yield


def _log_model_env_state(app: FastAPI) -> None:
    """环境变量模型配置半套/非法时记一条，避免“配了没生效”无从排查。"""
    store = getattr(app.state, "model_config", None)
    reason = getattr(store, "env_error", "")
    if not reason:
        return
    write_log(app.state.settings, {
        "event": "model_env_ignored",
        "category": reason,
        "level": "warn",
        "appVersion": app.state.settings.app_version,
    })


def _log_moderation_state(app: FastAPI) -> None:
    """审核不可用时记一条脱敏原因；未配置是正常态，不算告警。"""
    service = getattr(app.state, "moderation", None)
    if service is not None and getattr(service, "available", False):
        return
    reason = getattr(service, "disabled_reason", "")
    if reason not in MODERATION_DISABLED_REASONS:
        reason = "client_init_failed"
    write_log(app.state.settings, {
        "event": "moderation_disabled",
        "category": reason,
        "level": "info" if reason == "incomplete_credentials" else "warn",
        "appVersion": app.state.settings.app_version,
    })


def _log_speech_state(app: FastAPI) -> None:
    """语音不可用时记一条脱敏原因，避免「配了没生效」无从排查。"""
    service = getattr(app.state, "speech", None)
    if service is not None and getattr(service, "available", False):
        return
    reason = getattr(service, "disabled_reason", "")
    if reason not in DISABLED_REASONS:
        reason = "client_init_failed"
    write_log(app.state.settings, {
        "event": "speech_disabled",
        "category": reason,
        "level": "info" if reason == "incomplete_credentials" else "warn",
        "appVersion": app.state.settings.app_version,
    })


def _bind_local_profile(app: FastAPI, settings: Settings) -> None:
    """启动时把工作台会话接到本机默认档案；存储不可用时保持无记忆会话。"""
    profile_id = _ensure_local_profile(settings, app.state.learning)
    app.state.local_profile_id = profile_id
    app.state.session.bind_memory(profile_id, app.state.learning if profile_id else None, local=True)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    app = FastAPI(
        title="CodeMateKids AI 少儿编程教师平台",
        version=settings.app_version,
        docs_url=None,
        redoc_url=None,
        lifespan=_lifespan,
    )
    app.state.settings = settings
    app.state.learning = LearningStore(settings.learning_db_path)
    app.state.local_profile_id = None
    app.state.session = SessionStore()
    app.state.student_sessions = StudentSessions(app.state.learning)
    app.state.conversations = ConversationStore()
    PRACTICE_STORE.reset()
    app.state.runs = RunManager(settings, app.state.session)
    app.state.model_config = ModelConfigStore(settings, persist_path=settings.log_dir / "model-config.local.json")
    app.state.model_resolver = None
    app.state.model_probe = None
    app.state.model_transport = send_model_request
    try:
        app.state.speech = SpeechService(settings)
    except Exception:
        app.state.speech = None
    try:
        app.state.moderation = ModerationService(settings)
    except Exception:
        app.state.moderation = None

    @app.middleware("http")
    async def guard_local_api(request: Request, call_next):
        path = request.url.path
        if path.startswith(("/api/v1/tutor/model-config", "/api/v1/speech/")):
            try:
                if request.method == "POST":
                    require_local_same_origin(request)
            except ApiError as exc:
                response = JSONResponse(status_code=exc.spec.http_status, content=fail(exc.code))
            else:
                response = await call_next(request)
            response.headers["Cache-Control"] = "no-store"
            return response
        return await call_next(request)

    @app.exception_handler(ApiError)
    def handle_api_error(request: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(status_code=exc.spec.http_status, content=fail(exc.code, exc.block_id, exc.message))

    @app.exception_handler(RequestValidationError)
    def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content=fail("PROGRAM_SCHEMA_INVALID", message="请求里有多余或缺失的信息，检查一下再试。"),
        )

    app.include_router(build_router())

    if FRONTEND_DIR.exists():
        app.mount("/assets", FrontendFiles(directory=FRONTEND_DIR), name="frontend-assets")
        app.mount("/", FrontendFiles(directory=FRONTEND_DIR, html=True), name="frontend")

    return app


app = create_app()
