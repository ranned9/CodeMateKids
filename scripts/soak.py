"""长时运行浸泡：真实 HTTP + SSE 跑课堂主流程，记录时延与内存。

用法（在仓库根目录，用启动 Demo 的同一个 Python 3.12）：

    python scripts/soak.py --minutes 60

每轮：startup/check →（每 10 轮）course → 运行 + SSE 终态 →（每 20 轮）课堂总结
→（每 50 轮）相似题。默认本地演示回复，不出网。结束时打印 JSON 摘要，
并把每一轮的失败记进 `failures`。工作目录默认建在系统临时目录，可用
`--workdir` 指定；日志与学习库都落在这个目录里。
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import statistics
import sys
import threading
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import httpx
import uvicorn

from backend.app import create_app
from backend.infra.config import load_settings

PROGRAM = {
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


class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong),
        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
    ]


def rss_mb() -> float:
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(0x0400 | 0x0010, False, os.getpid())
    if not handle:
        return 0.0
    try:
        counters = PROCESS_MEMORY_COUNTERS()
        counters.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
        ctypes.windll.psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb)
        return counters.WorkingSetSize / (1024 * 1024)
    finally:
        kernel32.CloseHandle(handle)


def run_flow(client: httpx.Client, index: int) -> dict | None:
    rid = f"soak-{os.getpid()}-{index:06d}"
    response = client.post("/api/v1/runs", json={
        "protocolVersion": 1,
        "requestId": rid,
        "cancelToken": "tok-" + rid,
        "target": PROGRAM["target"],
        "courseRef": PROGRAM["courseRef"],
        "program": PROGRAM,
        "taskId": "main",
        "mode": "demo",
    })
    response.raise_for_status()
    result = None
    with client.stream("GET", f"/api/v1/runs/{rid}/events") as stream:
        stream.raise_for_status()
        event, data = None, []
        for line in stream.iter_lines():
            if line.startswith("event:"):
                event = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                data.append(line.split(":", 1)[1].strip())
            elif line == "":
                if event == "result" and data:
                    result = json.loads("".join(data))
                event, data = None, []
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--minutes", type=float, default=60)
    parser.add_argument("--port", type=int, default=8019)
    parser.add_argument("--interval", type=float, default=0.5, help="每轮之后的间隔秒数")
    parser.add_argument("--workdir", default=None)
    args = parser.parse_args()

    workdir = Path(args.workdir) if args.workdir else Path(
        os.path.join(os.environ.get("TEMP", "."), f"cmk-soak-{int(time.time())}")
    )
    workdir.mkdir(parents=True, exist_ok=True)
    (workdir / "logs").mkdir(exist_ok=True)

    settings = load_settings({
        "CMK_LOG_DIR": str(workdir / "logs"),
        "CMK_LEARNING_DB_PATH": str(workdir / "learning.sqlite3"),
        "CMK_COURSE_DIR": str(ROOT / "content" / "demo-loop"),
    })
    app = create_app(settings)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=args.port,
                                           log_level="warning", access_log=False))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    base = f"http://127.0.0.1:{args.port}"
    client = httpx.Client(base_url=base, timeout=60.0, headers={"Origin": base})
    check = None
    for _ in range(600):
        try:
            check = client.get("/api/v1/startup/check")
            if check.status_code == 200:
                break
        except Exception:
            pass
        time.sleep(0.2)
    if check is None or check.status_code != 200:
        print("server did not become ready", file=sys.stderr)
        return 2

    iterations = 0
    failures: list[dict] = []
    latencies: list[float] = []
    run_latencies: list[float] = []
    rss_samples: list[float] = []
    practice = {"ok": 0, "failed": 0}
    started = time.monotonic()
    started_wall = time.time()
    deadline = started + args.minutes * 60

    while time.monotonic() < deadline:
        iterations += 1
        t0 = time.monotonic()
        try:
            client.get("/api/v1/startup/check").raise_for_status()
            if iterations % 10 == 1:
                client.get("/api/v1/course").raise_for_status()
            t1 = time.monotonic()
            result = run_flow(client, iterations)
            t2 = time.monotonic()
            if not result or result.get("success") is not True:
                failures.append({"iteration": iterations, "stage": "run", "detail": str(result)[:300]})
            if iterations % 20 == 0:
                client.get("/api/v1/session/summary").raise_for_status()
            if iterations % 50 == 0:
                reply = client.post("/api/v1/practices", json={"taskId": "main", "difficulty": 2})
                practice["ok" if reply.status_code == 200 else "failed"] += 1
            rss_samples.append(rss_mb())
            latencies.append(t2 - t0)
            run_latencies.append(t2 - t1)
        except Exception as exc:
            failures.append({"iteration": iterations, "stage": "exception", "detail": repr(exc)})
            if len(failures) > 20:
                traceback.print_exc()
                break
        time.sleep(args.interval)

    duration = time.monotonic() - started
    summary = {
        "startedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(started_wall)),
        "durationSeconds": round(duration, 1),
        "plannedMinutes": args.minutes,
        "iterations": iterations,
        "failureCount": len(failures),
        "failures": failures[:50],
        "runLatencyMs": {
            "p50": round(statistics.median(run_latencies) * 1000, 1),
            "p95": round(sorted(run_latencies)[int(len(run_latencies) * 0.95) - 1] * 1000, 1),
            "max": round(max(run_latencies) * 1000, 1),
        },
        "iterationLatencyMs": {
            "p50": round(statistics.median(latencies) * 1000, 1),
            "p95": round(sorted(latencies)[int(len(latencies) * 0.95) - 1] * 1000, 1),
            "max": round(max(latencies) * 1000, 1),
        },
        "rssMb": {
            "start": round(rss_samples[0], 1),
            "end": round(rss_samples[-1], 1),
            "max": round(max(rss_samples), 1),
            "min": round(min(rss_samples), 1),
        },
        "practice": practice,
        "contentVersion": check.json()["data"]["contentVersion"],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    client.close()
    server.should_exit = True
    thread.join(timeout=10)
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
