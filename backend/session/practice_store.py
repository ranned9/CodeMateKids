"""临时练习的进程内存储：归属、有效期与容量。

练习只服务于当下的卡点，不落盘、不写正式档案；服务重启后学生按「回到原题」继续。
"""

from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any

OPEN_WINDOW_S = 900
# 打开过的相似题要留到孩子按「返回原题」为止：刷新页面靠它接回来，按一节 8 小时的课留够。
IDLE_WINDOW_S = 8 * 3600
CAPACITY = 32
CHAIN_LIMIT = 40


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


class PracticeStore:
    def __init__(
        self,
        *,
        open_window_s: int = OPEN_WINDOW_S,
        idle_window_s: int = IDLE_WINDOW_S,
        capacity: int = CAPACITY,
        clock=time.monotonic,
    ) -> None:
        self.open_window_s = open_window_s
        self.idle_window_s = idle_window_s
        self.capacity = capacity
        self._clock = clock
        self._lock = threading.Lock()
        self._records: dict[str, dict[str, Any]] = {}
        self._history: dict[tuple[str | None, str], list[dict[str, Any]]] = {}

    def put(
        self,
        practice_id: str,
        *,
        task: dict[str, Any],
        owner: str | None,
        source_task_id: str,
        difficulty: int,
        family: str,
        report: dict[str, Any],
    ) -> None:
        now = self._clock()
        record = {
            "practiceId": practice_id,
            "task": task,
            "owner": owner,
            "sourceTaskId": source_task_id,
            "difficulty": difficulty,
            "family": family,
            "createdAt": now,
            "openedAt": None,
            "lastActive": now,
            "report": report,
        }
        with self._lock:
            self._records[practice_id] = record
            self._gc(now)
            self._trim()

    def get(self, practice_id: str, *, student_id: str | None, touch: bool = True) -> dict[str, Any] | None:
        now = self._clock()
        with self._lock:
            self._gc(now)
            record = self._records.get(practice_id)
            if record is None or record["owner"] != student_id:
                return None
            if touch:
                record["openedAt"] = record["openedAt"] or now
                record["lastActive"] = now
            return record

    def remember(self, practice_id: str, *, owner: str | None, source_task_id: str,
                 route: list[list[int]], signature: str) -> None:
        """记下这道题，供后续出题查重：新题必须与这一串题都不相同。"""
        now = self._clock()
        with self._lock:
            history = self._history.setdefault((owner, source_task_id), [])
            history.append({
                "practiceId": practice_id, "route": route, "signature": signature, "at": now,
            })
            del history[:-CHAIN_LIMIT]

    def history(self, owner: str | None, source_task_id: str) -> list[dict[str, Any]]:
        now = self._clock()
        with self._lock:
            history = self._history.get((owner, source_task_id), [])
            fresh = [item for item in history if now - item["at"] <= self.idle_window_s]
            self._history[(owner, source_task_id)] = fresh
            return [dict(item) for item in fresh]

    def drop(self, practice_id: str, *, student_id: str | None) -> bool:
        with self._lock:
            record = self._records.get(practice_id)
            if record is None or record["owner"] != student_id:
                return False
            self._records.pop(practice_id, None)
            return True

    def reset(self) -> None:
        with self._lock:
            self._records.clear()
            self._history.clear()

    def expires_at(self, record: dict[str, Any]) -> str:
        if record["openedAt"] is None:
            deadline = record["createdAt"] + self.open_window_s
        else:
            deadline = record["lastActive"] + self.idle_window_s
        return _iso(datetime.now(timezone.utc) + timedelta(seconds=max(0.0, deadline - self._clock())))

    def _expired(self, record: dict[str, Any], now: float) -> bool:
        if record["openedAt"] is None:
            return now - record["createdAt"] > self.open_window_s
        return now - record["lastActive"] > self.idle_window_s

    def _gc(self, now: float) -> None:
        stale = [key for key, record in self._records.items() if self._expired(record, now)]
        for key in stale:
            self._records.pop(key, None)

    def _trim(self) -> None:
        if len(self._records) <= self.capacity:
            return
        oldest = sorted(self._records.values(), key=lambda item: item["createdAt"])
        for record in oldest[: len(self._records) - self.capacity]:
            self._records.pop(record["practiceId"], None)


PRACTICE_STORE = PracticeStore()
