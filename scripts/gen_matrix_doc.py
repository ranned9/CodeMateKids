"""从能力矩阵数据生成 docs/matrix.md，避免快照与真源手工双写漂移。

用法：python scripts/gen_matrix_doc.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_PATH = ROOT / "schemas" / "feature_matrix.v1.json"
DOC_PATH = ROOT / "docs" / "matrix.md"

COUNT_ORDER = (
    "implemented",
    "limited",
    "not_started",
    "rejected_by_policy",
    "blocked",
    "tested",
)

FOOTER = (
    "- 未开始条目均没有对应积木与运行路径，不能宣称支持。\n"
    "- 受限条目只开放受控白名单能力，文件、网络、进程与动态执行能力未开放。\n"
    "- 类定义与导入相关能力为策略拒绝，稳定错误码 `PYTHON_FEATURE_BLOCKED`。"
)


def _yes_no(value: bool) -> str:
    return "是" if value else "否"


def render(payload: dict) -> str:
    entries = payload["entries"]
    counts = {name: 0 for name in COUNT_ORDER}
    for entry in entries:
        counts[entry["status"]] = counts.get(entry["status"], 0) + 1

    lines = [
        "# Python 3.12 能力矩阵快照",
        "",
        "> 本页由 `scripts/gen_matrix_doc.py` 从 `schemas/feature_matrix.v1.json` 生成，请勿手工编辑。",
        f"> 规则：{payload['rule']}",
        "",
        f"- 条目总数：{len(entries)}",
    ]
    lines.extend(f"- {name}：{counts[name]}" for name in COUNT_ORDER)
    lines.extend(
        [
            "",
            "| 能力标识 | 类别 | 目标语法 | 对应积木 | 语法 | 运行 | 安全分类 | 状态 | 已知限制 |",
            "|---|---|---|---|---|---|---|---|---|",
        ]
    )
    for entry in entries:
        cells = [
            entry["featureId"],
            entry["category"],
            entry["pythonConstruct"],
            entry.get("blockKind") or "—",
            _yes_no(entry["grammarSupported"]),
            _yes_no(entry["runtimeSupported"]),
            entry["sandboxClass"],
            entry["status"],
            entry["knownLimitations"],
        ]
        lines.append("| " + " | ".join(cells) + " |")
    lines.extend(["", "## 未完成与受限说明", "", FOOTER])
    return "\n".join(lines) + "\n"


def main() -> int:
    payload = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    DOC_PATH.write_text(render(payload), encoding="utf-8")
    print(f"已生成 {DOC_PATH.relative_to(ROOT)}（{len(payload['entries'])} 条）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
