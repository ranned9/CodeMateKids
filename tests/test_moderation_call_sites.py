"""内容审核在辅导回合里的两个调用点：入站放松、出站收紧。

替身只替换 `app.state.moderation`，其余走真实路由、真实课堂编排与真实日志，
以便同时验证「不新增错误码」「命中不落库」「日志不含原文」三条约束。
"""

from __future__ import annotations

import json
from pathlib import Path

from backend.service.moderation import Verdict
from backend.tutor.classroom import SAFE_REDIRECT_TEXT
from tests.test_classroom_chat import _chat, _program, _progress, _scope, _student
from tests.test_teaching import _browser_headers, _enable_web_model

ABUSE_INPUT = "滚开别烦我"
LESSON_QUESTION = "为什么重复次数不对"
BLOCK_MARKER = "屏蔽标记"
DEGRADE_MARKER = "降级标记"


def _frame(data: dict) -> bytes:
    return json.dumps({
        "choices": [{"message": {"content": json.dumps(data, ensure_ascii=False)}, "finish_reason": "stop"}],
    }).encode()


def _upstream(model_message: str):
    def transport(request, *_):
        context = json.loads(request["messages"][1]["content"])
        if context.get("connectionTest"):
            return _frame({"status": "ok"})
        return _frame({"message": model_message})
    return transport


class FakeModeration:
    """按子串判定命中：同一句假回复里既能测放行也能测拦截。"""

    def __init__(self, *, blocked: tuple[str, ...] = (), degraded: tuple[str, ...] = (),
                 labels: tuple[str, ...] = ("abuse",)) -> None:
        self.blocked = blocked
        self.degraded = degraded
        self.labels = labels
        self.seen: list[str] = []

    def check(self, text: str) -> Verdict:
        self.seen.append(text)
        if any(marker in text for marker in self.degraded):
            return Verdict(ok=True, suggestion="degraded", degraded=True, error="timeout")
        if any(marker in text for marker in self.blocked):
            return Verdict(ok=False, suggestion="block", labels=self.labels)
        return Verdict(ok=True, suggestion="pass")


def test_inbound_block_falls_back_to_neutral_turn(client, app) -> None:
    fake = FakeModeration(blocked=(ABUSE_INPUT,))
    app.state.moderation = fake
    student = _student(client, app, "安安")
    scope = _scope(client, "main", "moderation-inbound")
    snapshot = _program("main", 3, 1)

    reply = _chat(client, app, scope, snapshot, "turn-abuse", ABUSE_INPUT, student=student)

    assert reply["message"] == "我们可以聊聊你正在做的事。"
    assert reply["action"] == "conversation"
    assert reply["mode"] == "mock"
    assert reply["fallbackReason"] is None
    assert fake.seen == [ABUSE_INPUT]
    # 命中不进学习证据：这条输入没有被当成学习线索。
    assert _progress(client, app, student) == []


def test_inbound_pass_keeps_teaching_reply(client, app) -> None:
    fake = FakeModeration()
    app.state.moderation = fake
    student = _student(client, app, "安安")
    scope = _scope(client, "main", "moderation-pass")
    snapshot = _program("main", 3, 1)

    reply = _chat(client, app, scope, snapshot, "turn-pass", LESSON_QUESTION, student=student)

    assert reply["action"] != "conversation"
    assert reply["mode"] == "mock"
    assert fake.seen == [LESSON_QUESTION]


def test_outbound_block_replaces_model_reply(client, app) -> None:
    _enable_web_model(client, app, _upstream(f"先看看{BLOCK_MARKER}这一步。"))
    fake = FakeModeration(blocked=(BLOCK_MARKER,))
    app.state.moderation = fake
    student = _student(client, app, "安安")
    scope = _scope(client, "main", "moderation-outbound")
    snapshot = _program("main", 3, 1)

    reply = _chat(client, app, scope, snapshot, "turn-out", "为什么走了 3 步", student=student)

    assert reply["message"] == SAFE_REDIRECT_TEXT
    assert reply["fallbackReason"] == "moderation_blocked"
    assert reply["mode"] == "mock"
    assert BLOCK_MARKER not in reply["message"]
    # 入站一次 + 出站一次，方向互不替代。
    assert len(fake.seen) == 2


def test_outbound_degraded_falls_back_to_local_reply(client, app) -> None:
    _enable_web_model(client, app, _upstream(f"先看看{DEGRADE_MARKER}这一步。"))
    app.state.moderation = FakeModeration(degraded=(DEGRADE_MARKER,))
    student = _student(client, app, "安安")
    scope = _scope(client, "main", "moderation-degraded")
    snapshot = _program("main", 3, 1)

    reply = _chat(client, app, scope, snapshot, "turn-degraded", "为什么走了 3 步", student=student)

    assert reply["mode"] == "mock"
    assert reply["fallbackReason"] == "moderation_unavailable"
    assert reply["message"] and reply["message"] != SAFE_REDIRECT_TEXT
    assert DEGRADE_MARKER not in reply["message"]


def test_outbound_never_runs_for_local_replies(client, app) -> None:
    fake = FakeModeration()
    app.state.moderation = fake
    student = _student(client, app, "安安")
    scope = _scope(client, "main", "moderation-local")
    snapshot = _program("main", 3, 1)

    reply = _chat(client, app, scope, snapshot, "turn-local", LESSON_QUESTION, student=student)

    assert reply["mode"] == "mock"
    # 只审了孩子的输入；课包生成的本地回复不用付审核费用。
    assert fake.seen == [LESSON_QUESTION]
    assert reply["message"] not in fake.seen


def test_safety_log_carries_verdict_but_not_text(client, app, settings) -> None:
    from backend.infra.logging import tail_logs

    _enable_web_model(client, app, _upstream(f"先看看{BLOCK_MARKER}这一步。"))
    app.state.moderation = FakeModeration(blocked=(BLOCK_MARKER,), labels=("abuse", "ad"))
    student = _student(client, app, "安安")
    scope = _scope(client, "main", "moderation-log")
    snapshot = _program("main", 3, 1)

    _chat(client, app, scope, snapshot, "turn-log", "为什么走了 3 步", student=student)

    record = next(item for item in tail_logs(settings, 50) if item.get("event") == "tutor_safety")
    assert record["safetyDirection"] == "outbound"
    assert record["safetySuggestion"] == "block"
    assert record["safetyLabels"] == "abuse,ad"
    assert record["safetyDegraded"] is False

    raw = (Path(settings.log_dir) / "run.jsonl").read_text(encoding="utf-8")
    assert BLOCK_MARKER not in raw
    assert "为什么走了 3 步" not in raw


def test_startup_projects_moderation_flag(client, app) -> None:
    app.state.moderation.available = True
    data = client.get("/api/v1/startup/check", headers=_browser_headers(app)).json()["data"]
    assert data["tutorModerationEnabled"] is True


def test_unconfigured_moderation_does_not_touch_model_replies(client, app) -> None:
    """模型已启用、审核没配：出站必须原样放行。

    这是最常见的演示状态——配了盘古但没开通 Moderation。出站钩子如果在这里
    把 `unavailable` 当成「不可信」，每条模型回复都会被换成预置回复，课就废了。
    """
    assert app.state.moderation.available is False
    _enable_web_model(client, app, _upstream("先看看重复次数这一步。"))
    student = _student(client, app, "安安")
    scope = _scope(client, "main", "moderation-unconfigured-model")
    snapshot = _program("main", 3, 1)

    reply = _chat(client, app, scope, snapshot, "turn-model-off", LESSON_QUESTION, student=student)

    assert reply["mode"] == "model"
    assert reply["fallbackReason"] is None
    assert reply["message"] == "先看看重复次数这一步。"


def test_unconfigured_moderation_leaves_chat_untouched(client, app) -> None:
    """默认未配凭据：不改变任何既有行为，等同没有这一层。"""
    assert app.state.moderation.available is False
    student = _student(client, app, "安安")
    scope = _scope(client, "main", "moderation-off")
    snapshot = _program("main", 3, 1)

    reply = _chat(client, app, scope, snapshot, "turn-off", LESSON_QUESTION, student=student)

    assert reply["action"] != "conversation"
    assert reply["fallbackReason"] in (None, "unconfigured")
