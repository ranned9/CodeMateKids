"""华为云内容审核 Moderation 封装：构造期可用性三态、调用单点与超时降级。

命中片段与待检原文一律不出本模块。SDK 返回的 ``segments`` 就是命中原文，
对外只暴露「可否放行 / 是否降级 / 类别标签」，因为两者都可能带着孩子的原话
（spec 4.3.3 日志脱敏、4.4.3 不记儿童输入全文）。

服务层只给事实：**入站放松、出站收紧**的策略留在调用点。
入站与出站方向相反，写在同一处就会互相污染。
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from dataclasses import dataclass
from threading import local

from backend.infra.config import MODERATION_REGIONS, Settings

CONNECT_TIMEOUT_SECONDS = 1
READ_TIMEOUT_SECONDS = 1
EXECUTOR_MAX_WORKERS = 2
# 审核坐在辅导回合的关键路径上（spec 4.1.6：首条反馈 ≤3 秒、整轮 ≤8 秒）。
# 文本审核正常在 50–200ms 返回，这里给到 2.25 秒封顶；超时即降级，不拖住课堂。
CALL_TIMEOUT_SECONDS = CONNECT_TIMEOUT_SECONDS + READ_TIMEOUT_SECONDS + 0.25

TEXT_EVENT_TYPE = "comment"
DISABLED_REASONS = ("incomplete_credentials", "region_unsupported", "client_init_failed")

# review 对儿童产品按拦截处理：宁可少说一句，不放过半句。
BLOCKING_SUGGESTIONS = ("review", "block")
NORMAL_LABELS = ("", "normal")


class ModerationServiceError(Exception):
    """审核上游调用失败：类别、错误码与请求 ID 交给调用点脱敏记录。"""

    def __init__(self, category: str, *, error_code: str = "", trace_id: str = "") -> None:
        self.category = category
        self.error_code = error_code
        self.trace_id = trace_id
        super().__init__(category)


@dataclass(frozen=True)
class Verdict:
    """一次审核的结论。不含原文，可直接进日志。

    ``unavailable``（没配凭据，功能整体关闭）与 ``degraded``（配了但这次没答上来）
    必须分开：前者是"没开启"，调用方无动作；后者是"开着但不可信"，调用方要收紧。
    """

    ok: bool
    suggestion: str
    labels: tuple[str, ...] = ()
    degraded: bool = False
    error: str = ""

    @property
    def blocking(self) -> bool:
        return not self.ok and not self.degraded


@dataclass(frozen=True)
class ModerationConfig:
    """凭证四项、区域与词库绑定的只读视图（不做序列化面）。"""

    region: str
    project_id: str
    access_key: str
    secret_key: str
    glossary: tuple[str, ...] = ()
    white_glossary: tuple[str, ...] = ()

    def is_complete(self) -> bool:
        return bool(self.project_id) and bool(self.access_key) and bool(self.secret_key)

    def is_region_supported(self) -> bool:
        return self.region in MODERATION_REGIONS

    def credential_tuple(self) -> tuple[str, str, str]:
        return self.access_key, self.secret_key, self.project_id


class ModerationService:
    """构造期完成凭证/区域/客户端初始化；失败只停用审核，不阻塞应用启动。"""

    def __init__(self, settings: Settings) -> None:
        self._config = ModerationConfig(
            settings.moderation_region,
            settings.moderation_project_id,
            settings.moderation_ak,
            settings.moderation_sk,
            settings.moderation_glossary,
            settings.moderation_white_glossary,
        )
        self._wordlib_version = settings.moderation_wordlib_version
        self._executor = ThreadPoolExecutor(
            max_workers=EXECUTOR_MAX_WORKERS, thread_name_prefix="cmk-moderation"
        )
        self._client = None
        self.available = False
        self.disabled_reason = ""
        self._call_context = local()
        self._initialize()

    def _initialize(self) -> None:
        if not self._config.is_complete():
            self.disabled_reason = "incomplete_credentials"
            return
        if not self._config.is_region_supported():
            self.disabled_reason = "region_unsupported"
            return
        try:
            self._client = self._build_client()
        except Exception:
            self._client = None
            self.disabled_reason = "client_init_failed"
            return
        self.available = True
        self.disabled_reason = ""

    def _build_client(self):
        # SDK 只在函数内 import：缺依赖时停用审核，不能让整个应用起不来。
        from huaweicloudsdkcore.auth.credentials import BasicCredentials
        from huaweicloudsdkcore.http.http_config import HttpConfig
        from huaweicloudsdkmoderation.v3 import ModerationClient
        from huaweicloudsdkmoderation.v3.region.moderation_region import ModerationRegion

        http_config = HttpConfig.get_default_config()
        http_config.timeout = (CONNECT_TIMEOUT_SECONDS, READ_TIMEOUT_SECONDS)
        access_key, secret_key, project_id = self._config.credential_tuple()
        region = ModerationRegion.value_of(self._config.region)
        # endpoints 是「主域名 + .cn 备用域名」的列表，取第一个即主域名。
        endpoint = region.endpoints[0] if region.endpoints else region.endpoint
        return (
            ModerationClient.new_builder()
            .with_credentials(BasicCredentials(access_key, secret_key, project_id))
            .with_endpoint(endpoint)
            .with_http_config(http_config)
            .build()
        )

    def _build_request(self, text: str):
        from huaweicloudsdkmoderation.v3 import RunTextModerationRequest
        from huaweicloudsdkmoderation.v3.model import TextDetectionDataReq, TextDetectionReq

        body = TextDetectionReq(
            event_type=TEXT_EVENT_TYPE,
            data=TextDetectionDataReq(text=text),
        )
        # 课程感知：黑名单词库补充教学红线词，白名单词库放过「海龟」「路口」这类术语。
        if self._config.glossary:
            body.glossary_names = list(self._config.glossary)
        if self._config.white_glossary:
            body.white_glossary_names = list(self._config.white_glossary)
        return RunTextModerationRequest(body=body)

    def check(self, text: str) -> Verdict:
        """单次审核；任何上游问题都收敛成 degraded，绝不抛出。"""
        if not text:
            return Verdict(ok=True, suggestion="pass")
        if not self.available or self._client is None:
            return Verdict(ok=True, suggestion="unavailable")
        try:
            response = self._submit(self._build_request(text))
        except ModerationServiceError as exc:
            self._call_context.trace_id = exc.trace_id
            self._call_context.error_code = exc.error_code
            return Verdict(ok=True, suggestion="degraded", degraded=True, error=exc.category)
        except Exception:
            return Verdict(ok=True, suggestion="degraded", degraded=True, error="upstream")
        self._capture_trace_id(response)
        result = getattr(response, "result", None)
        suggestion = str(getattr(result, "suggestion", None) or "pass").strip().lower() or "pass"
        return Verdict(
            ok=suggestion not in BLOCKING_SUGGESTIONS,
            suggestion=suggestion,
            labels=_labels_of(result),
        )

    def _submit(self, request):
        future = self._executor.submit(self._call, request)
        try:
            return future.result(timeout=CALL_TIMEOUT_SECONDS)
        except FutureTimeoutError as exc:
            future.cancel()
            raise ModerationServiceError("timeout") from exc
        except ModerationServiceError:
            raise
        except Exception as exc:
            raise ModerationServiceError("upstream") from exc

    def _call(self, request):
        try:
            return self._client.run_text_moderation(request)
        except Exception as exc:
            raise self._wrap(exc) from exc

    @property
    def last_cloud_trace_id(self) -> str:
        return getattr(self._call_context, "trace_id", "")

    @property
    def last_cloud_error_code(self) -> str:
        return getattr(self._call_context, "error_code", "")

    @property
    def wordlib_version(self) -> str:
        return self._wordlib_version

    @property
    def glossary(self) -> tuple[str, ...]:
        return self._config.glossary

    @property
    def white_glossary(self) -> tuple[str, ...]:
        return self._config.white_glossary

    def _capture_trace_id(self, response) -> None:
        self._call_context.trace_id = str(
            getattr(response, "request_id", None)
            or getattr(response, "x_request_id", None)
            or ""
        )
        self._call_context.error_code = ""

    def _wrap(self, exc: Exception) -> ModerationServiceError:
        """把 SDK 异常收敛为可脱敏记录的类别 + 错误码 + 云端请求 ID。"""
        return ModerationServiceError(
            self._classify(exc),
            error_code=self._error_code(exc),
            trace_id=self._exception_trace_id(exc),
        )

    @staticmethod
    def _classify(exc: Exception) -> str:
        name = type(exc).__name__.lower()
        if "timeout" in name:
            return "timeout"
        if "connection" in name or "connect" in name or "unreachable" in name or "ssl" in name:
            return "connection"
        status = getattr(exc, "status_code", None)
        if status in (401, 403):
            return "auth"
        if status == 429:
            return "throttled"
        if isinstance(status, int) and 400 <= status < 500:
            return "request"
        return "upstream"

    @staticmethod
    def _error_code(exc: Exception) -> str:
        """Moderation 业务错误码（如 0402）；不含错误正文，可进脱敏日志。"""
        return str(getattr(exc, "error_code", "") or "")[:64]

    @staticmethod
    def _exception_trace_id(exc: Exception) -> str:
        """失败响应里的云端请求 ID；成功路径走 _capture_trace_id。"""
        return str(getattr(exc, "request_id", "") or "")[:128]


def _labels_of(result) -> tuple[str, ...]:
    """只取类别标签；``segments`` 是命中原文，出了本模块一律不带。"""
    found = {
        str(getattr(item, "label", "") or "").strip().lower()
        for item in (getattr(result, "details", None) or [])
    }
    found.add(str(getattr(result, "label", "") or "").strip().lower())
    return tuple(sorted(item for item in found if item not in NORMAL_LABELS))
