"""DV-AI-04 / DV-AI-05：十二类 pattern 优先级、教学索引边界与错因词表基线。"""

from __future__ import annotations

from backend.session.teaching_store import TeachingStore
from backend.tutor.diagnosis import Facts, build_facts, classify
from backend.tutor.enums import Pattern

# 错因词表基线：这些值随 learning.pattern 走到前端，并被 classroom.py、
# teaching.py 按字符串比对。改顺序或改拼写都会静默影响提示选择，所以钉在这里。
TEACHING_PATTERN_BASELINE = (
    "program_invalid",
    "run_incomplete",
    "not_run",
    "square_loop_structure",
    "action_outside_loop",
    "loop_count_mismatch",
    "move_steps_mismatch",
    "turn_off_marker",
    "branch_not_used",
    "route_mismatch",
    "goal_met",
    "unknown",
)


def _facts(**overrides) -> Facts:
    base = Facts(
        runStatus="completed",
        programValid=True,
        targetSteps=6,
        actualSteps=4,
        moves=2,
        repeatTimes=2,
        stepsPerMove=2,
        suggestedStepsPerMove=2,
        routeMet=False,
    )
    for key, value in overrides.items():
        setattr(base, key, value)
    return base


def test_t01_loop_count_mismatch() -> None:
    assert classify(_facts()) == Pattern.LOOP_COUNT_MISMATCH.value


def test_t02_action_outside_loop() -> None:
    facts = _facts(actualSteps=4, moves=1, repeatTimes=None, stepsPerMove=None, outsideMoves=1, loopBodyHasMove=False)
    assert classify(facts) == Pattern.ACTION_OUTSIDE_LOOP.value


def test_t03_move_steps_mismatch() -> None:
    facts = _facts(actualSteps=3, moves=3, repeatTimes=3, stepsPerMove=1)
    assert classify(facts) == Pattern.MOVE_STEPS_MISMATCH.value


def test_goal_met_without_conflict() -> None:
    facts = _facts(actualSteps=6, moves=3, repeatTimes=3, routeMet=True)
    assert classify(facts) == Pattern.GOAL_MET.value


def test_not_run_and_incomplete() -> None:
    assert classify(_facts(runStatus=None, actualSteps=None, moves=None)) == Pattern.NOT_RUN.value
    assert classify(_facts(runStatus="failed")) == Pattern.RUN_INCOMPLETE.value
    assert classify(_facts(programValid=False)) == Pattern.PROGRAM_INVALID.value


def test_guard_precedence_program_invalid_then_run_status() -> None:
    """程序不合法优先于运行状态；没有运行结果优先于运行中断（顺序见模块 docstring）。"""
    assert classify(_facts(programValid=False, runStatus=None)) == Pattern.PROGRAM_INVALID.value
    assert classify(_facts(programValid=False, runStatus="failed")) == Pattern.PROGRAM_INVALID.value
    assert classify(_facts(runStatus=None, actualSteps=None, moves=None)) == Pattern.NOT_RUN.value


def test_square_structure_pattern() -> None:
    facts = _facts(goalKind="square", actualSteps=8, routeMet=True, structureMet=False)
    assert classify(facts) == Pattern.SQUARE_LOOP_STRUCTURE.value


def test_unknown_when_evidence_is_ambiguous() -> None:
    facts = _facts(actualSteps=2, moves=2, repeatTimes=None, stepsPerMove=None, routeMet=None)
    assert classify(facts) == Pattern.UNKNOWN.value


def test_route_mismatch_when_other_causes_are_ruled_out() -> None:
    facts = _facts(actualSteps=6, moves=6)
    assert classify(facts) == Pattern.ROUTE_MISMATCH.value


def test_build_facts_keeps_unknown_as_null() -> None:
    task = {
        "teaching": {"stageGoal": {"scene": "beach", "route": [[0, 0], [4, 0]]}},
        "successCriteria": [{"check": {"object": "stage", "field": "x", "op": "eq", "value": 4}}],
    }
    facts = build_facts(run_status=None, program_valid=True, objects=None, task=task)
    assert facts.actualSteps is None
    assert facts.moves is None
    assert facts.targetSteps == 4


def test_teaching_store_scopes_and_limits() -> None:
    store = TeachingStore()
    key = TeachingStore.scope_key({"contentVersion": "1.2.1", "taskId": "main", "workspaceId": "ws-1"})

    store.put_run(key, "run-1", {"pattern": "goal_met"})
    store.put_run(key, "run-2", {"pattern": "not_run"})
    assert [item["pattern"] for item in store.recent_runs(key)] == ["goal_met", "not_run"]
    assert [item["pattern"] for item in store.recent_runs(key, limit=1)] == ["not_run"]
    assert store.recent_runs("other") == [], "作用域之间互相隔离"

    store.issue_hint(key, "hint-1", {"level": 2})
    resolved, newly_seen = store.confirm_hints(key, ["hint-1", "missing"])
    assert [item["hintId"] for item in resolved] == ["hint-1"]
    assert newly_seen == ["hint-1"]
    assert store.confirmed_level(key) == 2
    assert store.confirm_hints(key, ["hint-1"])[1] == [], "同一提示只确认一次"
    assert store.confirm_hints("other", ["hint-1"]) == ([], [])


def test_teaching_patterns_unchanged() -> None:
    assert [item.value for item in Pattern] == list(TEACHING_PATTERN_BASELINE)
    assert len(Pattern) == 12, "预测环节移除后 9 条，分支与时机错因补到 11 条，路线不符补到 12 条"