"""会话内存证据库：观察事实与系统解释分字段，证据绑定 requestId。"""

from __future__ import annotations

import threading
import uuid
from datetime import datetime, timezone
from typing import Any

from backend.infra.errors import ApiError
from backend.session.learning_store import LearningStore
from backend.session.teaching_store import TeachingStore
from backend.tutor.enums import Support

MAX_EVIDENCE = 500
SOURCE_TYPES = (
    "answer",
    "run_result",
    "edit_trace",
    "hint_usage",
    "transfer_task",
    "self_feedback",
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class SessionStore:
    def __init__(
        self,
        student_id: str | None = None,
        memory: LearningStore | None = None,
        *,
        local_profile: bool = False,
    ) -> None:
        self._lock = threading.Lock()
        self.session_started_at = _now()
        self.evidence: list[dict[str, Any]] = []
        self.attempts: dict[str, list[dict[str, Any]]] = {}
        self.skipped: set[str] = set()
        self._skip_versions: dict[str, str | None] = {}
        self.hint_levels: dict[str, int] = {}
        self._evidence_seq = 0
        self.teaching = TeachingStore()
        self.student_id = student_id
        self.memory = memory
        # 只有"本机默认档案"可以在数据库被重建后自动补一条；带档案头的学生不这么做。
        self.local_profile = local_profile
        self.memory_available = True

    def bind_memory(
        self, student_id: str | None, memory: LearningStore | None, *, local: bool = False
    ) -> None:
        """把会话接到某个档案上（应用启动时调用）；不换对象，运行管理器持有的引用继续有效。"""
        with self._lock:
            self.student_id = student_id
            self.memory = memory
            self.local_profile = local

    def observe(self, scope: str | None, points: list[str], source: str, source_id: str,
                kind: str, details: dict) -> None:
        if self.memory is None or self.student_id is None or not scope or not points:
            return
        try:
            self.memory.observe(self.student_id, scope, points, source, source_id, kind, details)
        except ApiError:
            # 数据库文件可能在运行中被删掉重建，本机默认档案就没了：重建一条再写一次。
            if not self.local_profile or not self._rebind_local_profile():
                self.memory_available = False
                return
            try:
                self.memory.observe(self.student_id, scope, points, source, source_id, kind, details)
            except ApiError:
                self.memory_available = False
            else:
                self.memory_available = True
        else:
            self.memory_available = True

    def _rebind_local_profile(self) -> bool:
        try:
            profile = self.memory.ensure_local_profile()
        except ApiError:
            return False
        self.student_id = str(profile["studentId"])
        return True

    def learning_observations(self, course_id: str, points: list[str]) -> list[dict]:
        if self.memory is None or self.student_id is None:
            return []
        try:
            return [
                item for point in points
                for item in self.memory.observations(self.student_id, course_id, point=point, limit=12)
            ]
        except ApiError:
            self.memory_available = False
            return []

    def note_hint(self, task_id: str, level: int) -> None:
        if int(level) <= 0:
            return
        with self._lock:
            current = self.hint_levels.get(task_id, 0)
            self.hint_levels[task_id] = max(current, int(level))

    def highest_hint(self, task_id: str) -> int:
        with self._lock:
            return int(self.hint_levels.get(task_id, 0))

    def confirm_teaching_hints(self, scope: str, task_id: str, ids: list[str] | None) -> list[dict[str, Any]]:
        hints, newly_seen = self.teaching.confirm_hints(scope, ids)
        for hint in hints:
            hint_id = hint["hintId"]
            if hint_id not in newly_seen:
                continue
            points = hint.get("knowledgePoints", [])
            self.add_evidence(
                task_id=task_id, source_type="hint_usage", observed_fact="这一轮展示了小老师的提示。",
                interpretation_text="课堂提供过帮助。", confidence=1.0,
                alternatives=["孩子可能按自己的方法继续"],
                follow_up="看看下一次运行。", request_id=hint_id,
                course_id=scope.split("|", 1)[0],
                knowledge_point_id=next(iter(points), "kp.loop"),
            )
            self.observe(scope, points, "hint", hint_id, "hint_shown", {
                "action": hint.get("action", "hint"), "level": hint["level"], "pattern": hint["pattern"],
            })
        return hints

    def add_evidence(
        self,
        task_id: str,
        source_type: str,
        observed_fact: str,
        interpretation_text: str,
        confidence: float,
        alternatives: list[str],
        follow_up: str,
        request_id: str | None = None,
        knowledge_point_id: str = "kp.loop",
        correction_of: str | None = None,
        course_id: str = "demo-loop",
    ) -> dict[str, Any]:
        if source_type not in SOURCE_TYPES:
            raise ValueError("来源类型越界")
        if not alternatives:
            alternatives = ["操作还不熟练", "可能只是这一次看错了"]
        with self._lock:
            self._evidence_seq += 1
            evidence_id = f"ev-{self._evidence_seq:04d}"
            confidence_value = max(0.0, min(1.0, float(confidence)))
            record = {
                "evidenceId": evidence_id,
                "knowledgePointId": knowledge_point_id,
                "courseId": course_id,
                "taskId": task_id,
                "occurredAt": _now(),
                "sourceType": source_type,
                "requestId": request_id,
                "observedFact": observed_fact,
                "interpretation": {
                    "text": interpretation_text,
                    "confidence": confidence_value,
                    "basedOn": [source_type],
                },
                "confidence": confidence_value,
                "validityWindow": {
                    "start": self.session_started_at,
                    "end": _now(),
                    "scope": "本次会话",
                },
                "alternatives": list(alternatives),
                "followUpSuggestion": follow_up,
                "correctionOf": correction_of,
            }
            self.evidence.append(record)
            if len(self.evidence) > MAX_EVIDENCE:
                self.evidence.pop(0)
            return dict(record)

    def record_attempt(
        self,
        task_id: str,
        request_id: str,
        outcome: str,
        highest_hint_level: int | None = None,
        *,
        support: str | None = None,
        content_version: str | None = None,
        structure_met: bool | None = None,
    ) -> dict[str, Any]:
        level = self.highest_hint(task_id) if highest_hint_level is None else int(highest_hint_level)
        attempt = {
            "taskId": task_id,
            "requestId": request_id,
            "outcome": outcome,
            "highestHintLevel": level,
            "independent": outcome == "succeeded" and (support == Support.NONE if support is not None else level == 0),
            "support": support,
            "contentVersion": content_version,
            "structureMet": structure_met,
            "finishedAt": _now(),
        }
        with self._lock:
            history = self.attempts.setdefault(task_id, [])
            history.append(attempt)
            del history[:-256]
        return attempt

    def mark_skipped(self, task_id: str, content_version: str | None = None) -> None:
        with self._lock:
            self.skipped.add(task_id)
            self._skip_versions[task_id] = content_version

    def mark_resumed(self, task_id: str) -> None:
        with self._lock:
            self.skipped.discard(task_id)
            self._skip_versions.pop(task_id, None)

    def evidence_for(self, task_id: str) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(item) for item in self.evidence if item["taskId"] == task_id]

    def recent_evidence(self, task_id: str, limit: int = 5) -> list[dict[str, Any]]:
        with self._lock:
            items = [dict(item) for item in self.evidence if item["taskId"] == task_id]
        return items[-limit:]

    def attempts_for(self, task_id: str) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(item) for item in self.attempts.get(task_id, [])]

    def session_snapshot(self) -> dict[str, Any]:
        """导出本次会话的纯数据快照，供 service.summary 计算课堂总结。

        读取在锁内一次性完成，返回后不再受后续会话变化影响；
        调用方据此计算，会话层不再反向依赖 service 层。
        """
        with self._lock:
            return {
                "attempts": {task_id: [dict(item) for item in items]
                             for task_id, items in self.attempts.items()},
                "skipped": sorted(self.skipped),
                "skipVersions": dict(self._skip_versions),
                "evidence": [dict(item) for item in self.evidence],
            }

    def snapshot_counts(self) -> dict[str, int]:
        with self._lock:
            return {
                "evidence": len(self.evidence),
                "skipped": len(self.skipped),
            }

    def new_request_id(self) -> str:
        return f"tutor-{uuid.uuid4().hex[:12]}"
