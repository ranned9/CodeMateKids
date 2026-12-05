"""教学增强编排：learning 结构、fail-open 与决策函数。"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
import json

import pytest

from backend.service.teaching import build_learning
from backend.tutor.diagnosis import Facts
from tests.helpers import drain, node, program


def _task(*, square=False) -> dict:
    task = {
        "taskId": "main",
        "successCriteria": [{"check": {"object": "stage", "field": "steps", "op": "eq", "value": 4}}],
    }
    if square:
        task["taskId"] = "transfer-square"
        task["teaching"] = {"goalKind": "square", "suggestedStepsPerMove": 2}
        task["successCriteria"] = [{"check": {"object": "stage", "field": "steps", "op": "eq", "value": 8}}]
    return task


def _square_program() -> dict:
    root = node(
        "b-start",
        "event.start",
        {},
        nxt=node(
            "b-repeat",
            "control.repeat",
            {"times": 4},
            body=[node("b-move", "motion.move", {"steps": 2}), node("b-turn", "motion.turn_left", {"degrees": 90})],
        ),
    )
    return program(root, "transfer-square")


def _events() -> list[dict]:
    return [
        {"seq": 1, "blockId": "b-start", "kind": "block_enter"},
        {"seq": 2, "blockId": "b-start", "kind": "block_exit"},
        {"seq": 3, "blockId": "b-repeat", "kind": "block_enter"},
        {"seq": 4, "blockId": "b-repeat", "kind": "block_exit"},
        {"seq": 5, "blockId": "b-move", "kind": "block_enter"},
        {"seq": 6, "blockId": "b-move", "kind": "block_exit"},
        {"seq": 7, "blockId": "b-turn", "kind": "block_enter"},
        {"seq": 8, "blockId": "b-turn", "kind": "block_exit"},
    ]


def _stage(x=2, y=0, heading=0, moves=1, blocked=0) -> list[dict]:
    return [{"id": "stage", "x": x, "y": y, "heading": heading, "said": "", "moves": moves, "blocked": blocked}]


def test_learning_has_six_keys_and_degrades_cleanly() -> None:
    learning = build_learning(
        program=program(node("b-start", "event.start", {})),
        task=_task(),
        run_result={"status": "completed", "objects": _stage(), "events": []},
    )
    assert learning is not None
    assert set(learning) == {"outcome", "pattern", "facts", "traceQuality", "replay"}
    assert learning["traceQuality"] == "unavailable"
    assert learning["replay"] is None


def test_learning_reports_verified_replay_for_square() -> None:
    learning = build_learning(
        program=_square_program(),
        task=_task(square=True),
        run_result={"status": "completed", "objects": _stage(2, 0, 90, 1, 0), "events": _events()},
    )
    assert learning is not None
    assert learning["traceQuality"] == "verified"
    assert learning["replay"]["actions"][0]["steps"] == 2


def test_learning_fail_open_on_broken_program() -> None:
    learning = build_learning(
        program={"formatVersion": 2, "stacks": "bad"},
        task={"successCriteria": "bad"},
        run_result={"status": "completed", "objects": [], "events": []},
    )
    assert learning is None, "编排异常必须静默降级，不抛异常"


def _learning_scope(client, task, workspace="ws-lesson") -> dict:
    course = client.get("/api/v1/course/demo-loop").json()["data"]
    return {"courseId": "demo-loop", "contentVersion": course["contentVersion"], "taskId": task, "workspaceId": workspace}


def _post(client, path, body) -> dict:
    response = client.post(f"/api/v1/{path}", json=body)
    assert response.status_code == 200, response.json()
    return response.json()["data"]


def _run(client, scope, payload, run_id, seen=()) -> dict:
    _post(client, "runs", {
        "requestId": run_id, "cancelToken": f"token-{run_id}", "taskId": scope["taskId"],
        "target": payload["target"], "courseRef": payload["courseRef"], "program": payload,
        "learningContext": {"scope": scope, "workspaceSource": "task", "seenHintIds": list(seen)},
    })
    frames, result = drain(client, run_id)
    assert sum(name == "result" for name, _ in frames) == 1
    assert result is not None
    return result


def _distance_program(times, steps, outside=False) -> dict:
    move = node("b-move", "motion.move", {"steps": steps})
    repeat = node("b-repeat", "control.repeat", {"times": times}, [] if outside else [move], move if outside else None)
    return program(node("b-start", "event.start", {}, nxt=repeat), "main")


@pytest.mark.parametrize("times,steps,outside,pattern", [
    (2, 2, True, "action_outside_loop"),
    (4, 3, False, "move_steps_mismatch"),
])
def test_api_distinguishes_other_loop_errors(client, times, steps, outside, pattern) -> None:
    scope = _learning_scope(client, "main")
    attempt = _distance_program(times, steps, outside)
    result = _run(client, scope, attempt, "run-loop-case")
    assert result["learning"]["pattern"] == pattern


def test_api_square_fractional_turn_does_not_claim_the_route_is_correct(client) -> None:
    scope = _learning_scope(client, "transfer-square")
    attempt = _square_program()
    attempt["root"]["next"]["body"][1]["inputs"]["degrees"] = 90.5
    result = _run(client, scope, attempt, "run-square-approximate")
    assert result["success"] is False
    assert result["learning"]["routeMet"] is False
    # 写法档只看「有没有在重复一条边」：转角不对不影响这一档，问题交给舞台/路线说。
    assert result["learning"]["structureMet"] is True
    assert any("回到起点" in message for message in result["failures"])
    assert all("路线走对了" not in message for message in result["failures"])


def _browser_headers(app):
    host = f"127.0.0.1:{app.state.settings.port}"
    return {"Host": host, "Origin": f"http://{host}"}


def _enable_web_model(client, app, transport):
    app.state.model_transport = transport
    app.state.model_resolver = lambda host: ["93.184.216.34"]
    headers = _browser_headers(app)
    test = client.post("/api/v1/tutor/model-config/test", headers=headers, json={
        "expectedRevision": 0, "baseUrl": "https://provider.example/v1", "model": "demo-model", "apiKey": "fixture-key",
    })
    assert test.status_code == 200, test.text
    candidate = test.json()["data"]
    enabled = client.post("/api/v1/tutor/model-config/activate", headers=headers, json={
        "expectedRevision": candidate["revision"], "testId": candidate["testId"],
    })
    assert enabled.status_code == 200, enabled.text
    assert enabled.json()["data"]["effectiveMode"] == "model"
    assert "fixture-key" not in enabled.text


def test_learning_is_identical_across_workspaces(client) -> None:
    attempt = _distance_program(2, 1)
    left = _learning_scope(client, "main", "ws-parity-left")
    right = _learning_scope(client, "main", "ws-parity-right")
    first = _run(client, left, attempt, "run-parity-left")
    second = _run(client, right, attempt, "run-parity-right")
    assert first["success"] == second["success"]
    assert first["learning"]["pattern"] == second["learning"]["pattern"]


