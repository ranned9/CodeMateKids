"""二次白名单校验：拒绝函数/类定义、导入、推导式、赋值、危险内置与危险属性调用。"""

from __future__ import annotations

import ast
from dataclasses import dataclass

from backend.runner.compiler import TARGET_FILENAME

REJECTED_NODE_TYPES = {
    "ClassDef": "类定义",
    "FunctionDef": "函数定义",
    "Lambda": "匿名函数",
    "Import": "导入模块",
    "ImportFrom": "导入模块",
    "ListComp": "列表推导式",
    "SetComp": "集合推导式",
    "DictComp": "字典推导式",
    "GeneratorExp": "生成器表达式",
    "With": "上下文管理",
    "Try": "异常处理",
    "TryStar": "异常处理",
    "AsyncFunctionDef": "异步函数",
    "AsyncFor": "异步循环",
    "AsyncWith": "异步上下文",
    "Await": "异步等待",
    "Global": "全局声明",
    "Nonlocal": "非局部声明",
    "MatchClass": "类模式",
    # 编译器只产出调用与容器语句，从不产出赋值；放行赋值等于允许直接改写
    # stage.x / stage.moves 这类判题读的字段，第二道防线就漏了。
    "Assign": "赋值语句",
    "AugAssign": "赋值语句",
    "AnnAssign": "赋值语句",
    "NamedExpr": "海象赋值",
}

BANNED_NAMES = {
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
}

ALLOWED_BUILTIN_CALLS = {
    "print",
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
}

ALLOWED_STAGE_ATTRS = {
    "move", "turn_left", "turn_right", "face", "say", "x", "y", "heading", "moves", "said",
    "front_obstacle", "at_label",
}


@dataclass
class PolicyViolation:
    node_type: str
    reason: str
    block_id: str | None = None
    line: int | None = None


# 赋值是外层节点，先报它会把里面的 lambda / 推导式盖掉；
# 放到最后再报，具体原因仍然优先，纯赋值仍然只有这一条。
DEFERRED_NODE_TYPES = frozenset({"Assign", "AugAssign", "AnnAssign", "NamedExpr"})


def check_module(module: ast.Module, line_map: dict[int, str] | None = None) -> list[PolicyViolation]:
    line_map = line_map or {}
    violations: list[PolicyViolation] = []
    deferred: list[PolicyViolation] = []
    for node in ast.walk(module):
        node_type = type(node).__name__
        line = getattr(node, "lineno", None)
        block_id = line_map.get(line) if isinstance(line, int) else None

        if node_type in REJECTED_NODE_TYPES:
            target = deferred if node_type in DEFERRED_NODE_TYPES else violations
            target.append(
                PolicyViolation(node_type, REJECTED_NODE_TYPES[node_type], block_id, line)
            )
            continue

        if isinstance(node, ast.Name):
            if node.id.startswith("__") or node.id in BANNED_NAMES:
                violations.append(PolicyViolation("Name", f"未批准名称 {node.id}", block_id, line))
            continue

        if isinstance(node, ast.Attribute):
            if node.attr.startswith("__"):
                violations.append(PolicyViolation("Attribute", "未批准属性", block_id, line))
            root = node.value
            if not (isinstance(root, ast.Name) and root.id == "stage"):
                violations.append(PolicyViolation("Attribute", "未批准属性访问", block_id, line))
            elif node.attr not in ALLOWED_STAGE_ATTRS:
                violations.append(PolicyViolation("Attribute", f"未批准属性 {node.attr}", block_id, line))
            continue

        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name):
                if func.id not in ALLOWED_BUILTIN_CALLS:
                    violations.append(
                        PolicyViolation("Call", f"未批准调用 {func.id}", block_id, line)
                    )
            elif isinstance(func, ast.Attribute):
                if not isinstance(func.value, ast.Name) or func.value.id != "stage":
                    violations.append(PolicyViolation("Call", "未批准调用", block_id, line))
                elif func.attr not in ALLOWED_STAGE_ATTRS:
                    violations.append(
                        PolicyViolation("Call", f"未批准调用 {func.attr}", block_id, line)
                    )
            else:
                violations.append(PolicyViolation("Call", "未批准调用", block_id, line))
            continue

    return violations + deferred


def check_source(source: str) -> list[PolicyViolation]:
    module = ast.parse(source, filename=TARGET_FILENAME, mode="exec")
    return check_module(module, {})