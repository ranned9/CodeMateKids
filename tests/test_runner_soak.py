"""四重熔断混合压测：正常 / 超时 / 输出洪泛 / 非法载荷 交替跑 50 轮。

对应详细方案 9.3.2 与表 9-5 的「连续 50 次混合触发」。每一轮只断言两件事：

1. 有且只有一个终态，且该载荷的终态在全部轮次里完全一致（同一程序不能这次超时、下次崩）；
2. 压测结束后没有留下 python.exe 子进程（表 9-5 最后一行「零残留」）。

轮数可用环境变量 `CMK_SOAK_ROUNDS` 调小做快速自检（默认 50）。

内存熔断不在这里压：积木语言没有列表/字符串放大能力，构造不出吃内存的程序，内存上限
由 supervisor 的 Job Object 兜底（结果里的 `memoryLimitMode`）。所以这里只验证「上限装上后
正常程序照常完成」，不伪造内存攻击——真要用真实载荷压内存，得另开一条注入编译产物的通道。
"""

from __future__ import annotations

import ctypes
import os
import sys
import threading
import time
from pathlib import Path

import pytest

from backend.runner.supervisor import run_program
from tests.helpers import node, program, slow_program

LIMITS = {"wallTimeMs": 400, "memoryMb": 128, "maxOutputBytes": 64, "maxRecursionDepth": 200}
ROUNDS = max(4, int(os.environ.get("CMK_SOAK_ROUNDS", "50")))
NO_FRAME = lambda frame: None  # noqa: E731 - 压测不消费事件


def _normal_program() -> dict:
    return program(
        node("s-normal", "event.start", {}, nxt=node(
            "r-normal", "control.repeat", {"times": 2}, body=[node("m-normal", "motion.move", {})],
        ))
    )


def _timeout_program() -> dict:
    """5 层「重复 100 次」套娃：10^10 次空转，只能靠墙钟熔断收场。"""
    return slow_program(depth=5)


def _loud_program() -> dict:
    """100 行打印（重复次数上限就是 100）：累计输出超过 64 字节上限，走输出截断而不是超时。"""
    return program(
        node("s-loud", "event.start", {}, nxt=node(
            "r-loud", "control.repeat", {"times": 100},
            body=[node("p-loud", "text.print", {"value": node("n-loud", "value.number", {"value": 1})})],
        ))
    )


def _invalid_program() -> dict:
    """不存在的积木种类：进 Worker 后必须先过作品校验，不能跑起来。"""
    return program(node("s-bad", "event.start", {}, nxt=node("x-bad", "control.not_a_block", {})))


def _case_table() -> list[tuple[str, dict, set[str]]]:
    return [
        ("normal", _normal_program(), {"completed"}),
        ("timeout", _timeout_program(), {"timeout"}),
        ("loud", _loud_program(), {"completed"}),
        ("invalid", _invalid_program(), {"failed"}),
    ]


def _child_python_pids() -> set[int]:
    """当前进程名下的 python 子进程；Worker 是 supervisor 直接拉起的子进程。"""
    return _windows_child_python_pids() if sys.platform.startswith("win") else _posix_child_python_pids()


def _windows_child_python_pids() -> set[int]:
    from ctypes import wintypes

    class ProcessEntry32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_void_p),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", wintypes.WCHAR * 260),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    snapshot = kernel32.CreateToolhelp32Snapshot(0x00000002, 0)  # TH32CS_SNAPPROCESS
    if not snapshot or snapshot == wintypes.HANDLE(-1).value:
        return set()
    entry = ProcessEntry32W()
    entry.dwSize = ctypes.sizeof(ProcessEntry32W)
    found: set[int] = set()
    try:
        more = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            if entry.th32ParentProcessID == os.getpid() and str(entry.szExeFile).lower().startswith("python"):
                found.add(int(entry.th32ProcessID))
            more = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snapshot)
    return found


def _posix_child_python_pids() -> set[int]:
    found: set[int] = set()
    try:
        entries = os.listdir("/proc")
    except OSError:
        return found
    for name in entries:
        if not name.isdigit():
            continue
        try:
            status = Path(f"/proc/{name}/status").read_text(encoding="utf-8", errors="replace")
            comm = Path(f"/proc/{name}/comm").read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue
        if comm.startswith("python") and f"PPid:\t{os.getpid()}" in status:
            found.add(int(name))
    return found


def _wait_until_no_worker_children(timeout: float = 5.0) -> set[int]:
    """让系统把刚被终止的子进程收干净，再判定有没有残留。"""
    deadline = time.monotonic() + timeout
    while True:
        leftovers = _child_python_pids()
        if not leftovers or time.monotonic() >= deadline:
            return leftovers
        time.sleep(0.05)


def test_mixed_rounds_converge_and_leave_no_worker_behind() -> None:
    cases = _case_table()
    outcomes: dict[str, list[str]] = {name: [] for name, _, _ in cases}
    truncated = 0

    for round_index in range(ROUNDS):
        name, payload, allowed = cases[round_index % len(cases)]
        result = run_program(payload, dict(LIMITS), f"soak-{round_index}", threading.Event(), NO_FRAME)
        assert result["status"] in allowed, (
            f"第 {round_index} 轮（{name}）终态是 {result['status']}，"
            f"预期 {sorted(allowed)}；error={result.get('error')}"
        )
        outcomes[name].append(result["status"])
        if name == "loud":
            truncated += int(bool(result["truncated"]))

    for name, seen in outcomes.items():
        assert len(seen) >= ROUNDS // len(cases), f"{name} 轮数不足：{len(seen)}"
        assert len(set(seen)) == 1, f"{name} 的终态在 {len(seen)} 轮里不一致：{set(seen)}"
    assert truncated == len(outcomes["loud"]), "输出洪泛每轮都应被截断"
    assert _wait_until_no_worker_children() == set(), "压测结束后仍有 worker 子进程残留"


def test_memory_cap_is_applied_and_normal_run_still_completes() -> None:
    result = run_program(_normal_program(), dict(LIMITS), "soak-memory", threading.Event(), NO_FRAME)
    assert result["status"] == "completed"
    mode = result.get("memoryLimitMode")
    assert mode in {"job_object", "polling"}, f"未预期的内存限制模式：{mode}"
    if sys.platform.startswith("win") and mode != "job_object":
        pytest.skip(f"内存上限退化为 {mode}：当前环境装不上 Job Object，只能靠轮询")
