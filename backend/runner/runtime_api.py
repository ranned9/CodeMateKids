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


def _cell_of(x: Any, y: Any) -> tuple[int, int] | None:
    if isinstance(x, bool) or isinstance(y, bool) or not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
        return None
    rounded_x, rounded_y = round(x), round(y)
    if abs(x - rounded_x) > 1e-6 or abs(y - rounded_y) > 1e-6:
        return None
    return (int(rounded_x), int(rounded_y))


def _normalized_cell(cell: Any) -> tuple[int, int] | None:
    if not isinstance(cell, (list, tuple)) or len(cell) != 2:
        return None
    return _cell_of(cell[0], cell[1])


class StageBlocked(Exception):
    """海龟撞上障碍物：这次运行立即结束，停在障碍前面那一格。"""

    def __init__(self, cell: tuple[int, int] | None) -> None:
        self.cell = cell
        super().__init__("海龟撞到障碍物")


class Stage:
    """受控舞台对象：只暴露移动、转向、说话和两个看路判断。

    舞台上的障碍物和标签来自任务配置。撞到障碍物时立即结束这次运行：
    海龟停在障碍前面那一格，前进次数不加，快照里记一次撞上。
    判断按格子算，所以前提是横平竖直。
    """

    def __init__(self, elements: list[dict[str, Any]] | None = None) -> None:
        self.x: int | float = 0
        self.y: int | float = 0
        self.heading: int | float = 0
        self.said = ""
        self.moves = 0
        self.blocked = 0
        self._obstacles: set[tuple[int, int]] = set()
        self._labels: dict[tuple[int, int], str] = {}
        self._load(elements or [])

    def _load(self, elements: list[dict[str, Any]]) -> None:
        for element in elements:
            if not isinstance(element, dict):
                continue
            role = element.get("type")
            if role == "obstacle":
                for cell in element.get("cells") or []:
                    point = _normalized_cell(cell)
                    if point is not None:
                        self._obstacles.add(point)
            elif role == "marker":
                point = _normalized_cell(element.get("at"))
                label = element.get("kind")
                if point is not None and isinstance(label, str) and label:
                    self._labels[point] = label

    def _heading_step(self) -> tuple[int, int]:
        heading = int(self.heading) % 360
        if self.heading % 90 != 0:
            raise ValueError("先让海龟朝正前方（0、90、180、270 度），才能看格子")
        return ((1, 0), (0, 1), (-1, 0), (0, -1))[heading // 90]

    def _here(self) -> tuple[int, int] | None:
        return _cell_of(self.x, self.y)

    def front_cell(self) -> tuple[int, int] | None:
        dx, dy = self._heading_step()
        return _cell_of(self.x + dx, self.y + dy)

    def front_obstacle(self) -> bool:
        """海龟面朝的那一格有没有障碍物。"""
        return self.front_cell() in self._obstacles

    def at_label(self, label: Any) -> bool:
        """海龟脚下是不是这种标签。"""
        if not isinstance(label, str) or not label:
            raise ValueError("这个条件需要一个标签名字")
        return self._labels.get(self._here()) == label

    def move(self, steps: Any) -> None:
        amount = int(steps)
        if amount < 0 or amount > 1000:
            raise ValueError("步数需要在 0 到 1000 之间")
        if self.heading % 90 == 0:
            dx, dy = self._heading_step()
        else:
            radians = math.radians(self.heading)
            dx, dy = math.cos(radians), math.sin(radians)
        moved = 0
        for _ in range(amount):
            next_x, next_y = self.x + dx, self.y + dy
            if _cell_of(next_x, next_y) in self._obstacles:
                if moved:
                    self.moves += 1
                self.blocked += 1
                raise StageBlocked(_cell_of(next_x, next_y))
            self.x, self.y = next_x, next_y
            moved += 1
        if moved:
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
            "moves": self.moves,
            "blocked": self.blocked,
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
