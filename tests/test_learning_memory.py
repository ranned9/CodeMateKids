"""本机默认档案：学习观察真的落库，教学取向真的读得到。"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.infra.config import load_settings
from backend.session.learning_store import LOCAL_PROFILE_NAME, LearningStore
from backend.session.store import SessionStore
from backend.tutor.classroom import teaching_approach
from tests.helpers import drain, node, program, submit

SCOPE = {"courseId": "demo-loop", "taskId": "main", "workspaceId": "ws-memory"}


def _loop_move(times: int = 4) -> dict:
    return node(
        "b-start", "event.start", {},
        nxt=node("b-repeat", "control.repeat", {"times": times}, body=[node("b-move", "motion.move", {})]),
    )


def _submit_with_scope(client, payload, request_id: str):
    version = client.get("/api/v1/course").json()["data"]["contentVersion"]
    body = {
        "protocolVersion": 1,
        "requestId": request_id,
        "cancelToken": f"token-{request_id}",
        "target": {"language": "python", "version": "3.12"},
        "program": payload,
        "courseRef": payload["courseRef"],
        "taskId": payload["courseRef"]["taskId"],
        "mode": "demo",
        "learningContext": {
            "scope": {**SCOPE, "contentVersion": version},
            "seenHintIds": [],
            "workspaceSource": "task",
        },
    }
    return client.post("/api/v1/runs", json=body)


def test_local_profile_is_ready(client, app) -> None:
    report = client.get("/api/v1/startup/check").json()["data"]
    assert report["tutorMemoryEnabled"] is True
    assert app.state.local_profile_id
    assert app.state.session.student_id == app.state.local_profile_id
    assert app.state.session.memory is app.state.learning


def test_local_profile_is_reused_on_restart(settings) -> None:
    first = LearningStore(settings.learning_db_path).ensure_local_profile()
    second = LearningStore(settings.learning_db_path).ensure_local_profile()
    assert first["studentId"] == second["studentId"]
    assert first["displayName"] == LOCAL_PROFILE_NAME
    names = [row["displayName"] for row in LearningStore(settings.learning_db_path).list_students()]
    assert names == [LOCAL_PROFILE_NAME]


def test_run_writes_learning_observation(client, app) -> None:
    """工作台不带学生头也要有归属：观察按本机档案落库。"""
    assert _submit_with_scope(client, program(_loop_move(4), "main"), "run-memory-1").status_code == 200
    _, result = drain(client, "run-memory-1")
    assert result["success"] is True
    assert result.get("memorySaved") is not False
    observations = app.state.learning.observations(app.state.local_profile_id, "demo-loop")
    assert observations, "运行观察应当写进本机档案"
    assert observations[0]["kind"] == "run_result"
    assert observations[0]["details"]["outcome"] == "succeeded"


def test_two_independent_tasks_make_the_teacher_step_back(client, app) -> None:
    store = SessionStore(app.state.local_profile_id, app.state.learning)
    for index, task in enumerate(("main", "transfer-square")):
        store.observe(
            f"demo-loop|1.7.0|{task}|ws-{index}", ["kp.loop"], "run", f"run-{index}", "run_result",
            {"status": "completed", "outcome": "succeeded", "pattern": "goal_met",
             "structureMet": True, "support": "none"},
        )
    observations = store.learning_observations("demo-loop", ["kp.loop"])
    assert len(observations) >= 2
    assert teaching_approach(observations) == "independent"


def test_used_help_leads_to_supported_practice(client, app) -> None:
    store = SessionStore(app.state.local_profile_id, app.state.learning)
    store.observe(
        "demo-loop|1.7.0|main|ws-help", ["kp.loop"], "run", "run-help", "run_result",
        {"status": "completed", "outcome": "succeeded", "pattern": "loop_count_mismatch",
         "structureMet": True, "support": "assisted"},
    )
    assert teaching_approach(store.learning_observations("demo-loop", ["kp.loop"])) == "supported_practice"


def test_deleted_database_file_is_rebuilt(settings) -> None:
    """运行中把数据库文件删掉：下一次写入自动重建，不再永久失败。"""
    store = LearningStore(settings.learning_db_path)
    store.ensure_local_profile()
    settings.learning_db_path.unlink()
    profile = store.ensure_local_profile()
    assert settings.learning_db_path.exists()
    store.observe(profile["studentId"], "demo-loop|1.8.0|main|ws-1", ["kp.loop"], "run", "run-x", "run_result",
                  {"status": "completed"})
    assert store.observations(profile["studentId"], "demo-loop")


def test_session_recovers_after_database_is_deleted(settings) -> None:
    """数据库被删后，旧档案不在了：会话重建一条档案并继续记录。"""
    store = LearningStore(settings.learning_db_path)
    session = SessionStore(store.ensure_local_profile()["studentId"], store, local_profile=True)
    session.observe("demo-loop|1.8.0|main|ws-1", ["kp.loop"], "run", "r1", "run_result", {"status": "completed"})
    assert session.memory_available is True

    settings.learning_db_path.unlink()
    session.observe("demo-loop|1.8.0|main|ws-2", ["kp.loop"], "run", "r2", "run_result", {"status": "completed"})
    assert session.memory_available is True, "删库后应当重建档案并继续写入"
    assert session.learning_observations("demo-loop", ["kp.loop"])


def test_constructing_app_does_not_touch_the_database(settings) -> None:
    """只构造 app（导入模块、跑测试）不应该写数据库；档案在服务启动时才绑定。"""
    app = create_app(settings)
    assert app.state.local_profile_id is None
    assert app.state.session.student_id is None
    assert not settings.learning_db_path.exists()


def test_store_failure_does_not_block_startup(tmp_path, monkeypatch) -> None:
    """数据库不可写时启动照常，只是记忆关闭。"""
    env = {
        "CMK_LOG_DIR": str(tmp_path / "logs"),
        "CMK_LEARNING_DB_PATH": str(tmp_path / "data" / "learning.sqlite3"),
        "CMK_COURSE_DIR": str(Path(__file__).resolve().parents[1] / "content" / "demo-loop"),
    }
    settings = load_settings(env)

    def boom(self, display_name: str = LOCAL_PROFILE_NAME):
        from backend.infra.errors import ApiError

        raise ApiError("LEARNING_STORE_UNAVAILABLE")

    monkeypatch.setattr(LearningStore, "ensure_local_profile", boom)
    app = create_app(settings)
    with TestClient(app):
        assert app.state.local_profile_id is None
        assert app.state.session.memory is None
        assert app.state.session.student_id is None
