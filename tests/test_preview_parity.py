"""只读代码窗的对照快照必须与真实编译器一致，且覆盖全部可运行积木。

`tests/fixtures/preview_parity.json` 由 `scripts/gen_preview_fixture.py` 生成；
前端 `frontend/js/views/codePreview.js` 必须逐字复现其中的源码，否则孩子看到的
Python 就不是真正执行的那一份。
"""

from __future__ import annotations

import json

from scripts.gen_preview_fixture import FIXTURE_PATH, ROOT, build_payload, render

BLOCKS_PATH = ROOT / "schemas" / "blocks.v1.json"


def _fixture() -> dict:
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


def test_fixture_matches_compiler_output() -> None:
    expected = render(build_payload())
    actual = FIXTURE_PATH.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert actual == expected, (
        "tests/fixtures/preview_parity.json 与编译器输出不一致，请运行 python scripts/gen_preview_fixture.py"
    )


def _collect(nodes, found: set[str]) -> None:
    for node in nodes:
        stack = [node]
        while stack:
            current = stack.pop()
            if not isinstance(current, dict):
                continue
            kind = current.get("kind")
            if isinstance(kind, str):
                found.add(kind)
            stack.extend(current.get("body") or [])
            next_node = current.get("next")
            if isinstance(next_node, dict):
                stack.append(next_node)
            stack.extend(value for value in (current.get("inputs") or {}).values() if isinstance(value, dict))


def test_fixture_covers_every_runnable_block() -> None:
    runnable = {
        block["kind"]
        for block in json.loads(BLOCKS_PATH.read_text(encoding="utf-8"))["blocks"]
        if block.get("runnable")
    }
    covered: set[str] = set()
    for case in _fixture()["cases"]:
        workspace = case["workspace"]
        roots = [item["root"] for item in workspace] if isinstance(workspace, list) else [workspace]
        _collect(roots, covered)
    missing = sorted(runnable - covered)
    assert not missing, f"这些可运行积木还没有对照案例：{missing}，补进 scripts/gen_preview_fixture.py"


def test_fixture_has_no_double_negation() -> None:
    for case in _fixture()["cases"]:
        assert "not not" not in case["source"], f"{case['name']} 里出现了 while not not，条件折叠规则被改坏了"
        assert case["source"].endswith("\n"), f"{case['name']} 的源码没有以换行结尾"
