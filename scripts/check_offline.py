"""断网可用性自检：在进程级拒绝全部外连后，跑一遍本机课堂主流程。

用法（在仓库根目录，用启动 Demo 的同一个 Python 3.12）：

    python scripts/check_offline.py

脚本先 monkeypatch `socket` 的 connect / create_connection / getaddrinfo，任何外连
尝试都会抛 `OSError` 并计数；然后用 TestClient 在进程内跑：

    startup/check → course → 学生 → 运行 + SSE → 辅导对话 → 相似题

全部通过则退出码 0，并把摘要写成一行 JSON。工作目录默认建在系统临时目录，
可用 `--workdir` 指定。
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

BLOCKED = {"count": 0}


def _is_loopback(host) -> bool:
    if isinstance(host, bytes):
        host = host.decode("ascii", "ignore")
    value = str(host or "").strip().lower()
    return value in {"127.0.0.1", "::1", "localhost"} or value.startswith("127.")


def _deny_external(host) -> None:
    BLOCKED["count"] += 1
    raise OSError(f"offline: outbound network to {host!r} is blocked by check_offline.py")


def block_outbound() -> None:
    """拦掉一切非回环外连；socketpair 的 asyncio 自管道走回环，放行。"""
    original_connect = socket.socket.connect
    original_connect_ex = socket.socket.connect_ex
    original_create_connection = socket.create_connection
    original_getaddrinfo = socket.getaddrinfo

    def connect(self, address):
        if isinstance(address, tuple) and address and _is_loopback(address[0]):
            return original_connect(self, address)
        return _deny_external(address)

    def connect_ex(self, address):
        if isinstance(address, tuple) and address and _is_loopback(address[0]):
            return original_connect_ex(self, address)
        return _deny_external(address)

    def create_connection(address, *args, **kwargs):
        if isinstance(address, tuple) and address and _is_loopback(address[0]):
            return original_create_connection(address, *args, **kwargs)
        return _deny_external(address)

    def getaddrinfo(host, *args, **kwargs):
        if _is_loopback(host):
            return original_getaddrinfo(host, *args, **kwargs)
        return _deny_external(host)

    socket.socket.connect = connect  # type: ignore[method-assign]
    socket.socket.connect_ex = connect_ex  # type: ignore[method-assign]
    socket.create_connection = create_connection  # type: ignore[assignment]
    socket.getaddrinfo = getaddrinfo  # type: ignore[assignment]


def browser_headers(app) -> dict[str, str]:
    host = f"127.0.0.1:{app.state.settings.port}"
    return {"Host": host, "Origin": f"http://{host}"}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workdir", default=None)
    args = parser.parse_args()

    workdir = Path(args.workdir) if args.workdir else Path(tempfile.mkdtemp(prefix="cmk-offline-"))
    workdir.mkdir(parents=True, exist_ok=True)

    from fastapi.testclient import TestClient
    from backend.app import create_app
    from backend.infra.config import load_settings

    block_outbound()
    settings = load_settings({
        "CMK_LOG_DIR": str(workdir / "logs"),
        "CMK_LEARNING_DB_PATH": str(workdir / "data" / "learning.sqlite3"),
        "CMK_COURSE_DIR": str(ROOT / "content" / "demo-loop"),
    })
    app = create_app(settings)
    report: dict[str, object] = {"blockedOutbound": 0, "steps": {}}

    program = {
        "format": "codematekids.program",
        "formatVersion": 1,
        "target": {"language": "python", "version": "3.12"},
        "courseRef": {"courseId": "demo-loop", "version": 1, "taskId": "main"},
        "root": {
            "blockId": "b-start", "kind": "event.start", "inputs": {},
            "next": {
                "blockId": "b-repeat", "kind": "control.repeat", "inputs": {"times": 4},
                "body": [{"blockId": "b-move", "kind": "motion.move", "inputs": {"steps": 1}}],
            },
        },
        "metadata": {"createdAt": "2026-11-14T00:00:00Z", "updatedAt": "2026-11-14T00:00:00Z"},
    }

    with TestClient(app) as client:
        headers = browser_headers(app)
        startup = client.get("/api/v1/startup/check", headers=headers)
        report["steps"]["startup"] = startup.json()["data"]["status"]  # type: ignore[index]
        course = client.get("/api/v1/course", headers=headers).json()["data"]
        version = course["contentVersion"]
        report["contentVersion"] = version
        report["taskCount"] = len(course["tasks"])

        student = client.post("/api/v1/students", headers=headers,
                              json={"displayName": "离线检查"}).json()["data"]["studentId"]
        student_headers = dict(headers, **{"X-CMK-Student-Id": student})
        scope = {"courseId": "demo-loop", "contentVersion": version,
                 "taskId": "main", "workspaceId": "offline-check"}

        request_id = "offline-run-1"
        submitted = client.post("/api/v1/runs", headers=student_headers, json={
            "protocolVersion": 1,
            "requestId": request_id,
            "cancelToken": "token-offline-run-1",
            "target": program["target"],
            "courseRef": program["courseRef"],
            "program": program,
            "taskId": "main",
            "mode": "demo",
            "learningContext": {"scope": scope, "seenHintIds": [], "workspaceSource": "task"},
        })
        submitted.raise_for_status()
        stream = client.get(f"/api/v1/runs/{request_id}/events",
                            params={"studentId": student}, headers=student_headers)
        stream.raise_for_status()
        results = [json.loads(frame.split("data: ", 1)[1])
                   for frame in stream.text.split("\n\n") if "event: result\n" in frame]
        report["steps"]["run"] = bool(results and results[0].get("success") is True)
        report["pattern"] = (results[0].get("learning") or {}).get("pattern") if results else None

        chat = client.post("/api/v1/tutor/chat", headers=student_headers, json={
            "taskId": "main",
            "message": "为什么海龟只走了一步？",
            "learningContext": {
                "scope": scope, "program": program, "turnId": "turn-offline-1",
                "replyToTurnId": None, "runRequestId": request_id,
                "seenHintIds": [], "workspaceSource": "task",
            },
        })
        chat.raise_for_status()
        reply = chat.json()["data"]
        report["steps"]["tutor"] = bool(reply.get("message"))
        report["tutorAction"] = reply.get("action")
        report["fallbackReason"] = reply.get("fallbackReason")

        practice = client.post("/api/v1/practices", headers=student_headers,
                               json={"taskId": "main", "difficulty": 2})
        report["steps"]["practice"] = practice.status_code
        if practice.status_code == 200:
            report["practiceId"] = practice.json()["data"].get("practiceId")

    report["blockedOutbound"] = BLOCKED["count"]
    ok = (
        report["steps"].get("startup") == "ready"  # type: ignore[union-attr]
        and report["steps"].get("run") is True  # type: ignore[union-attr]
        and report["steps"].get("tutor") is True  # type: ignore[union-attr]
        and report["blockedOutbound"] == 0
    )
    report["ok"] = ok
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if not args.workdir:
        shutil.rmtree(workdir, ignore_errors=True)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
