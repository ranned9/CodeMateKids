"""模型可见的数字事实：把诊断事实压成短标签，供提示词与守卫共用。"""

from __future__ import annotations

from typing import Any

OBSERVATION_LABELS = {
    "targetSteps": "目标累计步数", "actualSteps": "实际累计步数", "moves": "实际前进次数",
    "repeatTimes": "当前重复次数", "stepsPerMove": "当前每次前进步数",
}


def numeric_observations(context: dict[str, Any]) -> dict[str, int]:
    facts = context.get("facts") or {}
    return {name: facts[name] for name in OBSERVATION_LABELS if type(facts.get(name)) is int}
