"""课包准入校验的守卫：四条规则必须真的能拦下坏样本。

`scripts/check_course_admission.py` 把「Schema 校验 + 教研评审 + 反例覆盖 +
版本只增不减」落成发布门禁。这里只钉两件事：仓库里这份课包必须过闸；四条规则
被踩时都必须真的报错——规则写着却不生效，比没有规则更危险。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

import pytest

from scripts.check_course_admission import (
    DEFAULT_BASELINE,
    DEFAULT_CASES_DIR,
    DEFAULT_COURSE_DIR,
    RULES,
    check_admission,
    check_payload,
)

Course = dict[str, Any]
Suites = list[tuple[Path, dict[str, Any]]]
Baseline = dict[str, Any]
Mutate = Callable[[Course, Suites, Baseline], None]


def _repo_inputs() -> tuple[Course, Suites, Baseline]:
    course = json.loads((DEFAULT_COURSE_DIR / "course.json").read_text(encoding="utf-8"))
    suites = [
        (path, json.loads(path.read_text(encoding="utf-8")))
        for path in sorted(DEFAULT_CASES_DIR.glob("*.json"))
    ]
    baseline = json.loads(DEFAULT_BASELINE.read_text(encoding="utf-8"))
    return course, suites, baseline


def test_shipped_course_passes_admission() -> None:
    """当前课包必须过闸；四道任务、9 例反例、三类形态与基线版本一起钉住。"""
    report = check_admission()
    assert report.ok, [issue.message for issue in report.issues]
    assert report.course_id == "demo-loop"
    assert report.content_version == "1.9.0"
    assert report.task_ids == ["main", "transfer-square", "branch-crossroad", "branch-obstacle"]
    # 反例集是判题口径的证据：增减反例时同步改这里的数字（这是有意的，不是噪音）。
    assert report.case_count == 9
    assert report.kind_counts == {"same_endpoint": 3, "wrong_route": 5, "crash": 1}
    assert [code for code, _ in RULES] == ["ADM-SCHEMA", "ADM-REVIEW", "ADM-CASES", "ADM-VERSION"]


def _drop_reviewed(course: Course, suites: Suites, baseline: Baseline) -> None:
    course["reviewStatus"] = "draft"


def _drop_required_field(course: Course, suites: Suites, baseline: Baseline) -> None:
    del course["learningObjectives"]


def _drop_a_task_cases(course: Course, suites: Suites, baseline: Baseline) -> None:
    suites[:] = [item for item in suites if item[1]["taskId"] != "branch-obstacle"]


def _unknown_pattern(course: Course, suites: Suites, baseline: Baseline) -> None:
    suites[0][1]["cases"][0]["expectPattern"] = "definitely_not_a_pattern"


def _flip_soft_verdict(course: Course, suites: Suites, baseline: Baseline) -> None:
    case = next(item for _, payload in suites for item in payload["cases"] if item["kind"] == "same_endpoint")
    case["expectSuccess"] = False


def _raise_baseline(course: Course, suites: Suites, baseline: Baseline) -> None:
    baseline["courses"]["demo-loop"] = "2.0.0"


@pytest.mark.parametrize(
    ("mutate", "rule", "needle"),
    (
        (_drop_required_field, "ADM-SCHEMA", "validate_course"),
        (_drop_reviewed, "ADM-REVIEW", "draft"),
        (_drop_a_task_cases, "ADM-CASES", "branch-obstacle"),
        (_unknown_pattern, "ADM-CASES", "错因码"),
        (_flip_soft_verdict, "ADM-CASES", "算完成"),
        (_raise_baseline, "ADM-VERSION", "低于基线"),
    ),
    ids=("schema", "review", "coverage", "pattern", "verdict", "version"),
)
def test_admission_blocks_each_kind_of_drift(mutate: Mutate, rule: str, needle: str) -> None:
    """任一规则被绕过都必须不通过，且在对应规则名下给出可读原因。"""
    course, suites, baseline = _repo_inputs()
    mutate(course, suites, baseline)
    report = check_payload(course, suites, baseline, DEFAULT_BASELINE)
    assert not report.ok
    messages = [issue.message for issue in report.issues if issue.rule == rule]
    assert any(needle in message for message in messages), messages
