"""模型出题文本的出站审核：命中或审核不可信时整题丢弃，交本地生成器。"""

from __future__ import annotations

from backend.infra.logging import tail_logs
from backend.service import practice_agent
from backend.service.course import load_course
from backend.service.moderation import Verdict
from backend.service.practice_agent import build_practice, local_spec
from tests.test_classroom_chat import _post


class FakeModeration:
    def __init__(self, verdict: Verdict) -> None:
        self.verdict = verdict
        self.texts: list[str] = []

    def check(self, text: str) -> Verdict:
        self.texts.append(text)
        return self.verdict


def _stub_verify(task, reference, registry=None):
    return {"ok": True, "criteria": [], "trace": {"actions": []}, "reason": "", "detail": "", "runs": 1}


def _build(settings, monkeypatch, moderation, seed=3):
    bundle = load_course(settings)
    source = bundle.tasks["main"]
    monkeypatch.setattr(practice_agent, "model_spec", lambda *args, **kwargs: local_spec(source, 2, 7))
    return bundle, source, build_practice(
        bundle=bundle, source_task=source, difficulty=2, practice_id="practice-mod-01",
        model_deps=object(), moderation=moderation, seed=seed, verify_fn=_stub_verify,
    )


def test_blocked_model_proposal_falls_back_to_local(settings, monkeypatch) -> None:
    moderation = FakeModeration(Verdict(ok=False, suggestion="block", labels=("abuse",)))
    bundle, _, built = _build(settings, monkeypatch, moderation)
    spec = local_spec(bundle.tasks["main"], 2, 7)

    assert built["origin"] == "local"
    assert {"stage": "moderation", "origin": "model", "code": "blocked"} in built["rejects"]
    assert moderation.texts, "模型题的可见文字必须送审"
    assert spec["title"] in moderation.texts[0]
    assert spec["objective"] in moderation.texts[0]
    assert all(hint["promptText"] in moderation.texts[0] for hint in spec["hintLadder"])


def test_degraded_moderation_also_drops_model_proposal(settings, monkeypatch) -> None:
    moderation = FakeModeration(Verdict(ok=True, suggestion="degraded", degraded=True, error="timeout"))
    _, _, built = _build(settings, monkeypatch, moderation)

    assert built["origin"] == "local"
    assert {"stage": "moderation", "origin": "model", "code": "unavailable"} in built["rejects"]


def test_unconfigured_moderation_keeps_model_proposal(settings, monkeypatch) -> None:
    moderation = FakeModeration(Verdict(ok=True, suggestion="unavailable"))
    _, _, built = _build(settings, monkeypatch, moderation)

    assert built["origin"] == "model"
    assert not [item for item in built["rejects"] if item.get("stage") == "moderation"]


def test_local_only_proposal_never_calls_moderation(settings, monkeypatch) -> None:
    moderation = FakeModeration(Verdict(ok=False, suggestion="block"))
    bundle = load_course(settings)
    built = build_practice(
        bundle=bundle, source_task=bundle.tasks["main"], difficulty=2, practice_id="practice-mod-02",
        model_deps=None, moderation=moderation, seed=5, verify_fn=_stub_verify,
    )

    assert built["origin"] == "local"
    assert moderation.texts == [], "本地生成器出的题不经过云端审核"


def test_practice_route_logs_moderation_fallback(client, app, settings, monkeypatch) -> None:
    bundle = load_course(settings)
    monkeypatch.setattr(practice_agent, "model_spec", lambda *args, **kwargs: local_spec(bundle.tasks["main"], 2, 7))
    monkeypatch.setattr("backend.api.routers.practices._model_deps", lambda request: object())
    app.state.moderation = FakeModeration(Verdict(ok=False, suggestion="block"))

    created = _post(client, app, "practices", {"taskId": "main", "difficulty": 2})

    assert created["mode"] == "local"
    record = next(item for item in tail_logs(settings, 50) if item.get("event") == "practice_moderation")
    assert record["category"] == "blocked"
    assert record["level"] == "warn"
    assert "practice" in record["requestId"]
