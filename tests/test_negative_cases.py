"""同终点反例用例集：这些写法要么必须被判不过，要么算完成但留下教学目标。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.helpers import drain, submit

CASES_DIR = Path(__file__).parent / "fixtures" / "negative_cases"


def load_cases() -> list:
    items = []
    for path in sorted(CASES_DIR.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        assert payload["courseId"] == "demo-loop"
        for case in payload["cases"]:
            assert payload["taskId"] == case["program"]["courseRef"]["taskId"], "题目归属要和作品一致"
            items.append(pytest.param(case, id=f"{path.stem}-{case['id']}"))
    return items


CASES = load_cases()


def test_case_set_covers_all_three_kinds() -> None:
    kinds = {case.values[0]["kind"] for case in CASES}
    assert kinds == {"same_endpoint", "wrong_route", "crash"}
    assert len(CASES) >= 8, "四类反例形态 + 两道基础题至少 8 例"


@pytest.mark.parametrize("case", CASES)
def test_negative_case_is_judged_as_designed(client, case) -> None:
    request_id = f"neg-{case['id']}"
    response = submit(client, case["program"], request_id)
    assert response.status_code == 200, response.text
    _, result = drain(client, request_id)
    assert result is not None, "运行必须给出终态"

    assert result["success"] == case["expectSuccess"], f"{case['id']}：{case['note']}"
    if case["strictPattern"]:
        assert result["learning"]["pattern"] == case["expectPattern"], case["note"]

    if case["expectSuccess"]:
        assert result["teachingNotes"], "结构没达标的完成用例必须留下教学目标"
    else:
        assert result["failures"] or result.get("error"), "判不过必须有失败项或错误说明"
