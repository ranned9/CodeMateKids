"""能力矩阵快照必须与数据源一致：docs/matrix.md 由脚本生成，不允许手工双写。"""

from __future__ import annotations

import json
import re

from scripts.gen_matrix_doc import DATA_PATH, DOC_PATH, render


def _payload() -> dict:
    return json.loads(DATA_PATH.read_text(encoding="utf-8"))


def test_matrix_doc_matches_data_source() -> None:
    expected = render(_payload())
    actual = DOC_PATH.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert actual == expected, "docs/matrix.md 与 schemas/feature_matrix.v1.json 不一致，请运行 python scripts/gen_matrix_doc.py"


def test_matrix_doc_reports_every_entry() -> None:
    payload = _payload()
    rendered = render(payload)
    for entry in payload["entries"]:
        assert entry["featureId"] in rendered


def test_matrix_doc_counts_match_entries() -> None:
    payload = _payload()
    rendered = render(payload)
    total = len(payload["entries"])

    counts: dict[str, int] = {}
    for line in rendered.splitlines():
        match = re.fullmatch(r"- (.+?)：(\d+)", line)
        if match:
            counts[match.group(1)] = int(match.group(2))

    assert counts.pop("条目总数") == total
    assert sum(counts.values()) == total, "各状态计数之和必须等于条目总数"
    assert set(counts) == {
        "implemented",
        "limited",
        "not_started",
        "rejected_by_policy",
        "blocked",
        "tested",
    }
