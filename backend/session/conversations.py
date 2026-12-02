"""本机课堂对话账本，按工作区、运行和配置版本隔离。"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from copy import deepcopy
from dataclasses import dataclass, field

from backend.infra.errors import ApiError

TTL_SECONDS = 1800
MAX_SCOPES = 64
MAX_HISTORY_TURNS = 6
MAX_KEPT_TURNS = 32


@dataclass
class _Conversation:
    touched: float
    pending: str | None = None
    turns: OrderedDict = field(default_factory=OrderedDict)


class ConversationStore:
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._scopes: OrderedDict[tuple, _Conversation] = OrderedDict()

    def begin(self, scope: tuple, turn_id: str, fingerprint: str):
        with self._lock:
            now = self._clock()
            for key, session in list(self._scopes.items()):
                if session.pending is None and now - session.touched >= TTL_SECONDS:
                    del self._scopes[key]
            session = self._scopes.get(scope)
            if session is not None and turn_id in session.turns:
                previous = session.turns[turn_id]
                if previous["fingerprint"] != fingerprint:
                    raise ApiError("TUTOR_TURN_CONFLICT", message="这条回答已经提交，请重新提问。")
                self._scopes.move_to_end(scope)
                session.touched = now
                return deepcopy(previous["response"]), []
            if session is not None and session.pending is not None:
                raise ApiError("TUTOR_TURN_BUSY", message="小老师还在回答上一条，请稍等。")
            history = list(session.turns.values())[-MAX_HISTORY_TURNS:] if session else []
            if session is None:
                if len(self._scopes) >= MAX_SCOPES:
                    evict = next((key for key, item in self._scopes.items() if item.pending is None), None)
                    if evict is None:
                        raise ApiError("TUTOR_TURN_BUSY", message="小老师正在处理其他回答，请稍后再试。")
                    del self._scopes[evict]
                session = _Conversation(now)
                self._scopes[scope] = session
            self._scopes.move_to_end(scope)
            session.touched = now
            session.pending = turn_id
            return None, [item["context"].copy() for item in history]

    def finish(
        self, scope: tuple, turn_id: str, fingerprint: str, answer: str, response: dict,
        snapshot: dict | None = None,
    ) -> None:
        with self._lock:
            session = self._scopes[scope]
            session.pending = None
            session.touched = self._clock()
            awaiting = bool(response["awaitingAnswer"])
            session.turns[turn_id] = {
                "fingerprint": fingerprint,
                "response": deepcopy(response),
                "awaiting": awaiting,
                "context": {
                    "learner": answer,
                    "tutor": response["message"],
                    "action": response["action"],
                    "turnId": turn_id,
                    "snapshot": snapshot,
                    "awaitingAnswer": awaiting,
                },
            }
            while len(session.turns) > MAX_KEPT_TURNS:
                session.turns.popitem(last=False)

    def abort(self, scope: tuple, turn_id: str) -> None:
        with self._lock:
            session = self._scopes.get(scope)
            if session is not None and session.pending == turn_id:
                session.pending = None

    def peek(self, scope: tuple, turn_id: str) -> dict | None:
        """只读查询已完成轮次的完整响应副本；不存在/过期返回 None。

        只读约束：不删条目、不改 touched、不触发回收、不触碰 pending。
        """
        with self._lock:
            session = self._scopes.get(scope)
            if session is None:
                return None
            turn = session.turns.get(turn_id)
            if turn is None:
                return None
            if self._clock() - session.touched >= TTL_SECONDS:
                return None
            return deepcopy(turn["response"])
