"""执行回放：只读消费终态事件与程序树，重建动作序列并核对末态。

不修改运行协议，不写入作品；任何不完整证据一律降级为 unavailable / inconsistent。
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from backend.domain.program import (
    FACE_KIND, MAX_FACE_DEGREES, MAX_TURN_DEGREES, MOVE_KIND, REPEAT_KIND, TURN_KINDS,
    TURN_LEFT_KIND, TURN_RIGHT_KIND, move_step_count, number_input_value, signed_turn_degrees,
)
from backend.runner.runtime_api import Stage
from backend.runner.protocol import MAX_EVENTS

DEFAULT_MAX_ACTIONS = 12

def _finite_number(value: Any) -> bool:
    return type(value) is int or (type(value) is float and math.isfinite(value))


@dataclass
class ReplayResult:
    quality: str
    actions: list[dict[str, Any]] = field(default_factory=list)
    rounds: int = 0
    steps: int = 0
    reason: str = ""
    has_more: bool = False
    ancestor_kinds: dict[str, set[str]] = field(default_factory=dict)

    @property
    def replayable(self) -> bool:
        return self.quality == "verified"


def _index_nodes(roots: list[dict[str, Any]]) -> tuple[dict[str, dict[str, Any]], dict[str, str | None]]:
    index: dict[str, dict[str, Any]] = {}
    parents: dict[str, str | None] = {}

    def walk(node: dict[str, Any] | None, parent: str | None = None) -> None:
        while isinstance(node, dict):
            block_id = node["blockId"]
            index[block_id] = node
            parents[block_id] = parent
            for child in node.get("body") or []:
                walk(child, block_id)
            node = node.get("next")

    for root in roots:
        walk(root)
    return index, parents


def _pairs_ok(events: list[dict[str, Any]]) -> bool:
    stack: list[str] = []
    last_seq = 0
    for event in events:
        seq = event.get("seq")
        if type(seq) is not int or seq != last_seq + 1:
            return False
        last_seq = seq
        kind = event.get("kind")
        block_id = event.get("blockId")
        if not isinstance(block_id, str):
            return False
        if kind == "block_enter":
            stack.append(block_id)
        elif kind == "block_exit":
            if not stack or stack[-1] != block_id:
                return False
            stack.pop()
        else:
            return False
    return not stack


def analyze(
    root: dict[str, Any] | list[dict[str, Any]] | None,
    events: list[dict[str, Any]] | None,
    objects: list[dict[str, Any]] | None,
    max_actions: int | None = None,
    elements: list[dict[str, Any]] | None = None,
) -> ReplayResult:
    events = list(events or [])
    if not events:
        return ReplayResult("unavailable", reason="empty_events")
    if len(events) >= MAX_EVENTS:
        return ReplayResult("unavailable", reason="event_limit")
    if not _pairs_ok(events):
        return ReplayResult("unavailable", reason="unpaired_or_disordered")

    roots = root if isinstance(root, list) else [root] if root else []
    index, parents = _index_nodes(roots)
    ancestor_kinds: dict[str, set[str]] = {}
    for block_id, parent in parents.items():
        ancestor_kinds[block_id] = set()
        while parent:
            ancestor_kinds[block_id].add(index[parent]["kind"])
            parent = parents[parent]
    stage = next((item for item in (objects or []) if isinstance(item, dict) and item.get("id") == "stage"), None)
    fields = ("x", "y", "heading", "moves", "blocked")
    if (
        stage is None
        or any(not _finite_number(stage.get(key)) for key in ("x", "y", "heading"))
        or any(type(stage.get(key)) is not int for key in ("moves", "blocked"))
    ):
        return ReplayResult("unavailable", reason="missing_stage")

    actions: list[dict[str, Any]] = []
    repeat_ids = [key for key, node in index.items() if node.get("kind") == REPEAT_KIND]
    repeat_id = repeat_ids[0] if len(repeat_ids) == 1 else None
    repeat_entries = 0
    walked = 0
    movement = Stage([item for item in (elements or []) if isinstance(item, dict)])
    for event in events:
        node = index.get(event.get("blockId"))
        if node is None:
            return ReplayResult("unavailable", reason="unknown_block")
        if event.get("kind") != "block_exit":
            continue
        kind = node.get("kind")
        block_id = node["blockId"]
        if kind == REPEAT_KIND and block_id == repeat_id:
            repeat_entries += 1
            continue
        if kind not in (MOVE_KIND, FACE_KIND, *TURN_KINDS):
            continue
        parameter = "steps" if kind == MOVE_KIND else "degrees"
        amount = move_step_count(node) if kind == MOVE_KIND else number_input_value((node.get("inputs") or {}).get(parameter))
        if not _finite_number(amount) or (kind == MOVE_KIND and type(amount) is not int):
            return ReplayResult("unavailable", reason="unknown_motion_amount")
        if kind == MOVE_KIND:
            movement.move(amount)
            walked += amount
            shown = amount
        elif kind == FACE_KIND:
            if not 0 <= amount <= MAX_FACE_DEGREES:
                return ReplayResult("unavailable", reason="unknown_motion_amount")
            movement.face(amount)
            shown = movement.heading
        elif not 0 <= amount <= MAX_TURN_DEGREES:
            return ReplayResult("unavailable", reason="unknown_motion_amount")
        elif kind == TURN_LEFT_KIND:
            movement.turn_left(amount)
            shown = signed_turn_degrees(kind, amount)
        else:
            movement.turn_right(amount)
            shown = signed_turn_degrees(kind, amount)
        actions.append({
            "blockId": block_id, "kind": kind, parameter: shown,
            "round": repeat_entries if repeat_id and REPEAT_KIND in ancestor_kinds[block_id] else None,
            "x": movement.x, "y": movement.y, "heading": movement.heading,
            "moves": movement.moves, "blocked": movement.blocked,
        })

    final = movement.snapshot()
    if any(final[key] != stage[key] for key in fields):
        return ReplayResult("inconsistent", reason="stage_mismatch")

    rounds = max((action["round"] or 0 for action in actions), default=0)
    limit = DEFAULT_MAX_ACTIONS if max_actions is None else max_actions
    return ReplayResult(
        "verified", actions=actions[:limit], rounds=rounds, steps=walked, has_more=len(actions) > limit,
        ancestor_kinds=ancestor_kinds,
    )
