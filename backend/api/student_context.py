"""解析本机工作台请求的学生、标签页与课堂会话。

工作台只服务本机单人，但同一个人可能同时开两个标签页。标签页用随机 id 区分：
运行槽、教学状态与证据按标签页隔离，学习档案（SQLite 记忆）仍然共用一份，
避免"第二个标签页把第一个标签页的提示层级与回放顶掉"，也不让记忆落库失效。
"""

import re
import threading
from collections import OrderedDict

from fastapi import Request

from backend.api.security import require_local, require_local_same_origin
from backend.infra.errors import ApiError
from backend.session.store import SessionStore


STUDENT_HEADER = "X-CMK-Student-Id"
TAB_HEADER = "X-CMK-Tab-Id"
TAB_QUERY = "tab"
TAB_RE = re.compile(r"tab-[a-f0-9]{32}")
MAX_TAB_SESSIONS = 32


class StudentSessions:
    def __init__(self, memory):
        self.memory = memory
        self._lock = threading.Lock()
        self._sessions: dict[str, SessionStore] = {}
        self._tabs: OrderedDict[tuple[str | None, str], SessionStore] = OrderedDict()

    def get(self, identity: str) -> SessionStore:
        with self._lock:
            session = self._sessions.get(identity)
            if session is None:
                if re.fullmatch(r"guest-[a-f0-9]{32}", identity):
                    session = SessionStore()
                elif re.fullmatch(r"student-[a-f0-9]{32}", identity) and self.memory.has_student(identity):
                    session = SessionStore(identity, self.memory)
                else:
                    raise ApiError("STUDENT_NOT_FOUND")
                self._sessions[identity] = session
            return session

    def get_tab(self, identity: str | None, tab: str, default: SessionStore) -> SessionStore:
        """取某个标签页自己的会话槽；档案与记忆沿用默认会话，不重复开库。"""
        key = (identity, tab)
        with self._lock:
            session = self._tabs.get(key)
            if session is not None:
                self._tabs.move_to_end(key)
                return session
            session = self._build(identity, tab, default)
            self._tabs[key] = session
            while len(self._tabs) > MAX_TAB_SESSIONS:
                self._tabs.popitem(last=False)
            return session

    def _build(self, identity: str | None, tab: str, default: SessionStore) -> SessionStore:
        session_key = f"tab:{tab}" if identity is None else f"{identity}@tab:{tab}"
        if identity is None:
            # 默认档案：会话槽独立，记忆与档案归属照抄默认会话。
            return SessionStore(
                default.student_id, default.memory,
                local_profile=default.local_profile, session_key=session_key,
            )
        if not re.fullmatch(r"guest-[a-f0-9]{32}", identity) and not self.memory.has_student(identity):
            raise ApiError("STUDENT_NOT_FOUND")
        memory = None if identity.startswith("guest-") else self.memory
        return SessionStore(identity, memory, session_key=session_key)


def _tab_id(request: Request) -> str | None:
    """标签页 id 只用于区分内存态，不承担鉴权；格式不对就当没带。

    普通请求走请求头；运行事件流是 EventSource，带不了自定义头，改拼 `?tab=`。
    """
    raw = request.headers.get(TAB_HEADER) or request.query_params.get(TAB_QUERY) or ""
    return raw if TAB_RE.fullmatch(raw) else None


def classroom_session(request: Request, *, stream_id: str | None = None) -> tuple[str | None, SessionStore]:
    header = request.headers.get(STUDENT_HEADER)
    if stream_id is not None and header is not None and header != stream_id:
        raise ApiError("RUN_NOT_FOUND")
    identity = stream_id if stream_id is not None else header
    tab = _tab_id(request)
    if identity is None and tab is None:
        return None, request.app.state.session
    if request.method == "POST":
        require_local_same_origin(request)
    else:
        require_local(request)
    default = request.app.state.session
    if tab is None:
        return identity, request.app.state.student_sessions.get(identity)
    return identity, request.app.state.student_sessions.get_tab(identity, tab, default)
