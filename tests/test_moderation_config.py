"""内容审核配置矩阵：凭证四组合、区域校验、构造失败、启动投影与凭证不出站。"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.infra.config import load_settings
from backend.infra.logging import tail_logs
from backend.service.moderation import ModerationService

MODERATION_CREDENTIALS = {
    "CMK_MODERATION_REGION": "cn-north-4",
    "CMK_MODERATION_PROJECT_ID": "proj-moderation-1",
    "CMK_MODERATION_AK": "ak-moderation-value",
    "CMK_MODERATION_SK": "sk-moderation-value",
}


def _env(tmp_path, **overrides) -> dict:
    env = {
        "CMK_LOG_DIR": str(tmp_path / "logs"),
        "CMK_LEARNING_DB_PATH": str(tmp_path / "data" / "learning.sqlite3"),
        "CMK_COURSE_DIR": str(tmp_path / "content"),
    }
    env.update(MODERATION_CREDENTIALS)
    env.update(overrides)
    return env


def test_all_missing_credentials_disable_moderation() -> None:
    service = ModerationService(load_settings({}))
    assert service.available is False
    assert service.disabled_reason == "incomplete_credentials"


@pytest.mark.parametrize("drop", ["CMK_MODERATION_PROJECT_ID", "CMK_MODERATION_AK", "CMK_MODERATION_SK"])
def test_partial_credentials_equal_unconfigured(tmp_path, drop) -> None:
    env = _env(tmp_path)
    env.pop(drop)
    service = ModerationService(load_settings(env))
    assert service.available is False
    assert service.disabled_reason == "incomplete_credentials"


@pytest.mark.parametrize("region", ["cn-south-1", "ap-southeast-1", "us-east-1"])
def test_unsupported_region_disables_moderation(tmp_path, region) -> None:
    service = ModerationService(load_settings(_env(tmp_path, CMK_MODERATION_REGION=region)))
    assert service.available is False
    assert service.disabled_reason == "region_unsupported"


def test_empty_region_falls_back_to_default(tmp_path) -> None:
    env = _env(tmp_path, CMK_MODERATION_REGION="   ")
    settings = load_settings(env)
    assert settings.moderation_region == "cn-north-4"


def test_client_init_failure_disables_but_starts(tmp_path, monkeypatch) -> None:
    def broken(_self):
        raise RuntimeError("sdk exploded")

    monkeypatch.setattr(ModerationService, "_build_client", broken)
    app = create_app(load_settings(_env(tmp_path)))
    assert app.state.moderation.available is False
    assert app.state.moderation.disabled_reason == "client_init_failed"


def test_missing_sdk_disables_but_starts(tmp_path, monkeypatch) -> None:
    """缺 SDK 只停用审核；应用必须照常启动（spec 4.5.6 工具链解耦）。"""

    def missing(_self):
        raise ImportError("No module named 'huaweicloudsdkmoderation'")

    monkeypatch.setattr(ModerationService, "_build_client", missing)
    app = create_app(load_settings(_env(tmp_path)))
    assert app.state.moderation.available is False
    with TestClient(app) as client:
        data = client.get("/api/v1/startup/check").json()["data"]
        assert data["tutorModerationEnabled"] is False


def test_complete_credentials_enable_moderation(tmp_path) -> None:
    pytest.importorskip("huaweicloudsdkmoderation")
    app = create_app(load_settings(_env(tmp_path)))
    assert app.state.moderation.available is True
    assert app.state.moderation.disabled_reason == ""
    with TestClient(app) as client:
        data = client.get("/api/v1/startup/check").json()["data"]
        assert data["tutorModerationEnabled"] is True


def test_unconfigured_startup_projects_false(tmp_path) -> None:
    with TestClient(create_app(load_settings(_env(tmp_path) | {
        "CMK_MODERATION_PROJECT_ID": "",
        "CMK_MODERATION_AK": "",
        "CMK_MODERATION_SK": "",
    }))) as client:
        data = client.get("/api/v1/startup/check").json()["data"]
        assert data["tutorModerationEnabled"] is False


def test_no_credential_leakage_in_state_or_response(tmp_path) -> None:
    pytest.importorskip("huaweicloudsdkmoderation")
    app = create_app(load_settings(_env(tmp_path)))
    service = app.state.moderation
    for source in (repr(service), str(service), str(service.disabled_reason), str(service.available)):
        assert "ak-moderation-value" not in source
        assert "sk-moderation-value" not in source
        assert "proj-moderation-1" not in source
    with TestClient(app) as client:
        body = client.get("/api/v1/startup/check").text
        assert "ak-moderation-value" not in body
        assert "sk-moderation-value" not in body


def test_disabled_reason_written_at_startup(tmp_path) -> None:
    settings = load_settings({
        "CMK_LOG_DIR": str(tmp_path / "logs"),
        "CMK_LEARNING_DB_PATH": str(tmp_path / "data" / "learning.sqlite3"),
        "CMK_COURSE_DIR": str(tmp_path / "content"),
    })
    with TestClient(create_app(settings)):
        pass
    records = tail_logs(settings, 20)
    event = next(item for item in records if item.get("event") == "moderation_disabled")
    assert event["category"] == "incomplete_credentials"
    assert event["level"] == "info"


def test_wordlib_settings_are_parsed(tmp_path) -> None:
    settings = load_settings(_env(
        tmp_path,
        CMK_MODERATION_GLOSSARY=" kids-abuse , ",
        CMK_MODERATION_WHITE_GLOSSARY="turtle-terms, road-terms",
        CMK_MODERATION_WORDLIB_VERSION="2026-12-04.1",
    ))
    assert settings.moderation_glossary == ("kids-abuse",)
    assert settings.moderation_white_glossary == ("turtle-terms", "road-terms")
    assert settings.moderation_wordlib_version == "2026-12-04.1"


def test_glossary_names_are_bound_to_the_request(tmp_path) -> None:
    pytest.importorskip("huaweicloudsdkmoderation")
    service = ModerationService(load_settings(_env(
        tmp_path,
        CMK_MODERATION_GLOSSARY="kids-abuse",
        CMK_MODERATION_WHITE_GLOSSARY="turtle-terms",
    )))
    request = service._build_request("把前进放进重复里")
    assert request.body.event_type == "comment"
    assert request.body.glossary_names == ["kids-abuse"]
    assert request.body.white_glossary_names == ["turtle-terms"]
    assert request.body.data.text == "把前进放进重复里"


def test_glossary_absent_leaves_request_fields_empty(tmp_path) -> None:
    pytest.importorskip("huaweicloudsdkmoderation")
    service = ModerationService(load_settings(_env(tmp_path)))
    request = service._build_request("你好")
    assert request.body.glossary_names is None
    assert request.body.white_glossary_names is None


@pytest.mark.parametrize(
    ("exc", "expected"),
    [
        (TimeoutError("x"), "timeout"),
        (ConnectionError("x"), "connection"),
        (SimpleNamespace(status_code=401), "auth"),
        (SimpleNamespace(status_code=403), "auth"),
        (SimpleNamespace(status_code=429), "throttled"),
        (SimpleNamespace(status_code=400), "request"),
        (SimpleNamespace(status_code=500), "upstream"),
        (RuntimeError("x"), "upstream"),
    ],
)
def test_classify_maps_sdk_failures(exc, expected) -> None:
    assert ModerationService._classify(exc) == expected


def test_error_code_and_request_id_are_captured() -> None:
    exc = SimpleNamespace(status_code=400, error_code="0402", request_id="req-mod-1")
    assert ModerationService._error_code(exc) == "0402"
    assert ModerationService._exception_trace_id(exc) == "req-mod-1"
