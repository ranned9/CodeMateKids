"""注入给目标程序的受控运行时：限制的内置函数、舞台对象与输出缓冲。"""

from __future__ import annotations

import builtins
import math
from typing import Any, Callable

from backend.domain.program import MAX_FACE_DEGREES, MAX_TURN_DEGREES

SAFE_BUILTIN_NAMES = (
    "len",
    "range",
    "str",
    "int",
    "float",
    "bool",
    "list",
    "tuple",
    "dict",
    "set",
    "abs",
    "min",
    "max",
    "sum",
    "sorted",
    "enumerate",
    "zip",
    "reversed",
    "round",
)

BANNED_BUILTIN_NAMES = (
    "eval",
    "exec",
    "compile",
    "open",
    "__import__",
    "getattr",
    "setattr",
    "delattr",
    "globals",
    "locals",
    "vars",
    "input",
    "breakpoint",
    "memoryview",
    "object",
    "type",
    "super",
    "exit",
    "quit",
    "help",
)


def turn_heading(heading: int | float, degrees: int | float) -> int | float:
    return (heading + degrees % 360) % 360


def checked_turn_degrees(degrees: Any) -> int | float:
    """积木只允许 0 到 180 度；运行时再挡一层，避免越界角度绕到反方向。"""
    if isinstance(degrees, bool) or not isinstance(degrees, (int, float)):
        raise ValueError("转弯角度需要是一个数字")
    if not 0 <= degrees <= MAX_TURN_DEGREES:
        raise ValueError(f"转弯角度需要在 0 到 {MAX_TURN_DEGREES} 度之间")
    return degrees


def checked_face_degrees(degrees: Any) -> int | float:
    """面向的方向取 0 到 360 度，0 度是右边。"""
    if isinstance(degrees, bool) or not isinstance(degrees, (int, float)):
        raise ValueError("面向的方向需要是一个数字")
    if not 0 <= degrees <= MAX_FACE_DEGREES:
        raise ValueError(f"面向的方向需要在 0 到 {MAX_FACE_DEGREES} 度之间")
    return degrees


class Stage:
    """受控舞台对象：只暴露移动、转向与说话。"""

    def __init__(self) -> None:
        self.x: int | float = 0
        self.y: int | float = 0
        self.heading: int | float = 0
        self.said = ""
        self.steps = 0
        self.moves = 0

    def move(self, steps: Any) -> None:
        amount = int(steps)
        if amount < 0 or amount > 1000:
            raise ValueError("步数需要在 0 到 1000 之间")
        if self.heading % 90 == 0:
            dx, dy = ((1, 0), (0, 1), (-1, 0), (0, -1))[int(self.heading) // 90]
        else:
            radians = math.radians(self.heading)
            dx, dy = math.cos(radians), math.sin(radians)
        self.x += amount * dx
        self.y += amount * dy
        self.steps += amount
        self.moves += 1

    def turn_left(self, degrees: Any) -> None:
        self.heading = turn_heading(self.heading, checked_turn_degrees(degrees))

    def turn_right(self, degrees: Any) -> None:
        self.heading = turn_heading(self.heading, -checked_turn_degrees(degrees))

    def face(self, degrees: Any) -> None:
        self.heading = turn_heading(0, checked_face_degrees(degrees))

    def say(self, text: Any) -> None:
        self.said = str(text)[:40]

    def snapshot(self) -> dict[str, Any]:
        return {
            "id": "stage",
            "x": self.x,
            "y": self.y,
            "heading": self.heading,
            "said": self.said,
            "steps": self.steps,
            "moves": self.moves,
        }


class OutputBuffer:
    def __init__(self, limit_bytes: int) -> None:
        self.limit_bytes = limit_bytes
        self.parts: list[str] = []
        self.byte_count = 0
        self.truncated = False

    def append(self, text: str) -> str:
        if self.truncated:
            return ""
        encoded = text.encode("utf-8")
        remaining = self.limit_bytes - self.byte_count
        if remaining <= 0:
            self.truncated = True
            return ""
        if len(encoded) > remaining:
            accepted = encoded[:remaining].decode("utf-8", errors="ignore")
            self.truncated = True
            self.byte_count = self.limit_bytes
            self.parts.append(accepted)
            return accepted
        self.byte_count += len(encoded)
        self.parts.append(text)
        return text

    def value(self) -> str:
        return "".join(self.parts)


def safe_builtins() -> dict[str, Any]:
    result: dict[str, Any] = {}
    for name in SAFE_BUILTIN_NAMES:
        result[name] = getattr(builtins, name)
    return result


def make_globals(stage: Stage, printer: Callable[..., None]) -> dict[str, Any]:
    return {
        "__builtins__": safe_builtins(),
        "__name__": "__cmk_program__",
        "stage": stage,
        "print": printer,
    }
