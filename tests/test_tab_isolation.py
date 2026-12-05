"""标签页隔离：运行槽、教学状态与证据按标签页分开，学习档案仍然共用一份。"""

from __future__ import annotations

import threading

from backend.service.run import MAX_CONCURRENT_RUNS, RunManager
from tests.helpers import simple_program
from tests.test_teaching import _browser_headers

TAB_A = "tab-" + "a" * 32
TAB_B = "tab-" + "b" * 32
TAB_C = "tab-" + "c" * 32


def _headers(app, tab):
    headers = _browser_headers(app)
    if tab is not None:
        headers["X-CMK-Tab-Id"] = tab
    return headers


def _submit(client, app, tab, request_id, program=None):
    program = program or simple_program()
    body = {
        "protocolVersion": 1,
        "requestId": request_id,
        "cancelToken": f"token-{request_id}",
        "target": {"language": "python", "version": "3.12"},
        "program": program,
        "courseRef": program["courseRef"],
        "taskId": program["courseRef"]["taskId"],
        "mode": "demo",
    }
    return client.post("/api/v1/runs", json=body, headers=_headers(app, tab))


def _hold_runs(monkeypatch, release: threading.Event) -> None:
    """把真正执行挂起，让运行槽保持占用。"""

    def hold(self, context, program, limits):
        release.wait(5)
        context.finish()

    monkeypatch.setattr(RunManager, "_execute", hold)


def test_tabs_share_profile_but_not_teaching_state(app) -> None:
    sessions = app.state.student_sessions
    default = app.state.session
    first = sessions.get_tab(None, TAB_A, default)
    second = sessions.get_tab(None, TAB_B, default)

    assert first is not second
    assert first.session_key != second.session_key
    # 记忆与档案归属照抄默认会话：跨题学习观察仍然写本机唯一档案。
    assert first.student_id == default.student_id
    assert first.memory is default.memory
    assert first.local_profile == default.local_profile
    # 教学状态与会话证据各归各的。
    assert first.teaching is not second.teaching
    assert sessions.get_tab(None, TAB_A, default) is first


def test_malformed_tab_id_falls_back_to_shared_session(monkeypatch, client, app) -> None:
    release = threading.Event()
    _hold_runs(monkeypatch, release)
    try:
        # 不合法 id 不建会话槽：它和共享会话抢同一个运行槽。
        assert _submit(client, app, "tab-not-hex", "run-bad-tab").status_code == 200
        shared = _submit(client, app, None, "run-shared-after-bad")
        assert shared.status_code == 409
        assert shared.json()["error"]["code"] == "RUN_IN_PROGRESS"
    finally:
        release.set()


def test_tab_query_parameter_is_honoured_like_header(monkeypatch, client, app) -> None:
    """事件流是 EventSource，带不了头，所以查询串上的 tab 必须等价于请求头。"""
    release = threading.Event()
    _hold_runs(monkeypatch, release)
    try:
        assert _submit(client, app, TAB_A, "run-query-a1").status_code == 200
        same_tab = _submit(client, app, TAB_A, "run-query-a2")
        assert same_tab.status_code == 409
        assert same_tab.json()["error"]["code"] == "RUN_IN_PROGRESS"
        # SSE 用 ?tab= 认出同一个会话槽（这里只看归属，不读完整事件流）。
        snapshot = client.get(
            f"/api/v1/runs/run-query-a1?tab={TAB_A}", headers=_headers(app, None)
        )
        assert snapshot.status_code == 200
        other = client.get(
            f"/api/v1/runs/run-query-a1?tab={TAB_B}", headers=_headers(app, None)
        )
        assert other.status_code == 404
    finally:
        release.set()


def test_run_slot_is_per_tab(monkeypatch, client, app) -> None:
    release = threading.Event()
    _hold_runs(monkeypatch, release)
    try:
        assert _submit(client, app, TAB_A, "run-slot-a1").status_code == 200
        # 另一个标签页有自己的槽：不会被第一个标签页的运行挡住。
        assert _submit(client, app, TAB_B, "run-slot-b1").status_code == 200
        if MAX_CONCURRENT_RUNS <= 2:
            # 同一台机器同时最多 MAX_CONCURRENT_RUNS 个 Worker。
            blocked = _submit(client, app, TAB_C, "run-slot-c1")
            assert blocked.status_code == 409
            assert blocked.json()["error"]["code"] == "RUN_IN_PROGRESS"
        # 同一个标签页的第二个运行仍然被自己挡住。
        again = _submit(client, app, TAB_A, "run-slot-a2")
        assert again.status_code == 409
        assert again.json()["error"]["code"] == "RUN_IN_PROGRESS"
    finally:
        release.set()


def test_events_stream_accepts_tab_query(client, app) -> None:
    """前端的真实路径：运行用请求头提交，事件流用 ?tab= 订阅。"""
    assert _submit(client, app, TAB_A, "run-stream-a").status_code == 200
    own = client.get(f"/api/v1/runs/run-stream-a/events?tab={TAB_A}", headers=_headers(app, None))
    assert own.status_code == 200
    assert "event: result" in own.text
    other = client.get(f"/api/v1/runs/run-stream-a/events?tab={TAB_B}", headers=_headers(app, None))
    assert other.status_code == 404


def test_run_is_invisible_from_another_tab(monkeypatch, client, app) -> None:
    release = threading.Event()
    _hold_runs(monkeypatch, release)
    try:
        assert _submit(client, app, TAB_A, "run-iso-a").status_code == 200
        assert client.get("/api/v1/runs/run-iso-a", headers=_headers(app, TAB_B)).status_code == 404
        assert client.get("/api/v1/runs/run-iso-a/events", headers=_headers(app, TAB_B)).status_code == 404
        assert client.get("/api/v1/runs/run-iso-a", headers=_headers(app, TAB_A)).status_code == 200
    finally:
        release.set()
