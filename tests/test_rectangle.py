"""长方形：两个不同次数的重复 + 四个直角；判题只把"写法"记成教学目标。

写法认两种：四条边各一个重复平铺，或者"长边 + 短边"整体再重复 2 次。
"""

from __future__ import annotations

import json

from backend.domain.practice import compile_task
from backend.service.course import load_course
from backend.service.practice_agent import _rectangle_spec, build_practice, local_spec, practice_theme
from backend.service.practice_verify import verify
from backend.service.teaching import PATH_MISMATCH_HINT
from backend.session.practice_store import PRACTICE_STORE
from backend.tutor.rectangle import inspect_rectangle
from tests.helpers import node, program
from tests.test_teaching import _learning_scope
from tests.test_teaching import _run as _run_with_scope


def _chain(count: int, block_id: str, nxt: dict | None = None) -> dict:
    current = nxt
    for index in reversed(range(count)):
        current = node(f"{block_id}-{index}", "motion.move", {}, nxt=current)
    return current


def _flat_rectangle(a: int, b: int, degrees: int = 90) -> dict:
    """同样的路线，但不用循环：每条边写成一块一块的前进。"""
    turn = "motion.turn_left" if degrees > 0 else "motion.turn_right"
    degrees_abs = abs(degrees)
    tail = node("t-4", turn, {"degrees": degrees_abs})
    tail = _chain(b, "mb2", tail)
    tail = node("t-3", turn, {"degrees": degrees_abs}, nxt=tail)
    tail = _chain(a, "ma2", tail)
    tail = node("t-2", turn, {"degrees": degrees_abs}, nxt=tail)
    tail = _chain(b, "mb1", tail)
    tail = node("t-1", turn, {"degrees": degrees_abs}, nxt=tail)
    return node("start", "event.start", {}, nxt=_chain(a, "ma1", tail))


def test_rectangle_reference_has_the_right_structure() -> None:
    spec = _rectangle_spec("pr", 3, 2, 90)
    root = spec["referenceRoot"]
    report = inspect_rectangle([root])
    assert report.structure_met is True, report.reasons
    assert report.lengths == (3, 2, 3, 2)
    assert spec["route"] == [[0, 0], [3, 0], [3, 2], [0, 2], [0, 0]]


def test_square_program_does_not_count_as_rectangle() -> None:
    square = node("start", "event.start", {}, nxt=node(
        "loop", "control.repeat", {"times": 4}, body=[
            node("move", "motion.move", {}),
            node("turn", "motion.turn_left", {"degrees": 90}),
        ],
    ))
    report = inspect_rectangle([square])
    assert report.structure_met is False
    assert "need_two_loops" in report.reasons


def test_rectangle_with_equal_sides_is_rejected() -> None:
    report = inspect_rectangle([_rectangle_spec("pe", 3, 3, 90)["referenceRoot"]])
    assert report.structure_met is False
    assert "square_not_rectangle" in report.reasons


def test_rectangle_spec_compiles_and_verifies(settings) -> None:
    bundle = load_course(settings)
    spec = _rectangle_spec("pv", 2, 4, -90)
    task, reference = compile_task(
        spec,
        practice_id="practice-rect01",
        course_id=bundle.course["courseId"],
        course_version=int(bundle.course["version"]),
        content_version=bundle.content_version,
        source_task=bundle.tasks["transfer-square"],
        knowledge_point_ids=["kp.loop"],
        registry=bundle.registry,
    )
    assert task["programCriteria"] == ["rectangle_two_sides"]
    assert task["teaching"]["goalLabel"] == "长方形"
    report = verify(task, reference, registry=bundle.registry)
    assert report["ok"] is True, report


def test_square_source_can_generate_a_rectangle(settings) -> None:
    bundle = load_course(settings)
    source = bundle.tasks["transfer-square"]
    assert practice_theme(source) == "square"
    families = {local_spec(source, 2, seed)["family"] for seed in range(40)}
    assert "rectangle_turn" in families, "长方形要能通过相似题生成"
    assert "square_turn" in families, "原来的正方形变式不能丢"


def _rectangle_task(settings, practice_id: str = "practice-rect03"):
    bundle = load_course(settings)
    source = bundle.tasks["transfer-square"]
    seed = next(seed for seed in range(200) if local_spec(source, 3, seed)["family"] == "rectangle_turn")
    built = build_practice(
        bundle=bundle, source_task=source, difficulty=3,
        practice_id=practice_id, model_deps=None, seed=seed,
    )
    return built["task"], local_spec(source, 3, seed)


def test_generated_rectangle_is_judged_by_route(client, app, settings) -> None:
    """生成题也画了目标轮廓：镜像长方形和换尺寸的长方形都不算对。"""
    task, spec = _rectangle_task(settings)
    assert task["teaching"]["pathCriteria"] is True
    PRACTICE_STORE.put(
        task["taskId"], task=task, owner=None, source_task_id="transfer-square",
        difficulty=3, family="rectangle_turn", report={"ok": True},
    )
    scope = _learning_scope(client, task["taskId"], workspace="ws-rect-route")

    mirrored = json.loads(json.dumps(spec["referenceRoot"]))
    _flip_turns(mirrored)
    result = _run_with_scope(client, scope, program(mirrored, task["taskId"]), "run-rect-mirror")
    assert result["status"] == "completed"
    assert result["success"] is False
    assert result["failures"] == [PATH_MISMATCH_HINT]

    a, b = spec["route"][1][0], abs(spec["route"][2][1])
    # 同一个长方形，但先走短边：轮廓一样，走的顺序（轨迹）不同。
    rotated = _flat_rectangle(b, a, 90 if spec["route"][2][1] > 0 else -90)
    result = _run_with_scope(client, scope, program(rotated, task["taskId"]), "run-rect-rotated")
    assert result["success"] is False, "从另一条边起画的同形长方形不在目标轨迹上"

    taller = _flat_rectangle(a + 1, b - 1, 90 if spec["route"][2][1] > 0 else -90)
    result = _run_with_scope(client, scope, program(taller, task["taskId"]), "run-rect-other")
    assert result["success"] is False, "换一个尺寸的长方形不在目标轮廓上"


def _flip_turns(node_: dict) -> None:
    while isinstance(node_, dict):
        if node_.get("kind") == "motion.turn_left":
            node_["kind"] = "motion.turn_right"
        for child in node_.get("body") or []:
            _flip_turns(child)
        node_ = node_.get("next")


def test_square_attempt_on_rectangle_reports_steps_not_direction(client, app, settings) -> None:
    """在长方形题上画 1×1 正方形：只说"一共要走 N 次"，不叠路线提示。"""
    task, _spec = _rectangle_task(settings, "practice-rect04")
    PRACTICE_STORE.put(
        task["taskId"], task=task, owner=None, source_task_id="transfer-square",
        difficulty=3, family="rectangle_turn", report={"ok": True},
    )
    scope = _learning_scope(client, task["taskId"], workspace="ws-rect-square")
    square = node("start", "event.start", {}, nxt=node(
        "loop", "control.repeat", {"times": 4}, body=[
            node("move", "motion.move", {}), node("turn", "motion.turn_left", {"degrees": 90}),
        ],
    ))
    result = _run_with_scope(client, scope, program(square, task["taskId"]), "run-rect-square")
    assert result["success"] is False
    assert len(result["failures"]) == 1, result["failures"]
    assert "一共向前走" in result["failures"][0]


def test_rectangle_practice_drops_heading(settings) -> None:
    """长方形题也不看朝向：路线判据已经固定方向，画完再原地转不算错。"""
    task, _spec = _rectangle_task(settings, "practice-rect06")
    fields = [item["check"]["field"] for item in task["successCriteria"]]
    assert "heading" not in fields


def test_rectangle_run_keeps_structure_as_a_teaching_note(client, app, settings) -> None:
    """两条边次数不同才过结构；直排走到终点算完成，但留下写法提示。"""
    bundle = load_course(settings)
    source = bundle.tasks["transfer-square"]
    seed = next(seed for seed in range(200) if local_spec(source, 2, seed)["family"] == "rectangle_turn")
    built = build_practice(
        bundle=bundle, source_task=source, difficulty=2,
        practice_id="practice-rect02", model_deps=None, seed=seed,
    )
    task = built["task"]
    PRACTICE_STORE.put(
        task["taskId"], task=task, owner=None, source_task_id="transfer-square",
        difficulty=2, family="rectangle_turn", report=built["report"],
    )
    scope = _learning_scope(client, task["taskId"], workspace="ws-rectangle")

    spec = local_spec(source, 2, seed)

    with_loops = _run_with_scope(
        client, scope, program(spec["referenceRoot"], task["taskId"]), "run-rect-loop",
    )
    assert with_loops["status"] == "completed"
    assert with_loops["success"] is True
    assert with_loops["learning"]["structureMet"] is True
    assert with_loops["teachingNotes"] == []

    a, b = spec["route"][1][0], spec["route"][2][1]
    flat = _run_with_scope(
        client, scope, program(_flat_rectangle(a, abs(b), 90 if b > 0 else -90), task["taskId"]),
        "run-rect-flat",
    )
    assert flat["status"] == "completed"
    assert flat["success"] is True, "结果对就算完成"
    assert flat["learning"]["structureMet"] is False
    assert flat["teachingNotes"], "写法提示不能丢"


def _nested_rectangle(a: int, b: int, degrees: int = 90) -> dict:
    """两条边各一个重复，整体再重复 2 次：`重复 2{ 重复 a{前进} 转 重复 b{前进} 转 }`。"""
    turn = "motion.turn_left" if degrees > 0 else "motion.turn_right"
    degrees_abs = abs(degrees)
    edge_b = node("nb", "control.repeat", {"times": b}, body=[node("nb-move", "motion.move", {})])
    edge_b["next"] = node("nt-2", turn, {"degrees": degrees_abs})
    turn_1 = node("nt-1", turn, {"degrees": degrees_abs}, nxt=edge_b)
    edge_a = node("na", "control.repeat", {"times": a}, body=[node("na-move", "motion.move", {})], nxt=turn_1)
    return node("start", "event.start", {}, nxt=node("outer", "control.repeat", {"times": 2}, body=[edge_a]))


def test_nested_two_sides_counts_as_rectangle_structure() -> None:
    """截图里的写法（外层重复 2 次包住长边、短边两个重复）也算长方形结构。"""
    report = inspect_rectangle([_nested_rectangle(3, 2)])
    assert report.structure_met is True, report.reasons
    assert report.lengths == (3, 2, 3, 2)


def test_nested_equal_sides_is_still_a_square() -> None:
    report = inspect_rectangle([_nested_rectangle(3, 3)])
    assert report.structure_met is False
    assert "square_not_rectangle" in report.reasons


def test_nested_outer_loop_must_be_two() -> None:
    """外层重复 3 次会画出三条长边，摊平后不是「四条边各一个直角」。"""
    nested = _nested_rectangle(3, 2)
    nested["next"]["inputs"]["times"] = 3
    report = inspect_rectangle([nested])
    assert report.structure_met is False
    assert "not_four_edges" in report.reasons


def test_nested_with_move_outside_loop_is_rejected() -> None:
    nested = _nested_rectangle(3, 2)
    nested["next"] = node("stray", "motion.move", {}, nxt=nested["next"])
    report = inspect_rectangle([nested])
    assert report.structure_met is False
    assert "moves_outside_loop" in report.reasons


def test_huge_nested_program_is_rejected_without_expanding_it() -> None:
    """多层大重复不能把摊平撑爆：超预算立刻记原因返回。"""
    unit = node("inner", "control.repeat", {"times": 100}, body=[node("inner-move", "motion.move", {})])
    unit["next"] = node("inner-turn", "motion.turn_left", {"degrees": 90})
    for level in range(3):
        unit = node(f"big-{level}", "control.repeat", {"times": 100}, body=[unit])
    report = inspect_rectangle([node("start", "event.start", {}, nxt=unit)])
    assert report.structure_met is False
    assert "program_too_long" in report.reasons


def test_generated_rectangle_accepts_the_nested_solution(client, app, settings) -> None:
    """生成题上跑「两个重复整体重复 2 次」：结果与写法都达标，卡片不再提示改一改。"""
    task, spec = _rectangle_task(settings)
    PRACTICE_STORE.put(
        task["taskId"], task=task, owner=None, source_task_id="transfer-square",
        difficulty=3, family="rectangle_turn", report={"ok": True},
    )
    scope = _learning_scope(client, task["taskId"], workspace="ws-rect-nested")
    a, b = spec["route"][1][0], abs(spec["route"][2][1])
    degrees = 90 if spec["route"][2][1] > 0 else -90
    result = _run_with_scope(
        client, scope, program(_nested_rectangle(a, b, degrees), task["taskId"]),
        "run-rect-nested",
    )
    assert result["status"] == "completed"
    assert result["success"] is True, result.get("failures")
    assert result["learning"]["structureMet"] is True
    assert result["teachingNotes"] == []


def test_nested_mirror_keeps_structure_but_fails_route(client, app, settings) -> None:
    """镜像的嵌套写法：写法档认，路线档不认——两档仍然分开。"""
    task, spec = _rectangle_task(settings, "practice-rect05")
    PRACTICE_STORE.put(
        task["taskId"], task=task, owner=None, source_task_id="transfer-square",
        difficulty=3, family="rectangle_turn", report={"ok": True},
    )
    scope = _learning_scope(client, task["taskId"], workspace="ws-rect-nested-mirror")
    a, b = spec["route"][1][0], abs(spec["route"][2][1])
    degrees = 90 if spec["route"][2][1] > 0 else -90
    mirrored = _nested_rectangle(a, b, degrees)
    _flip_turns(mirrored)
    result = _run_with_scope(
        client, scope, program(mirrored, task["taskId"]), "run-rect-nested-mirror",
    )
    assert result["status"] == "completed"
    assert result["success"] is False, "镜像路线不算做到"
    assert result["learning"]["routeMet"] is False
    assert result["learning"]["structureMet"] is True, "写法不该被路线错连坐"
