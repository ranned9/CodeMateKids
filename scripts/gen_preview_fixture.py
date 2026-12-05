"""生成只读代码窗的对照快照：用真实编译器产出「孩子应当看到的 Python」。

`frontend/js/views/codePreview.js` 是同一份源码的第二套渲染实现（浏览器里要同步刷新，
不能每次按键都等一次网络请求）。两者一旦分叉，孩子看到的代码就不是真正执行的代码。
本脚本把预置程序交给 `compile_program`，把结果写进 `tests/fixtures/preview_parity.json`；
`tests/js_preview_parity_check.mjs` 逐例比对，`tests/test_preview_parity.py` 保证快照不过期。

用法：python scripts/gen_preview_fixture.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.runner.compiler import compile_program  # noqa: E402

FIXTURE_PATH = ROOT / "tests" / "fixtures" / "preview_parity.json"
FIXTURE_VERSION = 1


def node(block_id: str, kind: str, inputs: dict[str, Any] | None = None,
         body: list[dict[str, Any]] | None = None, nxt: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"blockId": block_id, "kind": kind, "inputs": inputs or {}, "body": body or [], "next": nxt}


def number(block_id: str, value: int | float) -> dict[str, Any]:
    return node(block_id, "value.number", {"value": value})


def calc(block_id: str, left: dict[str, Any], op: str, right: dict[str, Any]) -> dict[str, Any]:
    return node(block_id, "value.calc", {"left": left, "op": op, "right": right})


def program(root: dict[str, Any] | None, *, stacks: list[dict[str, Any]] | None = None,
            task_id: str = "main") -> dict[str, Any]:
    base = {
        "format": "codematekids.program",
        "target": {"language": "python", "version": "3.12"},
        "courseRef": {"courseId": "demo-loop", "version": 1, "taskId": task_id},
        "metadata": {"createdAt": "2026-12-05T00:00:00Z", "updatedAt": "2026-12-05T00:00:00Z"},
    }
    if stacks is not None:
        return {**base, "formatVersion": 2, "stacks": stacks}
    return {**base, "formatVersion": 1, "root": root}


def stack(x: int, y: int, root: dict[str, Any], *, legacy: bool = False) -> dict[str, Any]:
    item: dict[str, Any] = {"x": x, "y": y, "root": root}
    if legacy:
        item["legacy"] = True
    return item


def _cases() -> list[dict[str, Any]]:
    """覆盖全部 17 种可运行积木，外加多积木组与空容器。"""
    start = node("b-start", "event.start")

    return [
        {
            "name": "start-only",
            "program": program(start),
        },
        {
            "name": "repeat-moves",
            "program": program(node("b-start", "event.start", nxt=node(
                "b-repeat", "control.repeat", {"times": 3},
                body=[node("b-move", "motion.move")],
            ))),
        },
        {
            "name": "sequential-repeats",
            "program": program(node("b-start", "event.start", nxt=node(
                "b-repeat-1", "control.repeat", {"times": 2},
                body=[node("b-move-1", "motion.move")],
                nxt=node("b-repeat-2", "control.repeat", {"times": 3},
                         body=[node("b-move-2", "motion.move")]),
            ))),
        },
        {
            "name": "nested-repeat",
            "program": program(node("b-start", "event.start", nxt=node(
                "b-outer", "control.repeat", {"times": 2},
                body=[node("b-inner", "control.repeat", {"times": 3},
                           body=[node("b-move", "motion.move")])],
            ))),
        },
        {
            "name": "if-else-at-label",
            "program": program(node("b-start", "event.start", nxt=node(
                "b-if", "control.if", {"condition": node("b-at", "sense.at_label", {"label": "路口"})},
                body=[node("b-turn", "motion.turn_left", {"degrees": 90})],
                nxt=node("b-else", "control.else", body=[node("b-move", "motion.move")]),
            ))),
        },
        {
            "name": "if-without-else",
            "program": program(node("b-start", "event.start", nxt=node(
                "b-if", "control.if", {"condition": node("b-front", "sense.front_obstacle")},
                body=[node("b-move", "motion.move")],
                nxt=node("b-after", "motion.move"),
            ))),
        },
        {
            "name": "else-empty",
            "program": program(node("b-start", "event.start", nxt=node(
                "b-if", "control.if", {"condition": node("b-at", "sense.at_label", {"label": "终点"})},
                body=[node("b-turn", "motion.turn_left", {"degrees": 45})],
                nxt=node("b-else", "control.else"),
            ))),
        },
        {
            "name": "until-front-obstacle",
            "program": program(node("b-start", "event.start", nxt=node(
                "b-until", "control.repeat_until", {"condition": node("b-front", "sense.front_obstacle")},
                body=[node("b-move", "motion.move")],
            ))),
        },
        {
            "name": "until-front-clear-folds-double-not",
            "program": program(node("b-start", "event.start", nxt=node(
                "b-until", "control.repeat_until", {"condition": node("b-clear", "sense.front_clear")},
                body=[node("b-move", "motion.move")],
            ))),
        },
        {
            "name": "until-not-at-label-folds-double-not",
            "program": program(node("b-start", "event.start", nxt=node(
                "b-until", "control.repeat_until", {"condition": node("b-not-at", "sense.not_at_label", {"label": "终点"})},
                body=[node("b-move", "motion.move")],
            ))),
        },
        {
            "name": "until-body-chain",
            "program": program(node("b-start", "event.start", nxt=node(
                "b-until", "control.repeat_until", {"condition": node("b-front", "sense.front_obstacle")},
                body=[node("b-move", "motion.move", nxt=node("b-turn", "motion.turn_left", {"degrees": 90}))],
            ))),
        },
        {
            "name": "say-print-calc",
            "program": program(node("b-start", "event.start", nxt=node(
                "b-say", "look.say", {"text": "你好，海龟！"},
                nxt=node("b-print", "text.print", {"value": calc(
                    "b-calc-outer",
                    number("b-two", 2),
                    "*",
                    calc("b-calc-inner", number("b-three", 3), "+", number("b-four", 4)),
                )}),
            ))),
        },
        {
            "name": "empty-repeat-body",
            "program": program(node("b-start", "event.start", nxt=node(
                "b-repeat", "control.repeat", {"times": 2},
            ))),
        },
        {
            "name": "turns-and-face",
            "program": program(node("b-start", "event.start", nxt=node(
                "b-turn-left", "motion.turn_left", {"degrees": 91.5},
                nxt=node("b-turn-right", "motion.turn_right", {"degrees": 45},
                         nxt=node("b-face", "motion.face", {"degrees": 180},
                                  nxt=node("b-move", "motion.move"))),
            ))),
        },
        {
            "name": "repeat-times-from-number-block",
            "program": program(node("b-start", "event.start", nxt=node(
                "b-repeat", "control.repeat", {"times": number("b-four", 4)},
                body=[node("b-move", "motion.move")],
            ))),
        },
        {
            "name": "repeat-face-number-block",
            "program": program(node("b-start", "event.start", nxt=node(
                "b-repeat", "control.repeat", {"times": 2},
                body=[node("b-face", "motion.face", {"degrees": number("b-deg", 90)})],
            ))),
        },
        {
            # JSON 里的 2.0 和 2 是同一个数：执行源码与代码窗都要写成 2。
            "name": "number-written-as-float",
            "program": program(node("b-start", "event.start", nxt=node(
                "b-print", "text.print", {"value": number("b-two-float", 2.0)},
            ))),
        },
        {
            "name": "degrees-written-as-float",
            "program": program(node("b-start", "event.start", nxt=node(
                "b-turn", "motion.turn_left", {"degrees": 90.0},
                nxt=node("b-face", "motion.face", {"degrees": 180.0}),
            ))),
        },
        {
            "name": "multi-stack-v2",
            "program": program(None, stacks=[
                stack(40, 40, node("s1-start", "event.start", nxt=node(
                    "s1-repeat", "control.repeat", {"times": 2},
                    body=[node("s1-move", "motion.move")],
                ))),
                stack(40, 220, node("s2-start", "event.start", nxt=node(
                    "s2-repeat", "control.repeat", {"times": 3},
                    body=[node("s2-turn", "motion.turn_left", {"degrees": 90})],
                ))),
                stack(320, 40, node("draft-move", "motion.move")),
            ]),
        },
    ]


def build_payload() -> dict[str, Any]:
    cases: list[dict[str, Any]] = []
    for case in _cases():
        payload = case["program"]
        compiled = compile_program(payload)
        workspace = payload["stacks"] if payload["formatVersion"] == 2 else payload["root"]
        cases.append({"name": case["name"], "workspace": workspace, "source": compiled.source})
    return {"version": FIXTURE_VERSION, "cases": cases}


def render(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def main() -> None:
    FIXTURE_PATH.write_text(render(build_payload()), encoding="utf-8")
    print(f"wrote {FIXTURE_PATH.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
