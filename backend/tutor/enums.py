"""教学判定枚举：错因、运行结果、回放质量、帮助程度与迁移状态。

只保留会参与判定或跨 API 边界的词表。派生清单由调用方按需生成，
不为测试保留辅助函数，也不在这里复制运行时代码已经使用的字面量。
"""

from __future__ import annotations

from enum import StrEnum


class Pattern(StrEnum):
    PROGRAM_INVALID = "program_invalid"
    RUN_INCOMPLETE = "run_incomplete"
    NOT_RUN = "not_run"
    SQUARE_LOOP_STRUCTURE = "square_loop_structure"
    ACTION_OUTSIDE_LOOP = "action_outside_loop"
    LOOP_COUNT_MISMATCH = "loop_count_mismatch"
    MOVE_STEPS_MISMATCH = "move_steps_mismatch"
    TURN_OFF_MARKER = "turn_off_marker"
    BRANCH_NOT_USED = "branch_not_used"
    ROUTE_MISMATCH = "route_mismatch"
    GOAL_MET = "goal_met"
    UNKNOWN = "unknown"


class Outcome(StrEnum):
    GOAL_MET = "goal_met"
    GOAL_MISSED = "goal_missed"
    RUN_INCOMPLETE = "run_incomplete"


class TraceQuality(StrEnum):
    VERIFIED = "verified"
    UNAVAILABLE = "unavailable"
    INCONSISTENT = "inconsistent"


class Support(StrEnum):
    NONE = "none"
    ASSISTED = "assisted"
    UNKNOWN = "unknown"


class TransferStatus(StrEnum):
    NOT_STARTED = "not_started"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    SKIPPED = "skipped"
