"""临时练习：出题、验题、归属、判题与正式档案隔离。"""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from backend.domain.practice import PracticeError, compile_task, public_task, structure_failures
from backend.infra.logging import tail_logs
from backend.service.course import load_course
from backend.service.practice_agent import _crossroad_spec, build_practice, local_spec, practice_theme
from backend.service.practice_verify import _attribution, verify
from backend.session.practice_store import PRACTICE_STORE
from tests.helpers import drain, node, program, submit
from tests.test_classroom_chat import _post
from tests.test_teaching import _browser_headers, _distance_program, _learning_scope
from tests.test_teaching import _run as _run_with_scope

GUEST_A = "guest-" + "a" * 32
GUEST_B = "guest-" + "b" * 32


def _create(client, app, task: str = "main", student: str | None = None, status: int = 200, **extra):
    return _post(client, app, "practices", {"taskId": task, **extra}, student, status)


def _open(client, app, practice_id: str, student: str | None = None, status: int = 200):
    headers = _browser_headers(app)
    if student:
        headers["X-CMK-Student-Id"] = student
    reply = client.get(f"/api/v1/practices/{practice_id}", headers=headers)
    assert reply.status_code == status, reply.text
    payload = reply.json()
    return payload["data"] if status == 200 else payload["error"]


def _target_steps(task: dict) -> int:
    for item in task["successCriteria"]:
        if item["check"]["field"] == "moves":
            return int(item["check"]["value"])
    raise AssertionError("练习没有前进次数条件")


def _loop_program(task_id: str, times: int) -> dict:
    return program(
        node("p-start", "event.start", {}, nxt=node(
            "p-loop", "control.repeat", {"times": times}, body=[node("p-move", "motion.move", {})],
        )),
        task_id,
    )


def _flat_program(task_id: str, steps: int) -> dict:
    """同样是走 `steps` 步，但不用循环：用来验证"结果对、写法不同"的处理。"""
    current = node(f"p-move-{steps - 1}", "motion.move", {})
    for index in reversed(range(steps - 1)):
        current = node(f"p-move-{index}", "motion.move", {}, nxt=current)
    return program(node("p-start", "event.start", {}, nxt=current), task_id)


def _run(client, snapshot: dict, request_id: str) -> dict:
    reply = submit(client, snapshot, request_id)
    assert reply.status_code == 200, reply.text
    _, result = drain(client, request_id)
    assert result is not None
    return result


def test_build_practice_publishes_only_after_verification(settings) -> None:
    bundle = load_course(settings)
    built = build_practice(
        bundle=bundle, source_task=bundle.tasks["main"], difficulty=2,
        practice_id="practice-unit01", model_deps=None, seed=7,
    )
    task = built["task"]
    assert task["taskId"] == "practice-unit01"
    assert task["practice"]["sourceTaskId"] == "main"
    assert task["teaching"]["badge"] == "相似题"
    assert task["successCriteria"], "判题条件必须由验题反推"
    descriptions = [item["description"] for item in task["successCriteria"]]
    assert all("舞台的" not in text for text in descriptions), "完成标准要写给孩子看，不能出现字段名"
    assert descriptions[0].endswith(("到达终点", "步")) or "回到起点" in descriptions[0]
    steps = _target_steps(task)
    assert [(item["kind"], item["containers"]) for item in task["practiceJudge"]["trace"]["actions"]] == [
        ("motion.move", ["control.repeat"]),
    ] * steps
    assert built["report"]["ok"] is True
    assert "practiceJudge" not in public_task(task)


def test_practice_route_publishes_verified_task(client, app) -> None:
    created = _create(client, app)
    assert created["status"] == "ready"
    offer = created["offer"]
    assert offer["sourceTaskId"] == "main"
    assert offer["title"] and offer["summary"]
    opened = _open(client, app, created["practiceId"])
    task = opened["task"]
    assert task["practice"]["sourceTaskId"] == "main"
    assert task["initialProgram"]["courseRef"]["taskId"] == created["practiceId"]
    assert "practiceJudge" not in task


def test_practice_created_log_splits_verify_timing(client, app, settings) -> None:
    """出题日志必须把验题耗时与 Worker 运行次数单独记下来。

    端到端 `durationMs` 含查重、编译与候选重试，不能拿来当「单题验题耗时」；
    正文里写的秒数要能按 `verifyElapsedMs` 复核。
    """
    created = _create(client, app)
    assert created["status"] == "ready"
    record = next(
        item for item in tail_logs(settings, 50) if item.get("event") == "practice_created"
    )
    assert record["verifyRuns"] >= 1, "参考解至少真跑一次"
    assert 0 <= record["verifyElapsedMs"] <= record["durationMs"], "验题耗时是端到端耗时的一部分"
    assert record["practiceAttempts"] >= 1


def test_practice_owner_isolation(client, app) -> None:
    created = _create(client, app, student=GUEST_A)
    _open(client, app, created["practiceId"], student=GUEST_A)
    _open(client, app, created["practiceId"], student=GUEST_B, status=404)


def test_practice_falls_back_when_disabled(client, app) -> None:
    app.state.settings = replace(app.state.settings, practice_enabled=False)
    error = _create(client, app, status=503)
    assert error["code"] == "PRACTICE_UNAVAILABLE"


def test_long_walk_practice_keeps_every_replay_action(client, app) -> None:
    """难度 3 的走步题可以到 20 步；回放不能被 12 个动作截断。"""
    created = _create(client, app, difficulty=3)
    task = _open(client, app, created["practiceId"])["task"]
    steps = _target_steps(task)
    assert 10 <= steps <= 20, steps

    scope = _learning_scope(client, task["taskId"], workspace=f"ws-{created['practiceId']}")
    flat = _run_with_scope(
        client, scope, _flat_program(task["taskId"], steps), f"run-{created['practiceId']}-long-flat",
    )
    assert flat["success"] is True
    replay = flat["learning"]["replay"]
    assert replay and len(replay["actions"]) == steps, "长题要能全部回放"
    assert replay["hasMore"] is False
    assert flat["teachingNotes"]


def test_correct_solution_passes_and_wrong_structure_is_flagged(client, app) -> None:
    created = _create(client, app)
    task = _open(client, app, created["practiceId"])["task"]
    steps = _target_steps(task)

    good = _run(client, _loop_program(task["taskId"], steps), f"run-{created['practiceId']}-ok")
    assert good["status"] == "completed"
    assert good["success"] is True, good.get("failures")

    flat = _run(client, _flat_program(task["taskId"], steps), f"run-{created['practiceId']}-flat")
    assert flat["status"] == "completed"
    # 直排也走到终点：算完成，"没用循环"记成教学目标提示。
    assert flat["success"] is True
    assert any("重复" in item for item in flat["teachingNotes"])


def test_practice_run_stays_out_of_summary(client, app) -> None:
    created = _create(client, app)
    task = _open(client, app, created["practiceId"])["task"]
    _run(client, _loop_program(task["taskId"], _target_steps(task)), f"run-{created['practiceId']}-ok")
    summary = client.get("/api/v1/session/summary", headers=_browser_headers(app)).json()["data"]
    assert summary["completedTasks"] == []
    assert all(created["practiceId"] not in str(item) for item in summary["completedTasks"])


def test_verify_rejects_reference_that_disagrees_with_its_route(settings) -> None:
    bundle = load_course(settings)
    spec = _crossroad_spec("pbad", 2, 3, 90)
    # 把「在路口吗」换成这道题里没有的标签：条件永远不成立，实际路线与声明路线不一致。
    condition = spec["referenceRoot"]["next"]["body"][0]["next"]["inputs"]["condition"]
    condition["inputs"]["label"] = "岔路"
    task, reference = compile_task(
        spec,
        practice_id="practice-bad01",
        course_id=bundle.course["courseId"],
        course_version=int(bundle.course["version"]),
        content_version=bundle.content_version,
        source_task=bundle.tasks["main"],
        knowledge_point_ids=["kp.branch"],
        registry=bundle.registry,
    )
    report = verify(task, reference, registry=bundle.registry)
    assert report["ok"] is False
    assert report["reason"] == "intent_mismatch"


def test_compile_rejects_unknown_block(settings) -> None:
    bundle = load_course(settings)
    spec = _crossroad_spec("pbad", 2, 2, 90)
    spec["allowedBlockKinds"] = ["event.start", "motion.move"]
    with pytest.raises(PracticeError):
        compile_task(
            spec,
            practice_id="practice-bad02",
            course_id=bundle.course["courseId"],
            course_version=int(bundle.course["version"]),
            content_version=bundle.content_version,
            source_task=bundle.tasks["main"],
            knowledge_point_ids=["kp.branch"],
            registry=bundle.registry,
        )


def test_structure_failures_returns_none_without_evidence() -> None:
    task = {"practiceJudge": {"trace": {"rounds": 1, "actions": []}}}
    assert structure_failures(task, {}, {"status": "failed"}) is None


def test_verify_attributes_every_rejected_mutant(settings) -> None:
    """反向证伪之后还要过「错因终审」：判不过的错解必须能归因到主错因与真实锚点。"""
    bundle = load_course(settings)
    built = build_practice(
        bundle=bundle, source_task=bundle.tasks["branch-crossroad"], difficulty=2,
        practice_id="practice-attr01", model_deps=None, seed=3,
    )
    report = built["report"]
    assert report["ok"] is True
    assert report["attributedMutants"] >= 1
    attribution = [step for step in report["steps"] if step["name"].startswith("错因终审/")]
    assert attribution, "派生错解必须过一遍错因终审"
    assert all(step["ok"] for step in attribution)


def test_attribution_fails_without_evidence() -> None:
    """没有事件与舞台终态时归不了因：不能把「判不过」当成「会解释」。"""
    task = {
        "taskId": "practice-noev",
        "practice": {"family": "loop_move"},
        "teaching": {"stageGoal": {"route": [[0, 0], [2, 0]]}, "pathCriteria": True},
        "successCriteria": [],
    }
    program = {
        "format": "codematekids.program",
        "formatVersion": 1,
        "target": {"language": "python", "version": "3.12"},
        "courseRef": {"courseId": "demo-loop", "version": 1, "taskId": "practice-noev"},
        "root": None,
        "metadata": {"createdAt": "2026-12-02T00:00:00Z", "updatedAt": "2026-12-02T00:00:00Z"},
    }
    reason, _detail = _attribution(task, program, {"status": "completed", "events": [], "objects": []})
    assert reason == "diagnosis_unknown"


def test_compile_keeps_a_blank_canvas(settings) -> None:
    """出题不碰画布：新题给空画布，孩子的积木由前端草稿保留。"""
    bundle = load_course(settings)
    spec = _crossroad_spec("pkeep", 2, 2, 90)
    task, _reference = compile_task(
        spec,
        practice_id="practice-keep01",
        course_id=bundle.course["courseId"],
        course_version=int(bundle.course["version"]),
        content_version=bundle.content_version,
        source_task=bundle.tasks["main"],
        knowledge_point_ids=["kp.branch"],
        registry=bundle.registry,
    )
    initial = task["initialProgram"]
    assert initial["root"] is None
    assert initial["courseRef"]["taskId"] == "practice-keep01"


def test_practice_theme_matches_each_source_task(settings) -> None:
    bundle = load_course(settings)
    assert practice_theme(bundle.tasks["main"]) == "loop"
    assert practice_theme(bundle.tasks["transfer-square"]) == "square"
    assert practice_theme(bundle.tasks["branch-crossroad"]) == "crossroad"
    assert practice_theme(bundle.tasks["branch-obstacle"]) == "obstacle"


def test_obstacle_source_generates_an_obstacle_task(settings) -> None:
    """躲避障碍物的题出相似题，必须还是躲避障碍物，不能变成路口题。"""
    bundle = load_course(settings)
    source = bundle.tasks["branch-obstacle"]
    spec = local_spec(source, 2, 7)
    assert spec["family"] == "obstacle_detour"
    assert spec["elements"][0]["type"] == "obstacle"
    assert spec["route"] != source["teaching"]["stageGoal"]["route"], "路线要换一处"

    built = build_practice(
        bundle=bundle, source_task=source, difficulty=2,
        practice_id="practice-obstacle01", model_deps=None, seed=7,
    )
    task = built["task"]
    assert task["practice"]["family"] == "obstacle_detour"
    elements = task["teaching"]["stageGoal"]["elements"]
    assert elements and elements[0]["type"] == "obstacle", "新题里必须有石头"
    route = task["teaching"]["stageGoal"]["route"]
    assert len(route) == 4, "绕行路线应有四个拐点"
    assert built["report"]["ok"] is True
    # 判题里不能出现「路口」这类别的题型文案。
    descriptions = " ".join(item["description"] for item in task["successCriteria"])
    assert "路口" not in descriptions


def test_local_spec_changes_at_least_one_route(settings) -> None:
    bundle = load_course(settings)
    first = local_spec(bundle.tasks["main"], 2, 11)
    key = json.dumps(first["route"], separators=(",", ":"))
    second = local_spec(bundle.tasks["main"], 2, 11, {key})
    assert json.dumps(second["route"], separators=(",", ":")) != key


def test_chain_never_repeats_a_previous_problem(client, app) -> None:
    """连续出题：新题与这一串里的每一道都不同。"""
    routes = []
    for _ in range(3):
        created = _create(client, app)
        task = _open(client, app, created["practiceId"])["task"]
        routes.append(task["teaching"]["stageGoal"]["route"])
    assert len({json.dumps(route, separators=(",", ":")) for route in routes}) == 3


def test_crossroad_chain_keeps_total_steps(client, app) -> None:
    """路口题连着出时总步数不变，孩子改一个数字就够。"""
    totals = []
    for _ in range(3):
        created = _create(client, app, task="branch-crossroad")
        route = _open(client, app, created["practiceId"])["task"]["teaching"]["stageGoal"]["route"]
        totals.append(route[-2][0] + abs(route[-1][1]))
    assert len(set(totals)) == 1, f"总步数应当保持一致，实际 {totals}"
    assert totals[0] == 5, "与来源题「先走 3 步再走 2 步」保持一致"


def _square_practice_task(settings, practice_id: str = "practice-sq01"):
    """一道 1 圈的正方形相似题：换成两个循环也能画出来，用来验写法口径。"""
    bundle = load_course(settings)
    source = bundle.tasks["transfer-square"]
    seed = next(
        seed for seed in range(300)
        if local_spec(source, 2, seed)["family"] == "square_turn"
        and local_spec(source, 2, seed)["referenceRoot"]["next"]["inputs"]["times"] == 4
    )
    built = build_practice(
        bundle=bundle, source_task=source, difficulty=2,
        practice_id=practice_id, model_deps=None, seed=seed,
    )
    return built["task"], local_spec(source, 2, seed)


def test_square_practice_drops_heading_and_uses_the_loop_criterion(client, app, settings) -> None:
    """相似题正方形和课包题一套口径：不看朝向，写法走 square_single_repeat。"""
    task, spec = _square_practice_task(settings)
    fields = [item["check"]["field"] for item in task["successCriteria"]]
    assert "heading" not in fields, "正方形题不再把朝向当完成条件"
    assert task["programCriteria"] == ["square_single_repeat"]

    PRACTICE_STORE.put(
        task["taskId"], task=task, owner=None, source_task_id="transfer-square",
        difficulty=2, family="square_turn", report={"ok": True},
    )
    scope = _learning_scope(client, task["taskId"], workspace="ws-square-named")
    turn = spec["referenceRoot"]["next"]["body"][1]
    nested = program(node("s", "event.start", {}, nxt=node(
        "outer", "control.repeat", {"times": 2}, body=[
            node("inner", "control.repeat", {"times": 2}, body=[
                node("m", "motion.move", {}),
                node("t", turn["kind"], {"degrees": turn["inputs"]["degrees"]}),
            ]),
        ],
    )), task["taskId"])
    result = _run_with_scope(client, scope, nested, "run-square-practice-nested")
    assert result["status"] == "completed"
    assert result["success"] is True, result.get("failures")
    assert result["learning"]["structureMet"] is True
    assert result["teachingNotes"] == []
