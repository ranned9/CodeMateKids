"""审核结论映射：放行、拦截、降级三态，命中片段不出模块。"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from backend.infra.config import load_settings
from backend.service.moderation import ModerationService, Verdict

CREDENTIALS = {
    "CMK_MODERATION_REGION": "cn-north-4",
    "CMK_MODERATION_PROJECT_ID": "proj-1",
    "CMK_MODERATION_AK": "ak-1",
    "CMK_MODERATION_SK": "sk-1",
}

# 命中原文的标记：任何对外结构里出现它，都说明泄露了待检文本。
SEGMENT_MARKER = "这是孩子说的原话"


class FakeClient:
    def __init__(self, response=None, exc: BaseException | None = None) -> None:
        self.response = response
        self.exc = exc
        self.calls: list[object] = []

    def run_text_moderation(self, request):
        self.calls.append(request)
        if self.exc is not None:
            raise self.exc
        return self.response


class CloudError(Exception):
    def __init__(self, status_code=None, error_code: str = "", request_id: str = "") -> None:
        super().__init__("cloud")
        self.status_code = status_code
        self.error_code = error_code
        self.request_id = request_id


def _response(suggestion: str = "pass", labels: tuple[str, ...] = (), request_id: str = "req-trace-1"):
    details = [
        SimpleNamespace(suggestion=suggestion, label=label, confidence=0.9, segments=[SEGMENT_MARKER])
        for label in labels
    ]
    return SimpleNamespace(
        request_id=request_id,
        result=SimpleNamespace(
            suggestion=suggestion,
            label=labels[0] if labels else "normal",
            details=details,
        ),
    )


def _service(monkeypatch, client, *, credentials: bool = True) -> ModerationService:
    monkeypatch.setattr(ModerationService, "_build_client", lambda self: client)
    monkeypatch.setattr(ModerationService, "_build_request", lambda self, text: text)
    env = CREDENTIALS if credentials else {}
    return ModerationService(load_settings(env))


def test_passing_text_is_allowed(monkeypatch) -> None:
    client = FakeClient(_response("pass", ("abuse",)))
    verdict = _service(monkeypatch, client).check("为什么海龟走了三步？")
    assert verdict.ok is True
    assert verdict.blocking is False
    assert verdict.degraded is False
    assert client.calls == ["为什么海龟走了三步？"]


def test_blocked_text_is_not_allowed(monkeypatch) -> None:
    client = FakeClient(_response("block", ("abuse",)))
    verdict = _service(monkeypatch, client).check("滚开")
    assert verdict.ok is False
    assert verdict.blocking is True
    assert verdict.labels == ("abuse",)


def test_review_is_treated_as_blocking(monkeypatch) -> None:
    """儿童产品宁可少说一句：review 不放到界面。"""
    client = FakeClient(_response("review", ("ad",)))
    verdict = _service(monkeypatch, client).check("加我微信")
    assert verdict.blocking is True


def test_hit_segments_never_leave_the_module(monkeypatch) -> None:
    client = FakeClient(_response("block", ("abuse", "contraband")))
    verdict = _service(monkeypatch, client).check("滚开")
    assert SEGMENT_MARKER not in repr(verdict)
    assert SEGMENT_MARKER not in str(verdict)
    assert verdict.labels == ("abuse", "contraband")


def test_normal_label_is_dropped(monkeypatch) -> None:
    client = FakeClient(_response("pass", ()))
    assert _service(monkeypatch, client).check("你好").labels == ()


@pytest.mark.parametrize(
    ("exc", "category"),
    [
        (CloudError(429), "throttled"),
        (CloudError(401), "auth"),
        (RuntimeError("boom"), "upstream"),
        (TimeoutError("slow"), "timeout"),
    ],
)
def test_upstream_failures_degrade_without_raising(monkeypatch, exc, category) -> None:
    client = FakeClient(_response("block", ("abuse",)), exc=exc)
    verdict = _service(monkeypatch, client).check("滚开")
    assert verdict.ok is True
    assert verdict.degraded is True
    assert verdict.blocking is False
    assert verdict.error == category


def test_unconfigured_service_has_no_opinion(monkeypatch) -> None:
    """没配凭据是「没开启」，不是「开着但不可信」：调用方不应收紧。"""
    client = FakeClient(_response("block", ("abuse",)))
    verdict = _service(monkeypatch, client, credentials=False).check("滚开")
    assert verdict.suggestion == "unavailable"
    assert verdict.ok is True
    assert verdict.degraded is False
    assert verdict.blocking is False
    assert client.calls == []


def test_empty_text_is_not_sent_upstream(monkeypatch) -> None:
    client = FakeClient(_response("block", ("abuse",)))
    verdict = _service(monkeypatch, client).check("")
    assert verdict.suggestion == "pass"
    assert client.calls == []


def test_trace_id_is_captured_on_success(monkeypatch) -> None:
    service = _service(monkeypatch, FakeClient(_response("pass", (), request_id="trace-42")))
    service.check("你好")
    assert service.last_cloud_trace_id == "trace-42"


def test_error_code_and_trace_survive_failure(monkeypatch) -> None:
    exc = CloudError(400, error_code="0402", request_id="trace-fail")
    service = _service(monkeypatch, FakeClient(_response("pass"), exc=exc))
    service.check("你好")
    assert service.last_cloud_error_code == "0402"
    assert service.last_cloud_trace_id == "trace-fail"


def test_verdict_blocking_requires_both_flags() -> None:
    assert Verdict(ok=False, suggestion="block").blocking is True
    assert Verdict(ok=False, suggestion="degraded", degraded=True).blocking is False
    assert Verdict(ok=True, suggestion="pass").blocking is False
