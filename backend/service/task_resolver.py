"""任务解析单一入口：正式课题与临时练习共用一条查找路径。

运行、辅导、朗读都从这里取任务，避免各自去读课包而在临时练习上分叉。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from backend.infra.errors import ApiError
from backend.service.course import CourseBundle, load_course
from backend.session.practice_store import PRACTICE_STORE

PRACTICE_PREFIX = "practice-"


@dataclass(frozen=True)
class ResolvedTask:
    task: dict[str, Any]
    kind: str
    source_task_id: str | None

    @property
    def is_practice(self) -> bool:
        return self.kind == "practice"


def resolve(
    settings,
    task_id: str,
    *,
    student_id: str | None = None,
    bundle: CourseBundle | None = None,
) -> ResolvedTask:
    bundle = bundle or load_course(settings)
    if task_id.startswith(PRACTICE_PREFIX):
        record = PRACTICE_STORE.get(task_id, student_id=student_id)
        if record is None:
            raise ApiError("RUN_NOT_FOUND")
        return ResolvedTask(record["task"], "practice", record["sourceTaskId"])
    task = bundle.tasks.get(task_id)
    if task is None:
        raise ApiError("PROGRAM_SCHEMA_INVALID")
    return ResolvedTask(task, "course", None)
